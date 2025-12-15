import json
import threading
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponseForbidden
# 引入相关模型
from .models import Script, ScriptLog
from cmdb.models import Server
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai

# 引入异步工具 (确保你已经创建了 script_manager/utils.py)
from .utils import run_task_in_background


# ===========================
# 1. 脚本管理 (CRUD)
# ===========================

@login_required
def script_list(request):
    scripts = Script.objects.all().order_by('-updated_at')
    # 这里假设你的 Server 模型有 status 字段，如果没有请去掉 filter
    servers = Server.objects.filter(status='Running')
    return render(request, 'script_manager/list.html', {
        'scripts': scripts,
        'servers': servers
    })


@login_required
def script_add(request):
    if not (request.user.is_superuser or request.user.has_perm('script_manager.add_script')):
        return HttpResponseForbidden("权限不足：需要添加脚本权限")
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
    if not (request.user.is_superuser or request.user.has_perm('script_manager.change_script')):
        return HttpResponseForbidden("权限不足")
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
    if not (request.user.is_superuser or request.user.has_perm('script_manager.change_script')):
        return HttpResponseForbidden("权限不足")
    get_object_or_404(Script, pk=pk).delete()
    return redirect('script_list')

@login_required
def script_detail(request, pk):
    """脚本详情页 (只读)"""
    script = get_object_or_404(Script, pk=pk)
    return render(request, 'script_manager/detail.html', {
        'script': script,
        'page_title': '脚本详情'
    })
# ===========================
# 2. AI 脚本优化
# ===========================

@login_required
@csrf_exempt
def script_optimize(request):
    if not request.user.is_superuser:
        return JsonResponse({'status': False, 'msg': '权限不足'})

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
    请按 JSON 格式返回：{{ "optimized_code": "...", "explanation": "..." }}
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
# 3. 核心升级：异步批量执行
# ===========================

@login_required
@csrf_exempt
def script_execute(request):
    """
    提交执行任务：创建日志记录 -> 启动后台线程 -> 立即返回
    """
    if request.method != 'POST':
        return JsonResponse({'status': False, 'msg': 'Method not allowed'})

    script_id = request.POST.get('script_id')
    server_ids = request.POST.getlist('server_ids[]')

    if not script_id or not server_ids:
        return JsonResponse({'status': False, 'msg': '参数缺失'})

    script = get_object_or_404(Script, id=script_id)
    servers = Server.objects.filter(id__in=server_ids)

    if not servers.exists():
        return JsonResponse({'status': False, 'msg': '未找到有效的服务器'})

    # 1. 创建日志 (状态: running)
    script_log = ScriptLog.objects.create(
        script=script,
        user=request.user,
        target_servers=",".join([s.hostname for s in servers]),
        status='running',
        output='任务已提交后台，正在初始化执行环境...'
    )

    # 2. 启动线程 (后台执行)
    try:
        task_thread = threading.Thread(
            target=run_task_in_background,
            args=(script_log.id, script.content, script.script_type, list(servers))
        )
        task_thread.daemon = True
        task_thread.start()

        return JsonResponse({
            'status': True,
            'msg': '指令已转入后台异步执行',
            'task_id': script_log.id
        })

    except Exception as e:
        script_log.status = 'failed'
        script_log.output = f"线程启动失败: {str(e)}"
        script_log.save()
        return JsonResponse({'status': False, 'msg': f'启动失败: {str(e)}'})


# ===========================
# 4. ★ 你缺失的部分：状态轮询接口
# ===========================

@login_required
def script_execute_status(request):
    """
    前端 JS 轮询此接口，获取最新日志和状态
    """
    task_id = request.GET.get('task_id')
    if not task_id:
        return JsonResponse({'status': False, 'msg': 'Task ID is required'})

    try:
        # 获取任务日志
        log = ScriptLog.objects.get(id=task_id)

        # 简单权限控制：如果需要限制只能看自己的，取消下面注释
        # if log.user != request.user:
        #     return JsonResponse({'status': False, 'msg': 'Permission Denied'})

        return JsonResponse({
            'status': True,
            'task_status': log.status,  # running / success / failed
            'output': log.output,  # 实时日志
        })
    except ScriptLog.DoesNotExist:
        return JsonResponse({'status': False, 'msg': '任务不存在'})


