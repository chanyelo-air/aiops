import yaml
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from kubernetes import client as k8s_client

from .utils import get_k8s_client, get_java_thread_dump, get_pod_events
from .models import K8sCluster
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai


# ===========================
# 通用辅助: 获取上下文数据
# ===========================
def get_common_context(request):
    """
    获取 K8s 上下文：Client, Cluster, Namespaces, AI Models
    """
    cluster_id = request.GET.get('cluster_id')
    namespace = request.GET.get('namespace')  # 获取筛选的命名空间

    # get_k8s_client 返回: (CoreV1, AppsV1, NetworkingV1, error, cluster_obj)
    core_v1, apps_v1, net_v1, err, cluster = get_k8s_client(cluster_id)

    namespaces = []
    if core_v1:
        try:
            # 获取当前集群的所有 Namespace 用于下拉框
            ns_list = core_v1.list_namespace().items
            namespaces = [ns.metadata.name for ns in ns_list]
        except:
            pass

    return {
        'core_v1': core_v1,
        'apps_v1': apps_v1,
        'net_v1': net_v1,
        'error': err,
        'current_cluster': cluster,
        'clusters': K8sCluster.objects.all(),  # 供切换集群用
        'namespaces': namespaces,  # 供切换命名空间用
        'current_namespace': namespace,
        'ai_models': AIModel.objects.all()  # 供 AI 功能用
    }


# ===========================
# 1. 集群管理
# ===========================
@login_required
def cluster_list(request):
    if request.method == 'POST':
        K8sCluster.objects.create(
            name=request.POST.get('name'),
            kubeconfig=request.POST.get('kubeconfig')
        )
        return redirect('k8s_cluster_list')
    return render(request, 'k8s/cluster_list.html', {'clusters': K8sCluster.objects.all()})


@login_required
def cluster_delete(request, pk):
    get_object_or_404(K8sCluster, pk=pk).delete()
    return redirect('k8s_cluster_list')


# ===========================
# 2. 工作负载 (Deployment, DaemonSet, StatefulSet)
# ===========================
@login_required
def deployment_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/deployment_list.html', ctx)

    try:
        ns = ctx['current_namespace']
        # 根据命名空间筛选
        if ns:
            items = ctx['apps_v1'].list_namespaced_deployment(ns).items
        else:
            items = ctx['apps_v1'].list_deployment_for_all_namespaces().items

        data = [{
            'name': d.metadata.name,
            'namespace': d.metadata.namespace,
            'ready': f"{d.status.ready_replicas or 0}/{d.spec.replicas}",
            'replicas': d.spec.replicas,
            'image': d.spec.template.spec.containers[0].image,
            'age': d.metadata.creation_timestamp
        } for d in items]
        ctx['deployments'] = data
    except Exception as e:
        ctx['error'] = str(e)

    return render(request, 'k8s/deployment_list.html', ctx)


