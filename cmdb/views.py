import os
import json
import paramiko
import time
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse, FileResponse, HttpResponse
from django.utils.encoding import escape_uri_path
from django.views.decorators.csrf import csrf_exempt

# 尝试导入阿里云 SDK
try:
    from aliyunsdkcore.client import AcsClient
    from aliyunsdkecs.request.v20140526 import DescribeInstancesRequest

    ALIYUN_READY = True
except ImportError:
    ALIYUN_READY = False

# 引入本应用模型
from .models import Server, ServerGroup, CloudAccount, ServerGroupAuth, TerminalLog, ServerMetric
from .forms import ServerForm, GroupForm, CloudAccountForm
from .agent_code import AGENT_SCRIPT_CONTENT
# 引入 AI
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai


# ========================================================
# 1. 服务器管理 (列表 & CRUD)
# ========================================================
@login_required
def server_list(request):
    user = request.user

    # 权限过滤
    if user.is_superuser:
        servers = Server.objects.all().order_by('-id')
        root_groups = ServerGroup.objects.filter(parent__isnull=True)
        allowed_group_ids = []
    else:
        my_role_ids = user.groups.values_list('id', flat=True)
        allowed_group_ids = list(
            ServerGroupAuth.objects.filter(role_id__in=my_role_ids).values_list('server_group_id', flat=True))
        servers = Server.objects.filter(group_id__in=allowed_group_ids).order_by('-id')
        root_groups = ServerGroup.objects.filter(id__in=allowed_group_ids)

    # 筛选
    group_id = request.GET.get('group')
    current_group_id = None
    if group_id:
        try:
            current_group_id = int(group_id)
            if not user.is_superuser and current_group_id not in allowed_group_ids:
                pass
            else:
                servers = servers.filter(group_id=current_group_id)
        except ValueError:
            pass

    # 搜索
    search_kw = request.GET.get('q', '').strip()
    if search_kw:
        servers = servers.filter(Q(hostname__icontains=search_kw) | Q(ip_address__icontains=search_kw))

    cloud_accounts = CloudAccount.objects.all() if user.is_superuser else []

    context = {
        'page_title': '主机列表',
        'root_groups': root_groups,
        'servers': servers,
        'current_group_id': current_group_id,
        'search_kw': search_kw,
        'cloud_accounts': cloud_accounts
    }
    return render(request, 'cmdb/server_list.html', context)


@login_required
def server_add(request):
    if not request.user.is_superuser: return redirect('server_list')
    if request.method == 'POST':
        form = ServerForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "添加成功")
            return redirect('server_list')
    else:
        form = ServerForm()
    return render(request, 'cmdb/server_form.html', {'form': form, 'page_title': '添加主机'})


@login_required
def server_edit(request, pk):
    if not request.user.is_superuser: return redirect('server_list')
    server = get_object_or_404(Server, pk=pk)
    if request.method == 'POST':
        form = ServerForm(request.POST, instance=server)
        if form.is_valid():
            form.save()
            messages.success(request, "修改成功")
            return redirect('server_list')
    else:
        form = ServerForm(instance=server)
    return render(request, 'cmdb/server_form.html', {'form': form, 'page_title': '编辑主机'})


@login_required
def server_delete(request, pk):
    if request.user.is_superuser:
        get_object_or_404(Server, pk=pk).delete()
    return redirect('server_list')


@login_required
def group_add(request):
    if request.user.is_superuser and request.method == 'POST':
        form = GroupForm(request.POST)
        if form.is_valid(): form.save()
    return redirect('server_list')


# ========================================================
# 2. 阿里云同步
# ========================================================
@login_required
def sync_aliyun(request):
    if not request.user.is_superuser or request.method != 'POST': return redirect('server_list')
    if not ALIYUN_READY:
        messages.error(request, "SDK未安装")
        return redirect('server_list')

    account_id = request.POST.get('account_id')
    try:
        acc = CloudAccount.objects.get(id=account_id)
        client = AcsClient(acc.access_key, acc.secret_key, acc.region)
        req = DescribeInstancesRequest.DescribeInstancesRequest()
        req.set_PageSize(100)
        resp = json.loads(client.do_action_with_exception(req))

        count = 0
        for item in resp['Instances']['Instance']:
            ip = item['PublicIpAddress']['IpAddress'][0] if item['PublicIpAddress']['IpAddress'] else \
                item['VpcAttributes']['PrivateIpAddress']['IpAddress'][0]
            Server.objects.update_or_create(
                instance_id=item['InstanceId'],
                defaults={
                    'hostname': item['InstanceName'], 'ip_address': ip,
                    'cpu_cores': item['Cpu'], 'memory_gb': int(item['Memory'] / 1024),
                    'os_name': item['OSName'], 'status': item['Status'], 'provider': 'aliyun'
                }
            )
            count += 1
        messages.success(request, f"同步成功 {count} 台")
    except Exception as e:
        messages.error(request, f"同步失败: {e}")
    return redirect('server_list')


