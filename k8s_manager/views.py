import yaml,json,os
from django.shortcuts import render, redirect, get_object_or_404
from kubernetes import client as k8s_client
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponseForbidden
# 引入工具和模型
from django.contrib import messages
from .utils import get_k8s_client, get_java_thread_dump, get_node_events
from .models import K8sCluster, NodeSnapshot
from ai_ops.models import AIModel
from ai_ops.utils import ask_ai
from collections import Counter
from django.db.models import Avg
from cmdb.models import ServerGroup, ServerGroupAuth
import paramiko
import logging
from ops_platform.celery import app as celery_app
from .tasks import k8s_node_add_task
import time
from celery.result import AsyncResult
from cmdb.models import Server
# ==========================================
# 通用辅助: 获取 K8s 上下文
# ==========================================
def get_common_context(request):
    """
    获取 Client, Cluster, Namespaces, AI Models
    """
    cluster_id = request.GET.get('cluster_id')
    namespace = request.GET.get('namespace')
    visible_clusters = get_user_clusters(request.user)
    current_cluster = None
    if not cluster_id and visible_clusters.exists():
        cluster_id = visible_clusters.first().id
    if cluster_id:
            # 使用 filter(...).first() 确保只能查到权限范围内的
        current_cluster = visible_clusters.filter(id=cluster_id).first()

    core_v1 = apps_v1 = net_v1 = None
    err = None
    # get_k8s_client 返回: (CoreV1, AppsV1, NetworkingV1, error, cluster_obj)
    if current_cluster:
        core_v1, apps_v1, net_v1, err, _ = get_k8s_client(current_cluster.id)
    else:
        if visible_clusters.exists():
            err = "请选择集群"
        else:
            err = "无可见集群权限"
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
        'current_cluster': current_cluster,
        'clusters': visible_clusters,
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
    apps_v1 = ctx['apps_v1']
    cluster = ctx['current_cluster']

    try:
        # === 1. 节点统计 ===
        nodes = core_v1.list_node().items
        node_stats = {
            'total': len(nodes),
            'ready': sum(1 for n in nodes if any(c.type == 'Ready' and c.status == 'True' for c in n.status.conditions))
        }
        node_stats['not_ready'] = node_stats['total'] - node_stats['ready']
        ctx['node_stats'] = node_stats

        # === 2. 资源水位 (基于 Agent 数据 - NodeSnapshot) ===
        # 计算该集群所有节点的平均 CPU/Mem 使用率
        snapshots = NodeSnapshot.objects.filter(cluster_token=cluster.token)
        usage_stats = snapshots.aggregate(
            avg_cpu=Avg('cpu_usage'),
            avg_mem=Avg('mem_usage'),
            avg_disk=Avg('disk_usage')
        )
        ctx['usage'] = {
            'cpu': round(usage_stats['avg_cpu'] or 0, 1),
            'mem': round(usage_stats['avg_mem'] or 0, 1),
            'disk': round(usage_stats['avg_disk'] or 0, 1)
        }

        # === 3. Pod 状态统计 ===
        all_pods = core_v1.list_pod_for_all_namespaces().items
        pod_phases = [p.status.phase for p in all_pods]
        ctx['pod_stats'] = dict(Counter(pod_phases))
        ctx['total_pods'] = len(all_pods)

        # === 4. 工作负载统计 (Ready/Total) ===
        # Deployment
        deps = apps_v1.list_deployment_for_all_namespaces().items
        ctx['deploy_stats'] = {
            'total': len(deps),
            'ready': sum(1 for d in deps if d.status.ready_replicas == d.spec.replicas)
        }
        # StatefulSet
        stss = apps_v1.list_stateful_set_for_all_namespaces().items
        ctx['sts_stats'] = {
            'total': len(stss),
            'ready': sum(1 for s in stss if s.status.ready_replicas == s.spec.replicas)
        }

        # === 5. 核心组件健康度 (kube-system) ===
        comp_map = {}
        target_components = ['kube-apiserver', 'kube-controller-manager', 'kube-scheduler', 'etcd', 'coredns']
        sys_pods = core_v1.list_namespaced_pod('kube-system').items

        for name in target_components:
            # 查找包含该名字的 Pod
            matched_pods = [p for p in sys_pods if name in p.metadata.name]
            if not matched_pods:
                status = 'Unknown'
            else:
                # 只要有一个不是 Running 就算 Unhealthy
                status = 'Healthy' if all(p.status.phase == 'Running' for p in matched_pods) else 'Unhealthy'
            comp_map[name] = status

        ctx['components'] = comp_map

        # === 6. 告警事件 ===
        events = core_v1.list_event_for_all_namespaces(limit=20).items
        # 按时间倒序
        events.sort(key=lambda x: x.last_timestamp or x.event_time or x.metadata.creation_timestamp, reverse=True)
        ctx['warnings'] = [e for e in events if e.type != 'Normal'][:10]

    except Exception as e:
        ctx['error'] = f"Dashboard Load Error: {str(e)}"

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
        if not (request.user.is_superuser or request.user.has_perm('k8s_manager.add_k8scluster')):
            return HttpResponseForbidden()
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


