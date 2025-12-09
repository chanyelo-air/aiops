import yaml
import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from kubernetes import client as k8s_client

# 引入工具和模型
from .utils import get_k8s_client, get_java_thread_dump, get_node_events
from .models import K8sCluster, NodeSnapshot
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai


# ==========================================
# 通用辅助: 获取 K8s 上下文
# ==========================================
def get_common_context(request):
    """
    获取 Client, Cluster, Namespaces, AI Models
    """
    cluster_id = request.GET.get('cluster_id')
    namespace = request.GET.get('namespace')

    # get_k8s_client 返回: (CoreV1, AppsV1, NetworkingV1, error, cluster_obj)
    core_v1, apps_v1, net_v1, err, cluster = get_k8s_client(cluster_id)

    namespaces = []
    if core_v1:
        try:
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
        'clusters': K8sCluster.objects.all(),
        'namespaces': namespaces,
        'current_namespace': namespace,
        'ai_models': AIModel.objects.all()
    }


# ==========================================
# 1. 集群全景看板 (Dashboard) & AI 诊断
# ==========================================
@login_required
def cluster_dashboard(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/cluster_dashboard.html', ctx)

    core_v1 = ctx['core_v1']
    try:
        # A. 节点统计
        nodes = core_v1.list_node().items
        total = len(nodes)
        ready = sum(1 for n in nodes if any(c.type == 'Ready' and c.status == 'True' for c in n.status.conditions))
        ctx['node_stats'] = {'total': total, 'ready': ready, 'not_ready': total - ready}

        # B. 核心组件状态 (检查 kube-system Pods)
        comp_map = {
            'kube-apiserver': 'Unknown', 'kube-controller-manager': 'Unknown',
            'kube-scheduler': 'Unknown', 'etcd': 'Unknown', 'coredns': 'Unknown'
        }
        try:
            sys_pods = core_v1.list_namespaced_pod('kube-system').items
            for p in sys_pods:
                for cname in comp_map.keys():
                    if cname in p.metadata.name:
                        if p.status.phase == 'Running':
                            comp_map[cname] = 'Healthy'
                        elif comp_map[cname] != 'Healthy':
                            comp_map[cname] = 'Unhealthy'  # 只要有一个不健康就标记
        except:
            pass
        ctx['components'] = [{'name': k, 'status': v, 'msg': v} for k, v in comp_map.items()]

        # C. 告警事件 (Warning)
        events = core_v1.list_event_for_all_namespaces(limit=50).items
        events.sort(key=lambda x: x.last_timestamp or x.event_time or x.metadata.creation_timestamp, reverse=True)
        ctx['warnings'] = [e for e in events if e.type == 'Warning'][:20]

    except Exception as e:
        ctx['error'] = f"Dashboard Error: {str(e)}"

    return render(request, 'k8s/cluster_dashboard.html', ctx)


@login_required
@csrf_exempt
def k8s_cluster_diagnose(request):
    """[AJAX] AI 集群全景诊断"""
    if request.method != 'POST': return JsonResponse({'status': False})

    v1, _, _, err, _ = get_k8s_client(request.POST.get('cluster_id'))
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        nodes = v1.list_node().items
        not_ready = [n.metadata.name for n in nodes if
                     not any(c.type == 'Ready' and c.status == 'True' for c in n.status.conditions)]

        sys_pods = v1.list_namespaced_pod('kube-system').items
        bad_pods = [f"{p.metadata.name}({p.status.phase})" for p in sys_pods if p.status.phase != 'Running']

        events = v1.list_event_for_all_namespaces(limit=50).items
        warns = list(set([f"[{e.involved_object.kind}:{e.involved_object.name}] {e.reason}" for e in events if
                          e.type == 'Warning']))[:15]

        prompt = f"""
        作为 K8s 架构师进行集群体检。
        【节点】异常: {not_ready if not_ready else "无"}
        【组件】异常(kube-system): {bad_pods if bad_pods else "无"}
        【告警】近期 Warning: {warns if warns else "无"}

        请分析：1. 健康评分(0-100) 2. 潜在风险 3. 运维建议。
        """
        res = ask_ai(prompt, model_id=request.POST.get('model_id'), system_role="K8s Architect")
        return JsonResponse({'status': True, 'analysis': res.get('content', 'AI无响应')})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ==========================================
# 2. 节点管理 & Agent 上报 & 节点诊断
# ==========================================
@login_required
def node_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/node_list.html', ctx)
    try:
        nodes = ctx['core_v1'].list_node().items
        data = []
        for n in nodes:
            status = "NotReady"
            reason = ""
            for c in n.status.conditions:
                if c.type == "Ready":
                    if c.status == "True":
                        status = "Ready"
                    else:
                        reason = c.message

            ip = "-"
            for addr in n.status.addresses:
                if addr.type == "InternalIP": ip = addr.address

            data.append({
                'name': n.metadata.name, 'status': status, 'ip': ip,
                'role': 'Master' if 'node-role.kubernetes.io/control-plane' in n.metadata.labels else 'Worker',
                'version': n.status.node_info.kubelet_version,
                'os': n.status.node_info.os_image,
                'age': n.metadata.creation_timestamp,
                'reason': reason
            })
        ctx['nodes'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/node_list.html', ctx)


@csrf_exempt
def api_node_report(request):
    """Agent 上报接口"""
    if request.method != 'POST': return JsonResponse({'status': False}, status=405)
    token = request.headers.get('X-Cluster-Token')
    if not token: return JsonResponse({'status': False, 'msg': 'Missing Token'}, status=403)

    try:
        data = json.loads(request.body)
        NodeSnapshot.objects.update_or_create(
            cluster_token=token, node_name=data.get('node_name'),
            defaults={
                'node_ip': data.get('node_ip'),
                'kubelet_log': data.get('kubelet_log', ''),
                'proxy_log': data.get('proxy_log', ''),
                'runtime_status': data.get('runtime_status', ''),
                'cpu_usage': data.get('cpu', 0), 'mem_usage': data.get('mem', 0), 'disk_usage': data.get('disk', 0),
            }
        )
        return JsonResponse({'status': True})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)}, status=500)