# ========================================================
# 3. WebSSH & 文件 & 审计
# ========================================================
@login_required
def webssh(request, server_id):
    server = get_object_or_404(Server, id=server_id)
    return render(request, 'cmdb/webssh.html', {'server': server})


@login_required
@csrf_exempt
def server_file_upload(request, server_id):
    if request.method != 'POST': return JsonResponse({'status': False})
    server = get_object_or_404(Server, id=server_id)
    f = request.FILES.get('file_data')
    path = request.POST.get('remote_path', '/tmp')
    if not f: return JsonResponse({'status': False, 'msg': '无文件'})
    try:
        t = paramiko.Transport((server.ip_address, server.port))
        t.connect(username=server.username, password=server.password)
        sftp = paramiko.SFTPClient.from_transport(t)
        full = os.path.join(path, f.name).replace('\\', '/')
        sftp.putfo(f, full)
        sftp.close();
        t.close()
        return JsonResponse({'status': True, 'msg': '上传成功'})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


@login_required
def server_file_download(request, server_id):
    path = request.GET.get('filepath')
    if not path: return HttpResponse("missing path", status=400)
    server = get_object_or_404(Server, id=server_id)
    try:
        t = paramiko.Transport((server.ip_address, server.port))
        t.connect(username=server.username, password=server.password)
        sftp = paramiko.SFTPClient.from_transport(t)
        bio = BytesIO()
        sftp.getfo(path, bio)
        bio.seek(0)
        sftp.close();
        t.close()
        resp = FileResponse(bio, as_attachment=True)
        resp['Content-Disposition'] = f"attachment; filename*=utf-8''{escape_uri_path(os.path.basename(path))}"
        return resp
    except Exception as e:
        return HttpResponse(f"Error: {e}", status=500)


@login_required
def terminal_log_list(request):
    if not request.user.is_superuser: return redirect('dashboard')
    logs = TerminalLog.objects.select_related('user', 'server').all().order_by('-start_time')
    return render(request, 'cmdb/log_list.html', {'logs': logs, 'ai_models': AIModel.objects.all()})


@login_required
def terminal_log_detail(request, log_id):
    if not request.user.is_superuser: return redirect('dashboard')
    log = get_object_or_404(TerminalLog, id=log_id)
    records = []
    if log.log_file:
        try:
            with log.log_file.open('r') as f:
                for line in f:
                    try:
                        records.append(json.loads(line))
                    except:
                        pass
        except:
            pass
    return render(request, 'cmdb/log_detail.html', {'log': log, 'records_json': json.dumps(records)})


# ========================================================
# 4. Agent 管理 (批量安装 & 上报接口)
# ========================================================
@login_required
@csrf_exempt
def agent_install(request):
    """批量 SSH 安装 Agent"""
    if request.method != 'POST': return JsonResponse({'status': False})
    server_ids = request.POST.getlist('server_ids[]')
    servers = Server.objects.filter(id__in=server_ids)

    def install_one(server):
        log = []
        client = None
        try:
            if not server.username or not server.password:
                return f"[{server.hostname}] ❌ 无 SSH 账号密码\n"

            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(server.ip_address, server.port, server.username, server.password, timeout=10)

            log.append(f"[{server.hostname}] 连接成功，安装依赖...")
            # 尝试安装 psutil
            cmd = "pip3 install psutil -i https://pypi.tuna.tsinghua.edu.cn/simple --timeout 15"
            stdin, stdout, stderr = client.exec_command(cmd)
            if stdout.channel.recv_exit_status() != 0:
                log.append(f"⚠️ pip警告: {stderr.read().decode()[:50]}")

            log.append(f"[{server.hostname}] 写入脚本并启动...")
            remote = "/opt/ops_agent.py"
            sftp = client.open_sftp()
            with sftp.open(remote, 'w') as f:
                f.write(AGENT_SCRIPT_CONTENT)
            sftp.close()

            client.exec_command("pkill -f ops_agent.py")
            client.exec_command(f"nohup python3 {remote} > /dev/null 2>&1 &")

            server.use_agent = True
            server.save()
            return f"[{server.hostname}] ✅ 部署成功"
        except Exception as e:
            return f"[{server.hostname}] ❌ 异常: {str(e)}"
        finally:
            if client: client.close()

    with ThreadPoolExecutor(max_workers=10) as ex:
        futures = [ex.submit(install_one, s) for s in servers]
        results = [f.result() for f in futures]

    return JsonResponse({'status': True, 'log': "\n".join(results)})


