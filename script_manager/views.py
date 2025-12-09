import json
import uuid
import paramiko
from concurrent.futures import ThreadPoolExecutor
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt

# 引入相关模型
from .models import Script, ScriptLog
from cmdb.models import Server
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai


# ===========================
# 脚本管理 (CRUD) - 保持不变
# ===========================

@login_required
def script_list(request):
    scripts = Script.objects.all().order_by('-updated_at')
    servers = Server.objects.filter(status='Running')
    return render(request, 'script_manager/list.html', {
        'scripts': scripts,
        'servers': servers
    })


@login_required
def script_add(request):
    if request.method == 'POST':
        Script.objects.create(
            name=request.POST.get('name'),
            script_type=request.POST.get('script_type'),
            content=request.POST.get('content'),
            description=request.POST.get('description'),
            created_by=request.user
        )
        return redirect('script_list')
    return render(request, 'script_manager/form.html', {
        'page_title': '新建脚本',
        'ai_models': AIModel.objects.all()
    })


@login_required
def script_edit(request, pk):
    script = get_object_or_404(Script, pk=pk)
    if request.method == 'POST':
        script.name = request.POST.get('name')
        script.script_type = request.POST.get('script_type')
        script.content = request.POST.get('content')
        script.description = request.POST.get('description')
        script.save()
        return redirect('script_list')
    return render(request, 'script_manager/form.html', {
        'script': script,
        'page_title': '编辑脚本',
        'ai_models': AIModel.objects.all()
    })


@login_required
def script_delete(request, pk):
    get_object_or_404(Script, pk=pk).delete()
    return redirect('script_list')


# ===========================
# AI 脚本优化
# ===========================

@login_required
@csrf_exempt
def script_optimize(request):
    if request.method != 'POST':
        return JsonResponse({'status': False, 'msg': 'Method not allowed'})

    code = request.POST.get('content')
    lang = request.POST.get('script_type', 'bash')
    model_id = request.POST.get('model_id')

    if not code: return JsonResponse({'status': False, 'msg': '脚本内容为空'})

    prompt = f"""
    你是一个资深的 DevOps 工程师。请优化以下 {lang} 脚本。

    原始内容:
    ```
    {code}
    ```

    请按以下 JSON 格式返回（不要用 Markdown 代码块包裹，直接返回 JSON 字符串）：
    {{
        "optimized_code": "这里放优化后的完整代码",
        "explanation": "这里列出修改点、安全隐患说明和性能优化建议"
    }}
    """

    result = ask_ai(prompt, model_id=model_id, system_role="You are a script optimizer.")

    if 'error' in result:
        return JsonResponse({'status': False, 'msg': result['error']})

    try:
        raw_json = result['content'].replace('```json', '').replace('```', '').strip()
        ai_data = json.loads(raw_json)
        return JsonResponse({'status': True, 'data': ai_data})
    except json.JSONDecodeError:
        return JsonResponse({'status': True, 'data': {
            'optimized_code': code,
            'explanation': result['content']
        }})


# ===========================
# 核心升级：批量执行脚本 (SFTP 模式)
# ===========================

@login_required
@csrf_exempt
def script_execute(request):
    """
    批量执行脚本：采用 SFTP 上传 -> 执行 -> 删除 的模式，兼容复杂脚本
    """
    if request.method != 'POST':
        return JsonResponse({'status': False, 'msg': 'Method not allowed'})

    script_id = request.POST.get('script_id')
    server_ids = request.POST.getlist('server_ids[]')

    if not script_id or not server_ids:
        return JsonResponse({'status': False, 'msg': '参数缺失'})

    script = get_object_or_404(Script, id=script_id)
    servers = Server.objects.filter(id__in=server_ids)

    # 单台服务器执行逻辑
    def run_one(server):
        client = None
        sftp = None
        remote_path = ""

        try:
            if not server.username or not server.password:
                return f"[{server.hostname}] 跳过：未配置账号密码"

            # 1. 建立连接
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                hostname=server.ip_address,
                port=server.port,
                username=server.username,
                password=server.password,
                timeout=10
            )

            # 2. 准备远程文件路径
            # 生成唯一文件名，防止冲突
            file_ext = '.py' if script.script_type == 'py' else '.sh'
            file_name = f"ops_{uuid.uuid4().hex}{file_ext}"
            remote_path = f"/tmp/{file_name}"

            # 3. SFTP 上传脚本内容
            sftp = client.open_sftp()
            with sftp.open(remote_path, 'w') as f:
                # 统一换行符为 \n，防止 Windows 编辑导致的 ^M 错误
                clean_content = script.content.replace('\r\n', '\n')
                f.write(clean_content)

            # 4. 赋予执行权限
            client.exec_command(f"chmod +x {remote_path}")

            # 5. 执行脚本
            # 根据类型选择解释器
            interpreter = '/usr/bin/python3' if script.script_type == 'py' else '/bin/bash'
            # -u 参数让 Python 不缓存 stdout/stderr，虽然这里是读完再返回，但好习惯
            exec_cmd = f"{interpreter} {remote_path}" if script.script_type == 'py' else f"{remote_path}"

            stdin, stdout, stderr = client.exec_command(exec_cmd)

            # 读取输出 (read() 返回 bytes，需要 decode)
            out_str = stdout.read().decode('utf-8', errors='replace').strip()
            err_str = stderr.read().decode('utf-8', errors='replace').strip()

            # 6. 构造返回结果
            output_msg = f"[{server.hostname}] 执行完成:\n"
            if out_str:
                output_msg += f"--- STDOUT ---\n{out_str}\n"
            if err_str:
                output_msg += f"--- STDERR ---\n{err_str}\n"
            if not out_str and not err_str:
                output_msg += "(无输出内容)\n"

            return output_msg + ("=" * 40)

        except Exception as e:
            return f"[{server.hostname}] 执行异常: {str(e)}\n" + ("=" * 40)

        finally:
            # 7. 清理现场 (删除临时文件)
            try:
                if client and remote_path:
                    client.exec_command(f"rm -f {remote_path}")
            except:
                pass

            if sftp: sftp.close()
            if client: client.close()

    # 使用线程池并发执行 (最大 20 并发)
    with ThreadPoolExecutor(max_workers=20) as executor:
        futures = [executor.submit(run_one, s) for s in servers]
        logs = [f.result() for f in futures]

    full_log = "\n".join(logs)

    # 记录执行历史
    ScriptLog.objects.create(
        script=script,
        user=request.user,
        target_servers=",".join([s.hostname for s in servers]),
        output=full_log
    )

    return JsonResponse({'status': True, 'log': full_log})