def get_user_clusters(user):
    """
    根据用户权限返回可见的 K8s 集群列表
    """
    if user.is_superuser:
        return K8sCluster.objects.all()

    # 1. 获取用户角色绑定的分组 ID
    my_role_ids = user.groups.values_list('id', flat=True)
    allowed_group_ids = ServerGroupAuth.objects.filter(
        role_id__in=my_role_ids
    ).values_list('server_group_id', flat=True)

    # 2. 过滤属于这些分组的集群
    # (注意：如果 cluster.group 为空，通常默认仅管理员可见，或者你可以决定是否让所有人可见)
    return K8sCluster.objects.filter(group_id__in=allowed_group_ids)


@login_required
def cluster_edit(request, pk):
    """编辑 K8s 集群 (用于修改分组或 KubeConfig)"""
    # 只有超级管理员可以管理集群配置
    if not request.user.is_superuser:
        return HttpResponse("Permission Denied", status=403)

    cluster = get_object_or_404(K8sCluster, pk=pk)

    if request.method == 'POST':
        cluster.name = request.POST.get('name')
        cluster.kubeconfig = request.POST.get('kubeconfig')

        # 更新分组
        group_id = request.POST.get('group_id')
        if group_id:
            cluster.group = ServerGroup.objects.get(id=group_id)
        else:
            cluster.group = None  # 设置为全局/未分组

        cluster.save()
        messages.success(request, f"集群 {cluster.name} 配置已更新")
        return redirect('k8s_cluster_list')

    # 获取所有分组供选择
    all_groups = ServerGroup.objects.all()

    return render(request, 'k8s/cluster_edit.html', {
        'cluster': cluster,
        'all_groups': all_groups
    })


# ==========================================
# 新增: 节点标签与污点管理
# ==========================================
@login_required
def node_details(request, node_name):
    """获取单个节点的 Labels 和 Taints 详情"""
    cluster_id = request.GET.get('cluster_id')
    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        node = v1.read_node(node_name)
        # 处理 Labels
        labels = node.metadata.labels or {}

        # 处理 Taints
        taints = []
        if node.spec.taints:
            for t in node.spec.taints:
                taints.append({'key': t.key, 'value': t.value, 'effect': t.effect})

        return JsonResponse({'status': True, 'labels': labels, 'taints': taints})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


@login_required
@csrf_exempt
def node_update(request):
    """更新节点的 Labels 和 Taints"""
    if request.method != 'POST':
        return JsonResponse({'status': False, 'msg': 'Method not allowed'})

    try:
        data = json.loads(request.body)
        cluster_id = data.get('cluster_id')
        node_name = data.get('node_name')
        new_labels = data.get('labels', {})
        new_taints_data = data.get('taints', [])

        v1, _, _, err, _ = get_k8s_client(cluster_id)
        if err: return JsonResponse({'status': False, 'msg': err})

        # 1. 获取当前节点对象
        node = v1.read_node(node_name)

        # 2. 更新 Labels (直接覆盖)
        node.metadata.labels = new_labels

        # 3. 更新 Taints
        # 需要将前端传来的字典列表转换为 V1Taint 对象列表
        taint_objs = []
        for t in new_taints_data:
            if t.get('key'):  # 过滤空key
                taint_objs.append(k8s_client.V1Taint(
                    key=t['key'],
                    value=t.get('value'),
                    effect=t.get('effect', 'NoSchedule')
                ))
        node.spec.taints = taint_objs

        # 4. 提交更新 (使用 replace_node 确保状态一致)
        v1.replace_node(node_name, node)

        return JsonResponse({'status': True})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


