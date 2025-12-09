import time
import requests
import paramiko
import logging
from concurrent.futures import ThreadPoolExecutor
from django.core.management.base import BaseCommand
from apscheduler.schedulers.blocking import BlockingScheduler
from django.conf import settings
from cmdb.models import Server, ServerMetric

logger = logging.getLogger(__name__)


def collect_single_server(server_id):
    try:
        # 重新获取对象，防止数据库连接过期
        server = Server.objects.get(id=server_id)

        # 初始化指标
        cpu, mem, disk, load, net_in, net_out = 0, 0, 0, 0, 0, 0

        # ==========================================
        # 模式 A: Agent 拉取 (HTTP GET)
        # ==========================================
        if server.use_agent:
            # 默认 Agent 端口 10050
            agent_url = f"http://{server.ip_address}:10050/metrics"
            try:
                resp = requests.get(agent_url, timeout=3)
                if resp.status_code == 200:
                    data = resp.json()
                    cpu = data.get('cpu', 0)
                    mem = data.get('mem', 0)
                    disk = data.get('disk', 0)
                    load = data.get('load', 0)
                    net_in = data.get('net_in', 0)
                    net_out = data.get('net_out', 0)
                    logger.info(f"[Agent] {server.hostname}: CPU={cpu}%")
                else:
                    logger.warning(f"[Agent] {server.hostname} HTTP {resp.status_code}")
                    return  # 采集失败不入库
            except Exception as e:
                logger.error(f"[Agent] {server.hostname} Connect Failed: {e}")
                return

        # ==========================================
        # 模式 B: SSH 拉取 (Agentless)
        # ==========================================
        else:
            if not server.username or not server.password:
                return

            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                hostname=server.ip_address, port=server.port,
                username=server.username, password=server.password, timeout=10
            )

            # 1. CPU
            _, out, _ = client.exec_command(
                "top -bn1 | grep 'Cpu(s)' | sed 's/.*, *\([0-9.]*\)%* id.*/\\1/' | awk '{print 100 - $1}'")
            cpu = float(out.read().decode().strip() or 0)

            # 2. 内存
            _, out, _ = client.exec_command("free -m | grep Mem | awk '{print $3/$2 * 100.0}'")
            mem = float(out.read().decode().strip() or 0)

            # 3. 负载
            _, out, _ = client.exec_command(
                "uptime | grep -o 'load average: .*' | awk -F': ' '{print $2}' | awk -F',' '{print $1}'")
            load = float(out.read().decode().strip() or 0)

            # 4. 磁盘 (新增)
            _, out, _ = client.exec_command("df -h / | tail -1 | awk '{print $5}' | sed 's/%//'")
            disk = float(out.read().decode().strip() or 0)

            # 5. 网络流量 (两次采样)
            cmd_net = "cat /proc/net/dev | grep -v lo | awk 'BEGIN{rx=0;tx=0} NR>2{rx+=$2;tx+=$10} END{print rx,tx}'"
            _, out1, _ = client.exec_command(cmd_net)
            r1, t1 = map(int, out1.read().decode().split())

            time.sleep(1)  # 阻塞1秒计算速率

            _, out2, _ = client.exec_command(cmd_net)
            r2, t2 = map(int, out2.read().decode().split())

            net_in = round((r2 - r1) / 1024, 2)
            net_out = round((t2 - t1) / 1024, 2)

            client.close()
            logger.info(f"[SSH] {server.hostname}: CPU={cpu}%")

        # ==========================================
        # 数据入库
        # ==========================================
        ServerMetric.objects.create(
            server=server,
            cpu_usage=round(cpu, 1),
            mem_usage=round(mem, 1),
            disk_usage=round(disk, 1),
            load_1min=load,
            net_in=net_in,
            net_out=net_out
        )

    except Exception as e:
        logger.error(f"[Error] {server_id}: {str(e)}")


def job_collect_all():
    logger.info("--- Start Collection Cycle ---")
    servers = Server.objects.filter(status='Running')
    if not servers.exists(): return

    # 使用线程池并发采集 (Agent模式HTTP快，SSH模式慢，多线程很有必要)
    with ThreadPoolExecutor(max_workers=20) as executor:
        for server in servers:
            executor.submit(collect_single_server, server.id)


class Command(BaseCommand):
    help = "启动监控采集进程 (Hybrid Mode)"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('Monitor Agent Started...'))
        scheduler = BlockingScheduler(timezone=settings.TIME_ZONE)
        # 每 60 秒采集一次
        scheduler.add_job(job_collect_all, 'interval', seconds=60, id='collect_metrics', replace_existing=True,
                          max_instances=1)
        try:
            job_collect_all()  # 立即跑一次
            scheduler.start()
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")