from django.db import models
from system.models import User


class Script(models.Model):
    """脚本库"""
    TYPE_CHOICES = (('sh', 'Shell'), ('py', 'Python'))

    name = models.CharField("脚本名称", max_length=100)
    script_type = models.CharField("类型", max_length=10, choices=TYPE_CHOICES, default='sh')
    content = models.TextField("脚本内容")
    description = models.TextField("描述", blank=True)

    created_by = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="创建人")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self): return self.name


class ScriptLog(models.Model):
    """执行日志"""
    script = models.ForeignKey(Script, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    target_servers = models.TextField("目标服务器快照")  # 记录当时执行的IP列表
    output = models.TextField("执行结果聚合")
    created_at = models.DateTimeField(auto_now_add=True)