# ==========================================
# 新增: 节点运维 (调度、排水、删除)
# ==========================================
@login_required
@csrf_exempt
def node_cordon(request):
    """[AJAX] 设置节点调度状态 (Cordon/Uncordon)"""
    if request.method != 'POST': return JsonResponse({'status': False})

    data = json.loads(request.body)
    cluster_id = data.get('cluster_id')
    node_name = data.get('node_name')
    unschedulable = data.get('unschedulable')  # Boolean: True=停止调度, False=恢复调度

    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        body = {'spec': {'unschedulable': unschedulable}}
        v1.patch_node(node_name, body)
        action_str = "已停止调度 (Cordon)" if unschedulable else "已恢复调度 (Uncordon)"
        return JsonResponse({'status': True, 'msg': f'节点 {node_name} {action_str}'})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})


@login_required
@csrf_exempt
def node_drain(request):
    """[AJAX] 节点排水 (Cordon + Evict Pods)"""
    if request.method != 'POST': return JsonResponse({'status': False})

    data = json.loads(request.body)
    cluster_id = data.get('cluster_id')
    node_name = data.get('node_name')

    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        # 1. 先停止调度
        v1.patch_node(node_name, {'spec': {'unschedulable': True}})

        # 2. 获取节点上的所有 Pod
        pods = v1.list_pod_for_all_namespaces(field_selector=f'spec.nodeName={node_name}').items

        evicted = 0
        skipped = 0
        errors = []

        for pod in pods:
            # 跳过 DaemonSet (它们由 DS 控制器管理，不需要驱逐)
            owner = pod.metadata.owner_references[0].kind if pod.metadata.owner_references else ""
            if owner == "DaemonSet":
                skipped += 1
                continue

            # 跳过静态 Pod (Mirror Pod)
            if "kubernetes.io/config.source" in pod.metadata.annotations:
                skipped += 1
                continue

            try:
                # 构建驱逐请求
                eviction = k8s_client.V1Eviction(
                    metadata=k8s_client.V1ObjectMeta(name=pod.metadata.name, namespace=pod.metadata.namespace)
                )
                v1.create_namespaced_pod_eviction(pod.metadata.name, pod.metadata.namespace, eviction)
                evicted += 1
            except Exception as e:
                # 忽略 "Cannot evict pod as it does not exist" 这类错误
                if "Not Found" not in str(e):
                    errors.append(f"{pod.metadata.name}: {str(e)}")

        msg = f"排水操作完成。成功驱逐: {evicted}，跳过(DS/Static): {skipped}。"
        if errors: msg += f" 失败: {len(errors)} (详情见控制台)"

        return JsonResponse({'status': True, 'msg': msg, 'details': errors})

    except Exception as e:
        return JsonResponse({'status': False, 'msg': f"排水失败: {str(e)}"})


@login_required
@csrf_exempt
def node_delete(request):
    """[AJAX] 移除节点 (缩容)"""
    if request.method != 'POST': return JsonResponse({'status': False})

    data = json.loads(request.body)
    cluster_id = data.get('cluster_id')
    node_name = data.get('node_name')

    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        v1.delete_node(node_name)
        return JsonResponse({'status': True, 'msg': f"节点 {node_name} 已从集群移除 (缩容成功)"})
    except Exception as e:
        return JsonResponse({'status': False, 'msg': f"移除失败: {str(e)}"})



# ==========================================
# 新增: 节点扩容 (Add Node)
# ==========================================

