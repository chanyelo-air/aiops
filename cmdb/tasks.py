# cmdb/tasks.py
from celery import shared_task
import paramiko
from .models import Server, ServerMetric


@shared_task
def collect_server_metrics():
    """
    [定时任务] 轮询所有 Running 状态的服务器，采集性能数据
    """
    servers = Server.objects.filter(status='Running')

    for server in servers:
        # 如果没有配置账号密码，跳过
        if not server.username or not server.password:
            continue

        try:
            # 1. 建立 SSH 连接
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                hostname=server.ip_address,
                port=server.port,
                username=server.username,
                password=server.password,
                timeout=5
            )

            # 2. 执行命令获取数据
            # 获取 CPU (使用 top 批处理模式)
            # cmd_cpu = "top -bn1 | grep 'Cpu(s)' | awk '{print $2 + $4}'"
            # 简化版: 获取空闲CPU算使用率 (100 - idle)
            stdin, stdout, stderr = client.exec_command(
                "top -bn1 | grep 'Cpu(s)' | sed 's/.*, *\([0-9.]*\)%* id.*/\\1/' | awk '{print 100 - $1}'")
            cpu_val = float(stdout.read().decode().strip() or 0)

            # 获取 内存 (free -m | grep Mem | awk '{print $3/$2 * 100.0}')
            stdin, stdout, stderr = client.exec_command("free -m | grep Mem | awk '{print $3/$2 * 100.0}'")
            mem_val = float(stdout.read().decode().strip() or 0)

            # 获取 负载 (uptime | awk -F'load average:' '{print $2}' | awk -F',' '{print $1}')
            stdin, stdout, stderr = client.exec_command(
                "uptime | grep -o 'load average: .*' | awk -F': ' '{print $2}' | awk -F',' '{print $1}'")
            load_val = float(stdout.read().decode().strip() or 0)

            # 3. 入库
            ServerMetric.objects.create(
                server=server,
                cpu_usage=round(cpu_val, 1),
                mem_usage=round(mem_val, 1),
                load_1min=load_val
            )

            client.close()

        except Exception as e:
            print(f"Error collecting metrics for {server.hostname}: {e}")

    return "Metrics Collection Completed"