@login_required
@csrf_exempt
def k8s_node_diagnose(request):
    """[AI] 节点诊断 (API状态 + Agent日志)"""
    if request.method != 'POST': return JsonResponse({'status': False})

    cluster_id = request.POST.get('cluster_id')
    node_name = request.POST.get('node_name')

    v1, _, _, err, cluster = get_k8s_client(cluster_id)
    if not v1: return JsonResponse({'status': False, 'msg': err})

    try:
        # A. K8s 状态
        node = v1.read_node(node_name)
        conds = "\n".join([f"{c.type}={c.status} ({c.message})" for c in node.status.conditions])
        events = get_node_events(v1, node_name)

        # B. Agent 日志
        try:
            snap = NodeSnapshot.objects.filter(cluster_token=cluster.token, node_name=node_name).first()
            os_logs = f"[Res] CPU:{snap.cpu_usage}% Disk:{snap.disk_usage}%\n[Kubelet]:\n{snap.kubelet_log[-1500:]}\n[Proxy]:\n{snap.proxy_log[-800:]}" if snap else "无Agent数据"
        except:
            os_logs = "读取Agent失败"

        prompt = f"诊断K8s节点故障。\nNode:{node_name}\n【K8s状态】:\n{conds}\n【Events】:\n{events}\n【底层日志】:\n{os_logs}\n请分析NotReady原因并给出修复命令。"

        res = ask_ai(prompt, model_id=request.POST.get('model_id'), system_role="K8s Expert")
        if 'error' in res: return JsonResponse({'status': False, 'msg': res['error']})
        return JsonResponse({'status': True, 'analysis': res['content']})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ==========================================