@login_required
def node_candidates(request):
    """[AJAX] 获取可用于扩容的候选服务器列表 (来自 CMDB)"""
    cluster_id = request.GET.get('cluster_id')

    # 1. 获取当前集群已有的节点 IP
    v1, _, _, err, _ = get_k8s_client(cluster_id)
    existing_ips = set()
    if not err:
        try:
            nodes = v1.list_node().items
            for n in nodes:
                for addr in n.status.addresses:
                    if addr.type == "InternalIP": existing_ips.add(addr.address)
        except:
            pass

    # 2. 从 CMDB 获取所有 Running 状态的服务器
    servers = Server.objects.filter(status='Running')

    candidates = []
    for s in servers:
        # 排除已在集群中的节点
        if s.ip_address not in existing_ips:
            candidates.append({
                'id': s.id,
                'hostname': s.hostname,
                'ip': s.ip_address,
                'os': s.os_name,
                'cpu': s.cpu_cores,
                'mem': s.memory_gb
            })

    return JsonResponse({'status': True, 'candidates': candidates})




@login_required
def node_get_token(request):
    """[AJAX] 自动从 Master 节点获取 kubeadm join 命令"""
    cluster_id = request.GET.get('cluster_id')
    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err: return JsonResponse({'status': False, 'msg': err})

    try:
        # 1. 通过 K8s API 找到 Master 节点 IP
        # 兼容新老版本的 Label (control-plane 或 master)
        nodes = v1.list_node(label_selector='node-role.kubernetes.io/control-plane').items
        if not nodes:
            nodes = v1.list_node(label_selector='node-role.kubernetes.io/master').items

        if not nodes:
            return JsonResponse({'status': False, 'msg': '无法在集群中识别出 Master 节点'})

        master_ips = []
        for n in nodes:
            for addr in n.status.addresses:
                if addr.type == 'InternalIP':
                    master_ips.append(addr.address)

        # 2. 在 CMDB 中查找对应的 Master 服务器资产 (需要 SSH 权限)
        masters_in_cmdb = Server.objects.filter(ip_address__in=master_ips)

        if not masters_in_cmdb.exists():
            return JsonResponse({'status': False, 'msg': f'Master IP {master_ips} 未在 CMDB 中注册，无法 SSH 获取令牌'})

        # 3. 尝试 SSH 连接并生成令牌
        # 使用 --print-join-command 直接获取完整命令
        cmd = "sudo kubeadm token create --print-join-command"
        join_cmd = ""
        error_logs = []

        for server in masters_in_cmdb:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            try:
                pwd = str(server.password) if server.password else None
                client.connect(server.ip_address, port=server.port, username=server.username, password=pwd, timeout=5)

                stdin, stdout, stderr = client.exec_command(cmd)
                exit_status = stdout.channel.recv_exit_status()

                if exit_status == 0:
                    join_cmd = stdout.read().decode().strip()
                    client.close()
                    break  # 成功即退出
                else:
                    err_msg = stderr.read().decode().strip()
                    error_logs.append(f"{server.ip_address}: {err_msg}")
                    client.close()
            except Exception as e:
                error_logs.append(f"{server.ip_address}: {str(e)}")

        if join_cmd:
            return JsonResponse({'status': True, 'command': join_cmd})
        else:
            return JsonResponse({'status': False, 'msg': f'连接 Master 失败: {"; ".join(error_logs)}'})

    except Exception as e:
        return JsonResponse({'status': False, 'msg': str(e)})

logger = logging.getLogger(__name__)