@login_required
def daemonset_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/daemonset_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        if ns:
            items = ctx['apps_v1'].list_namespaced_daemon_set(ns).items
        else:
            items = ctx['apps_v1'].list_daemon_set_for_all_namespaces().items
        data = [{
            'name': d.metadata.name,
            'namespace': d.metadata.namespace,
            'desired': d.status.desired_number_scheduled,
            'ready': d.status.number_ready,
            'image': d.spec.template.spec.containers[0].image,
            'age': d.metadata.creation_timestamp
        } for d in items]
        ctx['daemonsets'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/daemonset_list.html', ctx)


@login_required
def statefulset_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/statefulset_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        if ns:
            items = ctx['apps_v1'].list_namespaced_stateful_set(ns).items
        else:
            items = ctx['apps_v1'].list_stateful_set_for_all_namespaces().items
        data = [{
            'name': s.metadata.name,
            'namespace': s.metadata.namespace,
            'replicas': f"{s.status.ready_replicas or 0}/{s.spec.replicas}",
            'image': s.spec.template.spec.containers[0].image,
            'age': s.metadata.creation_timestamp
        } for s in items]
        ctx['statefulsets'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/statefulset_list.html', ctx)


@login_required
@csrf_exempt
def deployment_scale(request):
    """Deployment 扩缩容接口"""
    if request.method != 'POST': return JsonResponse({'status': False})

    cluster_id = request.POST.get('cluster_id')
    _, apps_v1, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        apps_v1.patch_namespaced_deployment_scale(
            request.POST.get('name'),
            request.POST.get('namespace'),
            {'spec': {'replicas': int(request.POST.get('replicas'))}}
        )
        return JsonResponse({'status': True, 'msg': '扩缩容成功'})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ===========================
# 3. Pod 管理 (核心: 列表, 日志, Shell, 诊断)
# ===========================
@login_required
def pod_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/pod_list.html', ctx)

    try:
        ns = ctx['current_namespace']
        if ns:
            items = ctx['core_v1'].list_namespaced_pod(ns).items
        else:
            items = ctx['core_v1'].list_pod_for_all_namespaces().items

        data = []
        for p in items:
            status = p.status.phase
            restarts = 0
            reason = ""

            # 深度解析容器状态
            if p.status.container_statuses:
                for c in p.status.container_statuses:
                    restarts += c.restart_count

                    if c.state.waiting:
                        reason = c.state.waiting.reason  # 如 CreateContainerConfigError
                    elif c.last_state.terminated:
                        if c.last_state.terminated.reason == "OOMKilled":
                            status = "OOMKilled"
                            reason = "内存溢出 (OOM)"
                        elif c.last_state.terminated.reason != "Completed":
                            reason = c.last_state.terminated.reason

            data.append({
                'name': p.metadata.name,
                'namespace': p.metadata.namespace,
                'ip': p.status.pod_ip,
                'node': p.spec.node_name,
                'status': status,
                'restarts': restarts,
                'age': p.metadata.creation_timestamp,
                'reason': reason
            })
        ctx['pods'] = data

    except Exception as e:
        ctx['error'] = str(e)

    return render(request, 'k8s/pod_list.html', ctx)


@login_required
@csrf_exempt
def get_pod_log(request):
    """获取 Pod 实时日志"""
    core_v1, _, _, err, _ = get_k8s_client(request.GET.get('cluster_id'))
    if err: return JsonResponse({'status': False, 'log': err})

    try:
        log = core_v1.read_namespaced_pod_log(
            request.GET.get('name'),
            request.GET.get('namespace'),
            tail_lines=500
        )
        return JsonResponse({'status': True, 'log': log})
    except Exception as e:
        return JsonResponse({'status': False, 'log': str(e)})


@login_required
def pod_terminal(request, pod_name):
    """WebShell 页面入口"""
    if not request.GET.get('cluster_id'):
        return HttpResponse("Missing cluster_id", status=400)

    return render(request, 'k8s/terminal.html', {
        'pod_name': pod_name,
        'namespace': request.GET.get('namespace'),
        'cluster_id': request.GET.get('cluster_id'),
        'container': request.GET.get('container')
    })


@login_required
@csrf_exempt
def k8s_diagnose(request):
    """
    [通用版] AI 智能诊断 Pod (支持任意语言 + 启动失败 + 异常重启)
    """
    if request.method != 'POST': return JsonResponse({'status': False})

    cluster_id = request.POST.get('cluster_id')
    pod_name = request.POST.get('pod_name')
    namespace = request.POST.get('namespace')
    model_id = request.POST.get('model_id')

    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        # 1. 获取 Pod 详细状态 (Exit Code, Reason)
        try:
            pod_obj = v1.read_namespaced_pod(pod_name, namespace)

            # 提取容器状态摘要 (重点关注 CrashLoopBackOff 和 OOM)
            container_states = []
            if pod_obj.status.container_statuses:
                for c in pod_obj.status.container_statuses:
                    state_str = f"Container {c.name}: Ready={c.ready} Restart={c.restart_count} "
                    if c.state.waiting:
                        state_str += f"[Waiting] Reason={c.state.waiting.reason} Msg={c.state.waiting.message}"
                    elif c.state.terminated:
                        state_str += f"[Terminated] Reason={c.state.terminated.reason} ExitCode={c.state.terminated.exit_code}"
                    elif c.state.running:
                        state_str += "[Running]"

                    if c.last_state.terminated:
                        state_str += f" | LastDie: {c.last_state.terminated.reason} (Code {c.last_state.terminated.exit_code})"

                    container_states.append(state_str)
            status_desc = "\n".join(container_states)

        except Exception as e:
            status_desc = f"获取状态失败: {str(e)}"

        # 2. 获取 K8s Events (分析启动失败、挂载失败)
        events = get_pod_events(v1, pod_name, namespace)

        # 3. 获取日志 (当前 + 上一轮)
        logs_current = ""
        logs_previous = ""

        try:
            logs_current = v1.read_namespaced_pod_log(pod_name, namespace, tail_lines=500)
        except:
            logs_current = "(无法获取当前日志)"

        # 尝试获取上一轮死掉时的日志 (这对 CrashLoopBackOff 很有用)
        try:
            logs_previous = v1.read_namespaced_pod_log(pod_name, namespace, previous=True, tail_lines=500)
        except:
            logs_previous = "(无上一轮日志)"

        # 4. 尝试获取 jstack (仅当是 Running 且可能是 Java 时)
        thread_dump = ""
        # 简单的启发式判断：如果 logs 里有 'java' 字样，或者用户没说，就试试
        if "Running" in status_desc:
            thread_dump = get_java_thread_dump(v1, pod_name, namespace)

        # 5. 构建全能 Prompt
        prompt = f"""
        请作为 K8s 和全栈开发专家，深入分析以下 Pod 故障。

        【基本信息】
        Pod: {pod_name} (NS: {namespace})

        【容器状态 (关键)】
        {status_desc}

        【K8s 事件 (Events - 分析启动/调度失败)】
        {events}

        【崩溃前最后日志 (Previous Logs - 分析重启原因)】
        {logs_previous[-2000:]}

        【当前运行日志 (Current Logs)】
        {logs_current[-2000:]}

        【Java 堆栈 (仅参考)】
        {thread_dump[:1000]}

        请进行深度推断并回答：
        1. **故障定性**：
           - 是启动失败（配置/依赖/镜像问题）？
           - 还是运行中崩溃（代码Bug/OOM/Panic）？
           - 还是资源不足（Evicted/Pending）？
        2. **语言与错误识别**：
           - 识别程序语言（Java/Go/Python/Node等）。
           - 提取关键报错（如 Traceback, Panic, Stacktrace, Segfault, OOM）。
        3. **根因分析**：结合 Exit Code 和日志，解释为什么会死掉。
        4. **修复建议**：给出具体的 K8s 配置调整或代码修复建议。
        """

        # 调用 AI
        result = ask_ai(prompt, model_id=model_id, system_role="SRE 专家")

        if 'error' in result: return JsonResponse({'status': False, 'msg': result['error']})
        return JsonResponse({'status': True, 'analysis': result['content']})

    except Exception as e:
        return JsonResponse({'status': False, 'msg': f"诊断流程异常: {str(e)}"})


# ===========================
# 4. 网络资源 (Service, Ingress)
# ===========================
@login_required
def service_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/service_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['core_v1'].list_namespaced_service(ns).items if ns else ctx[
            'core_v1'].list_service_for_all_namespaces().items
        data = [{'name': s.metadata.name, 'namespace': s.metadata.namespace, 'type': s.spec.type,
                 'cluster_ip': s.spec.cluster_ip,
                 'ports': ", ".join([f"{p.port}:{p.target_port}" for p in s.spec.ports]),
                 'age': s.metadata.creation_timestamp} for s in items]
        ctx['services'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/service_list.html', ctx)


@login_required
def ingress_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/ingress_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['net_v1'].list_namespaced_ingress(ns).items if ns else ctx[
            'net_v1'].list_ingress_for_all_namespaces().items
        data = []
        for i in items:
            rules = [f"{r.host} -> {[p.path for p in r.http.paths]}" for r in i.spec.rules] if i.spec.rules else []
            data.append({'name': i.metadata.name, 'namespace': i.metadata.namespace, 'rules': rules,
                         'age': i.metadata.creation_timestamp})
        ctx['ingresses'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/ingress_list.html', ctx)


# ===========================
# 5. 资源创建 (YAML + AI分析)
# ===========================
@login_required
def resource_create(request):
    ctx = get_common_context(request)
    if request.method == 'POST':
        yaml_content = request.POST.get('yaml_content')
        v1 = ctx['core_v1']
        if not v1:
            ctx['create_error'] = "集群未连接"
        else:
            try:
                from kubernetes import utils
                yaml_objects = yaml.safe_load_all(yaml_content)
                for obj in yaml_objects:
                    if obj: utils.create_from_dict(v1.api_client, obj)
                ctx['create_success'] = "资源创建成功！"
            except Exception as e:
                ctx['create_error'] = f"创建失败: {str(e)}"
    return render(request, 'k8s/resource_create.html', ctx)


@login_required
@csrf_exempt
def k8s_yaml_analyze(request):
    """YAML 智能分析"""
    if request.method != 'POST': return JsonResponse({'status': False})

    prompt = f"审计K8s YAML:\n{request.POST.get('yaml_content')}\n检查语法、安全隐患、资源限制。"
    res = ask_ai(prompt, model_id=request.POST.get('model_id'), system_role="K8s Auditor")
    if 'error' in res: return JsonResponse({'status': False, 'msg': res['error']})
    return JsonResponse({'status': True, 'analysis': res['content']})