# 3. Pod 管理 (列表, 诊断, 日志, Shell)
# ==========================================
@login_required
def pod_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/pod_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['core_v1'].list_namespaced_pod(ns).items if ns else ctx[
            'core_v1'].list_pod_for_all_namespaces().items
        data = []
        for p in items:
            status = p.status.phase
            restarts = 0
            reason = ""
            if p.status.container_statuses:
                for c in p.status.container_statuses:
                    restarts += c.restart_count
                    if c.last_state.terminated:
                        if c.last_state.terminated.reason == "OOMKilled":
                            status, reason = "OOMKilled", "内存溢出"
                        elif c.last_state.terminated.reason != "Completed":
                            reason = c.last_state.terminated.reason
            data.append({'name': p.metadata.name, 'namespace': p.metadata.namespace, 'ip': p.status.pod_ip,
                         'node': p.spec.node_name, 'status': status, 'restarts': restarts,
                         'age': p.metadata.creation_timestamp, 'reason': reason})
        ctx['pods'] = data
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/pod_list.html', ctx)


@login_required
@csrf_exempt
def k8s_diagnose(request):
    """[AI] Pod 诊断"""
    if request.method != 'POST': return JsonResponse({'status': False})
    v1, _, _, err, _ = get_k8s_client(request.POST.get('cluster_id'))
    if err: return JsonResponse({'status': False, 'msg': err})

    pod, ns = request.POST.get('pod_name'), request.POST.get('namespace')
    try:
        try:
            logs = v1.read_namespaced_pod_log(pod, ns, tail_lines=300)
        except:
            logs = "无日志"
        try:
            status = str(v1.read_namespaced_pod(pod, ns).status)
        except:
            status = "无状态"

        thread_dump = ""
        if "Running" in status:
            thread_dump = get_java_thread_dump(v1, pod, ns)

        prompt = f"诊断K8s Pod: {pod}\nStatus:{status[:800]}\nLog:{logs[-2000:]}\nStack:{thread_dump[:2000]}\n分析OOM/死锁/异常并建议。"
        res = ask_ai(prompt, model_id=request.POST.get('model_id'), system_role="K8s Expert")

        if 'error' in res: return JsonResponse({'status': False, 'msg': res['error']})
        return JsonResponse({'status': True, 'analysis': res['content']})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


@login_required
@csrf_exempt
def get_pod_log(request):
    v1, _, _, err, _ = get_k8s_client(request.GET.get('cluster_id'))
    if err: return JsonResponse({'status': False, 'log': err})
    try:
        log = v1.read_namespaced_pod_log(request.GET.get('name'), request.GET.get('namespace'), tail_lines=500)
        return JsonResponse({'status': True, 'log': log})
    except Exception as e:
        return JsonResponse({'status': False, 'log': str(e)})


@login_required
def pod_terminal(request, pod_name):
    if not request.GET.get('cluster_id'): return HttpResponse("Missing cluster_id", status=400)
    return render(request, 'k8s/terminal.html', {
        'pod_name': pod_name, 'namespace': request.GET.get('namespace'), 'cluster_id': request.GET.get('cluster_id')
    })


# ==========================================
# 4. 工作负载 (Deploy, DS, STS)
# ==========================================
@login_required
def deployment_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/deployment_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['apps_v1'].list_namespaced_deployment(ns).items if ns else ctx[
            'apps_v1'].list_deployment_for_all_namespaces().items
        ctx['deployments'] = [{'name': d.metadata.name, 'namespace': d.metadata.namespace,
                               'ready': f"{d.status.ready_replicas or 0}/{d.spec.replicas}",
                               'replicas': d.spec.replicas, 'image': d.spec.template.spec.containers[0].image,
                               'age': d.metadata.creation_timestamp} for d in items]
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/deployment_list.html', ctx)