@csrf_exempt
def api_receive_metric(request):
    """Agent 上报接口"""
    if request.method != 'POST': return JsonResponse({'status': False}, status=405)
    token = request.headers.get('X-Agent-Token')
    if not token: return JsonResponse({'status': False, 'msg': 'No Token'}, status=403)

    try:
        server = Server.objects.get(agent_token=token)
        d = json.loads(request.body)
        ServerMetric.objects.create(
            server=server,
            cpu_usage=d.get('cpu', 0), mem_usage=d.get('mem', 0),
            disk_usage=d.get('disk', 0), load_1min=d.get('load', 0),
            net_in=d.get('net_in', 0), net_out=d.get('net_out', 0)
        )
        return JsonResponse({'status': True})
    except Server.DoesNotExist:
        return JsonResponse({'status': False}, status=403)
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)}, status=500)


# ========================================================
# 5. Java 应用诊断 (新增)
# ========================================================
@login_required
def java_ops_index(request):
    return render(request, 'cmdb/java_diagnose.html', {
        'servers': Server.objects.filter(status='Running'),
        'ai_models': AIModel.objects.all(),
        'page_title': 'Java 应用诊断'
    })


@login_required
@csrf_exempt
def get_java_processes(request):
    """SSH 获取 Java 进程列表"""
    sid = request.GET.get('server_id')
    if not sid: return JsonResponse({'status': False})
    server = get_object_or_404(Server, id=sid)
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(server.ip_address, server.port, server.username, server.password, timeout=5)

        cmd = "ps -eo user,pid,pcpu,pmem,lstart,command | grep java | grep -v grep | head -n 10"
        _, out, _ = client.exec_command(cmd)
        lines = out.read().decode().strip().split('\n')
        client.close()

        procs = []
        if lines and lines[0]:
            for line in lines:
                parts = line.split(None, 5)
                if len(parts) >= 6:
                    procs.append({'user': parts[0], 'pid': parts[1], 'cpu': parts[2], 'mem': parts[3],
                                  'start': parts[4] + " " + parts[5][:4], 'cmd': parts[5][:100]})
        return JsonResponse({'status': True, 'data': procs})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


@login_required
@csrf_exempt
def diagnose_java_process(request):
    """SSH 抓现场 + AI 分析"""
    if request.method != 'POST': return JsonResponse({'status': False})
    sid = request.POST.get('server_id')
    pid = request.POST.get('pid')
    mid = request.POST.get('model_id')

    server = get_object_or_404(Server, id=sid)
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(server.ip_address, server.port, server.username, server.password, timeout=10)

        # 抓取数据
        _, out_gc, _ = client.exec_command(f"jstat -gcutil {pid} 1000 2 || echo 'jstat failed'")
        gc = out_gc.read().decode().strip()

        _, out_stack, _ = client.exec_command(f"jstack -l {pid} || echo 'jstack failed'")
        stack = out_stack.read().decode().strip()

        _, out_top, _ = client.exec_command(f"top -b -n 1 -p {pid} | head -10")
        res = out_top.read().decode().strip()

        client.close()

        prompt = f"分析Java进程(PID {pid})。\n资源:\n{res}\nGC:\n{gc}\nStack:\n{stack[:3000]}\n请判断OOM、死锁风险并给出建议。"
        ai_res = ask_ai(prompt, model_id=mid, system_role="Java Expert")

        if 'error' in ai_res: return JsonResponse({'status': False, 'msg': ai_res['error']})
        return JsonResponse({'status': True, 'analysis': ai_res['content']})

    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ===========================
# 6. 云账号管理 (简单增删)
# ===========================
@login_required
def account_list(request):
    if not request.user.is_superuser: return redirect('dashboard')
    if request.method == 'POST':
        form = CloudAccountForm(request.POST)
        if form.is_valid(): form.save()
    return render(request, 'cmdb/account_list.html',
                  {'accounts': CloudAccount.objects.all(), 'form': CloudAccountForm()})


@login_required
def account_delete(request, pk):
    if request.user.is_superuser: CloudAccount.objects.filter(pk=pk).delete()
    return redirect('account_list')