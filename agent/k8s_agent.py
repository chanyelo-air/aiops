# k8s_agent.py
import time, json, os, socket, psutil, requests, subprocess

# 配置通过环境变量注入
SERVER_URL = os.getenv("SERVER_URL")     # http://django-ip:8000/k8s/api/report/
CLUSTER_TOKEN = os.getenv("CLUSTER_TOKEN") # 后台 Cluster 表里的 Token
NODE_NAME = os.getenv("NODE_NAME", socket.gethostname())
NODE_IP = os.getenv("NODE_IP", "127.0.0.1")

def run_host_cmd(cmd):
    # 使用 nsenter 进入宿主机 (PID 1) 执行命令
    full_cmd = f"nsenter -t 1 -m -u -i -n {cmd}"
    try:
        res = subprocess.run(full_cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
        return res.stdout.decode('utf-8', errors='ignore').strip()
    except: return "Cmd Failed"

def main():
    print(f"Agent Started on {NODE_NAME}. Target: {SERVER_URL}")
    while True:
        try:
            data = {
                "node_name": NODE_NAME, "node_ip": NODE_IP,
                "cpu": psutil.cpu_percent(), "mem": psutil.virtual_memory().percent,
                "disk": psutil.disk_usage('/').percent,
                # 抓取宿主机日志
                "kubelet_log": run_host_cmd("journalctl -u kubelet -n 50 --no-pager"),
                "proxy_log": run_host_cmd("journalctl -u kube-proxy -n 50 --no-pager"),
                "runtime_status": run_host_cmd("systemctl status containerd || systemctl status docker")
            }
            requests.post(SERVER_URL, json=data, headers={'X-Cluster-Token': CLUSTER_TOKEN}, timeout=10)
        except Exception as e: print(f"Error: {e}")
        time.sleep(60)

if __name__ == "__main__":
    main()