def get_install_script_content():
    """读取同目录下的 install_k8s.sh 文件"""
    try:
        # 获取当前 views.py 文件所在的目录
        current_dir = os.path.dirname(os.path.abspath(__file__))
        script_path = os.path.join(current_dir,'install_k8s.sh')

        with open(script_path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        logger.error(f"读取安装脚本失败: {e}")
        return None



# ==========================================
# [新增] 任务状态查询接口
# ==========================================
@login_required
def node_task_status(request):
    """根据 task_id 查询 Celery 任务状态"""
    task_id = request.GET.get('task_id')
    if not task_id:
        return JsonResponse({'status': 'ERROR', 'msg': '缺少 task_id'})

    # [调试] 打印当前查询的 ID
    print(f"--- [Debug] Querying Task: {task_id} ---")

    # 1. 尝试使用全局 app 查询
    result = AsyncResult(task_id, app=celery_app)

    # [调试] 打印后端连接信息 (确认 Django 连的是哪个 Redis)
    backend_url = celery_app.conf.get('result_backend') or celery_app.conf.get('CELERY_RESULT_BACKEND')
    print(f"--- [Debug] Current Backend: {backend_url} ---")
    print(f"--- [Debug] Task State: {result.state} ---")

    response_data = {
        'state': result.state,
        'ready': result.ready(),
    }

    if result.ready():
        print(f"--- [Debug] Task Ready! Result: {result.result} ---")
        if result.successful():
            response_data['result'] = result.result
        else:
            response_data['result'] = str(result.result)

    return JsonResponse(response_data)


# ==========================================
# 辅助函数: 获取集群 Kubernetes 版本 (新增)
# ==========================================
def get_cluster_k8s_version(cluster_id):
    """
    通过 K8s API 获取集群控制平面的版本号。
    """
    v1, _, _, err, _ = get_k8s_client(cluster_id)
    if err or not v1: return None

    try:
        # 获取任意一个节点的版本信息，通常 Master 节点会准确
        nodes = v1.list_node().items
        if not nodes:
            return None

        # 查找 Master 节点版本 (使用 control-plane label)
        master_nodes = [n for n in nodes if
                        'node-role.kubernetes.io/control-plane' in n.metadata.labels or 'node-role.kubernetes.io/master' in n.metadata.labels]

        if master_nodes:
            # 提取版本号，例如 'v1.28.3'
            full_version = master_nodes[0].status.node_info.kubelet_version
            # 返回去掉 'v' 的版本号，例如 '1.28.3'
            return full_version.lstrip('v')

        # 如果找不到 Master 节点标签，返回第一个节点的版本
        return nodes[0].status.node_info.kubelet_version.lstrip('v')

    except Exception as e:
        logger.error(f"获取集群 {cluster_id} 版本失败: {str(e)}")
        return None


# ==========================================
# [修改] 扩容接口 (返回 task_id)
# ==========================================
@login_required
@csrf_exempt
def node_add_execute(request):
    """[AJAX] 提交节点扩容任务 (异步)"""
    if request.method != 'POST': return JsonResponse({'status': False})

    try:
        data = json.loads(request.body)
        server_ids = data.get('server_ids', [])
        join_command = data.get('join_command')
        auto_install = data.get('auto_install', False)
        cluster_id = data.get('cluster_id')  # 前端提交时必须包含 cluster_id

        if not server_ids: return JsonResponse({'status': False, 'msg': "未选择服务器"})
        if not join_command: return JsonResponse({'status': False, 'msg': "缺少 Join Command"})
        if not cluster_id: return JsonResponse({'status': False, 'msg': "缺少集群 ID"})

        k8s_version = None
        if auto_install:
            # 1. 自动安装模式下，查询 Master 版本
            k8s_version = get_cluster_k8s_version(cluster_id)
            if not k8s_version:
                return JsonResponse({'status': False, 'msg': "无法获取 Master 节点 Kubernetes 版本，无法自动安装。"})
            logger.info(f"Master Version detected: {k8s_version}")

        # 2. 调用 Celery 异步任务 (新任务签名包含 k8s_version)
        # 如果 auto_install=False, k8s_version 将是 None，任务中将安装最新版本
        task = k8s_node_add_task.delay(server_ids, join_command, auto_install, k8s_version)

        # === 修改点：返回 task_id ===
        return JsonResponse({
            'status': True,
            'task_id': task.id,  # 返回任务ID给前端
            'msg': f"已提交后台任务 (ID: {task.id})，正在执行..."
        })
    except Exception as e:
        logger.error(f"任务提交失败: {str(e)}")
        return JsonResponse({'status': False, 'msg': f"任务提交失败: {str(e)}"})