import yaml
from kubernetes import client, config, stream
from .models import K8sCluster


def get_k8s_client(cluster_id=None):
    """
    获取 K8s 客户端 (通用入口)
    返回: (core_v1, apps_v1, net_v1, error_msg, cluster_obj)
    """
    cluster = None
    try:
        # 1. 确定使用哪个集群
        if cluster_id:
            try:
                cluster = K8sCluster.objects.get(id=cluster_id)
            except K8sCluster.DoesNotExist:
                return None, None, None, "指定的集群不存在", None
        else:
            # 默认取第一个
            cluster = K8sCluster.objects.first()

        if not cluster:
            return None, None, None, "未配置任何 K8s 集群，请先在【K8s集群管理】中添加。", None

        # 2. 从数据库加载 KubeConfig 字符串
        config_dict = yaml.safe_load(cluster.kubeconfig)

        # 3. 初始化配置
        client_config = client.Configuration()
        loader = config.kube_config.KubeConfigLoader(config_dict)
        loader.load_and_set(client_config)

        # 4. 实例化 API Client
        api_client = client.ApiClient(client_config)

        # 5. 返回各类 API 句柄
        core_v1 = client.CoreV1Api(api_client)  # Pod, Service, Namespace, Node, Event
        apps_v1 = client.AppsV1Api(api_client)  # Deployment, StatefulSet, DaemonSet
        net_v1 = client.NetworkingV1Api(api_client)  # Ingress

        return core_v1, apps_v1, net_v1, "", cluster

    except Exception as e:
        return None, None, None, f"集群连接失败: {str(e)}", cluster


def get_pod_events(core_v1, pod_name, namespace):
    """
    获取与该 Pod 相关的 K8s 事件 (用于分析启动失败/调度问题)
    """
    try:
        # field_selector 过滤只属于该 Pod 的事件
        events = core_v1.list_namespaced_event(
            namespace,
            field_selector=f"involvedObject.name={pod_name},involvedObject.kind=Pod"
        )
        event_msgs = []
        for e in events.items:
            # 格式：[Type] Reason: Message
            event_msgs.append(f"[{e.type}] {e.reason}: {e.message}")

        return "\n".join(event_msgs) if event_msgs else "无异常事件"
    except Exception as e:
        return f"获取事件失败: {str(e)}"


def get_node_events(core_v1, node_name):
    """
    获取与该 Node 相关的 K8s 事件 (用于分析节点故障)
    """
    try:
        # field_selector 过滤只属于该 Node 的事件
        events = core_v1.list_event_for_all_namespaces(
            field_selector=f"involvedObject.name={node_name},involvedObject.kind=Node"
        )
        event_msgs = []
        for e in events.items:
            # 格式：[Type] Reason: Message
            event_msgs.append(f"[{e.type}] {e.reason}: {e.message}")

        return "\n".join(event_msgs) if event_msgs else "无异常事件"
    except Exception as e:
        return f"获取节点事件失败: {str(e)}"


def get_java_thread_dump(core_v1, pod_name, namespace):
    """
    尝试进入 Pod 执行 jstack (用于 Java 死锁/卡顿分析)
    """
    try:
        # 优先尝试 jstack，如果 PID 1 不是 Java，尝试 kill -3 打印堆栈到 stdout
        exec_command = [
            '/bin/shell',
            '-c',
            'jstack 1 || kill -3 1'
        ]

        resp = stream.stream(core_v1.connect_get_namespaced_pod_exec,
                             pod_name,
                             namespace,
                             command=exec_command,
                             stderr=True, stdin=False,
                             stdout=True, tty=False)
        return resp
    except Exception as e:
        return f"无法获取堆栈 (非Java应用或容器缺JDK/权限不足): {str(e)}"