@login_required
def daemonset_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/daemonset_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['apps_v1'].list_namespaced_daemon_set(ns).items if ns else ctx[
            'apps_v1'].list_daemon_set_for_all_namespaces().items
        ctx['daemonsets'] = [
            {'name': d.metadata.name, 'namespace': d.metadata.namespace, 'desired': d.status.desired_number_scheduled,
             'ready': d.status.number_ready, 'image': d.spec.template.spec.containers[0].image,
             'age': d.metadata.creation_timestamp} for d in items]
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/daemonset_list.html', ctx)


@login_required
def statefulset_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/statefulset_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['apps_v1'].list_namespaced_stateful_set(ns).items if ns else ctx[
            'apps_v1'].list_stateful_set_for_all_namespaces().items
        ctx['statefulsets'] = [{'name': s.metadata.name, 'namespace': s.metadata.namespace,
                                'replicas': f"{s.status.ready_replicas or 0}/{s.spec.replicas}",
                                'image': s.spec.template.spec.containers[0].image, 'age': s.metadata.creation_timestamp}
                               for s in items]
    except Exception as e:
        ctx['error'] = str(e)
    return render(request, 'k8s/statefulset_list.html', ctx)


@login_required
@csrf_exempt
def deployment_scale(request):
    if request.method != 'POST': return JsonResponse({'status': False})
    _, apps_v1, _, err, _ = get_k8s_client(request.POST.get('cluster_id'))
    if err: return JsonResponse({'status': False, 'msg': err})
    try:
        apps_v1.patch_namespaced_deployment_scale(request.POST.get('name'), request.POST.get('namespace'),
                                                  {'spec': {'replicas': int(request.POST.get('replicas'))}})
        return JsonResponse({'status': True, 'msg': '扩缩容成功'})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ==========================================
# 5. 集群配置 & YAML & 网络
# ==========================================
@login_required
def cluster_list(request):
    if request.method == 'POST':
        K8sCluster.objects.create(name=request.POST.get('name'), kubeconfig=request.POST.get('kubeconfig'))
        return redirect('k8s_cluster_list')
    return render(request, 'k8s/cluster_list.html', {'clusters': K8sCluster.objects.all()})


@login_required
def cluster_delete(request, pk):
    get_object_or_404(K8sCluster, pk=pk).delete()
    return redirect('k8s_cluster_list')


@login_required
def resource_create(request):
    ctx = get_common_context(request)
    if request.method == 'POST':
        yaml_content = request.POST.get('yaml_content')
        v1 = ctx['core_v1']
        if v1:
            try:
                from kubernetes import utils
                for obj in yaml.safe_load_all(yaml_content):
                    if obj: utils.create_from_dict(v1.api_client, obj)
                ctx['create_success'] = "创建成功"
            except Exception as e:
                ctx['create_error'] = str(e)
    return render(request, 'k8s/resource_create.html', ctx)


@login_required
@csrf_exempt
def k8s_yaml_analyze(request):
    if request.method != 'POST': return JsonResponse({'status': False})
    res = ask_ai(f"审计YAML:\n{request.POST.get('yaml_content')}\n检查语法、安全、资源。", model_id=request.POST.get('model_id'),
                 system_role="K8s Auditor")
    if 'error' in res: return JsonResponse({'status': False, 'msg': res['error']})
    return JsonResponse({'status': True, 'analysis': res['content']})


@login_required
def service_list(request):
    ctx = get_common_context(request)
    if ctx['error']: return render(request, 'k8s/service_list.html', ctx)
    try:
        ns = ctx['current_namespace']
        items = ctx['core_v1'].list_namespaced_service(ns).items if ns else ctx[
            'core_v1'].list_service_for_all_namespaces().items
        ctx['services'] = [{'name': s.metadata.name, 'namespace': s.metadata.namespace, 'type': s.spec.type,
                            'cluster_ip': s.spec.cluster_ip,
                            'ports': ", ".join([f"{p.port}:{p.target_port}" for p in s.spec.ports]),
                            'age': s.metadata.creation_timestamp} for s in items]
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