import json
import time
import os
import threading
import paramiko
from channels.generic.websocket import WebsocketConsumer
from django.conf import settings
from django.utils import timezone
from django.core.files.base import ContentFile
from .models import Server, TerminalLog


class SSHConsumer(WebsocketConsumer):
    def connect(self):
        self.user = self.scope["user"]
        if not self.user.is_authenticated:
            self.close()
            return

        self.server_id = self.scope['url_route']['kwargs']['id']
        self.ssh = None
        self.chan = None
        self.log_buffer = []  # 内存缓冲区，用于暂存日志

        try:
            self.server = Server.objects.get(id=self.server_id)
            self.accept()

            # === 1. 创建审计记录 ===
            self.terminal_log = TerminalLog.objects.create(
                user=self.user,
                server=self.server,
                channel_name=self.channel_name
            )

        except Server.DoesNotExist:
            self.close()

    def disconnect(self, close_code):
        # === 4. 连接断开时，保存录像文件 ===
        self.save_log_file()

        # 更新结束时间
        if hasattr(self, 'terminal_log'):
            self.terminal_log.end_time = timezone.now()
            self.terminal_log.save()

        if self.ssh:
            self.ssh.close()

    def receive(self, text_data):
        data = json.loads(text_data)
        if data.get('action') == 'connect':
            self.connect_to_ssh()
        elif data.get('action') == 'resize':
            if self.chan:
                self.chan.resize_pty(width=data['cols'], height=data['rows'])
        elif data.get('data'):
            if self.chan:
                self.chan.send(data['data'])

    def connect_to_ssh(self):
        try:
            self.ssh = paramiko.SSHClient()
            self.ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            # password 字段现在自动解密，用法不变
            self.ssh.connect(
                hostname=self.server.ip_address,
                port=self.server.port,
                username=self.server.username,
                password=self.server.password,
                timeout=10
            )

            self.chan = self.ssh.invoke_shell(term='xterm')

            t = threading.Thread(target=self.loop_read)
            t.daemon = True
            t.start()

            self.send(json.dumps({'message': f'Connected to {self.server.hostname} (Audit Enabled)...\r\n'}))

        except Exception as e:
            self.send(json.dumps({'message': f'Error: {str(e)}\r\n'}))
            self.close()

    def loop_read(self):
        """读取 SSH 数据 -> 发送 WebSocket + 写入日志"""
        while True:
            try:
                if self.chan.recv_ready():
                    data = self.chan.recv(1024)
                    if not data:
                        break

                    # 1. 发送给前端
                    try:
                        decoded_data = data.decode('utf-8', errors='ignore')
                        self.send(text_data=json.dumps({'data': decoded_data}))

                        # === 2. 写入缓冲区 (带上时间戳) ===
                        # 格式：[时间戳] 内容
                        # 这种格式方便后续回放
                        self.log_buffer.append(json.dumps({
                            'time': time.time(),
                            'data': decoded_data
                        }) + "\n")

                    except Exception:
                        pass
                else:
                    time.sleep(0.01)
            except Exception:
                break

    def save_log_file(self):
        """将缓冲区内容保存到文件"""
        if not self.log_buffer:
            return

        # 将列表合并为字符串
        content = "".join(self.log_buffer)

        # 保存到 FileField
        filename = f"audit_{self.terminal_log.id}_{int(time.time())}.jsonl"
        self.terminal_log.log_file.save(filename, ContentFile(content))