from django.db import models
from system.models import User  # 假设你的 User 在 system 应用中


class Script(models.Model):
    """脚本库 (保持不变)"""
    TYPE_CHOICES = (('shell', 'Shell'), ('py', 'Python'))

    name = models.CharField("脚本名称", max_length=100)
    script_type = models.CharField("类型", max_length=10, choices=TYPE_CHOICES, default='shell')
    content = models.TextField("脚本内容")
    description = models.TextField("描述", blank=True)

    created_by = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="创建人")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self): return self.name


class ScriptLog(models.Model):
    """执行日志 (修改)"""
    STATUS_CHOICES = (
        ('running', '⏳ 执行中'),
        ('success', '✅ 完成'),
        ('failed', '❌ 失败'),
    )

    script = models.ForeignKey(Script, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    target_servers = models.TextField("目标服务器快照")

    # === 新增/修改字段 ===
    status = models.CharField("状态", max_length=20, choices=STATUS_CHOICES, default='running')
    start_time = models.DateTimeField("开始时间", auto_now_add=True)
    end_time = models.DateTimeField("结束时间", null=True, blank=True)
    output = models.TextField("执行结果聚合", blank=True, null=True)  # 允许为空，因为刚开始执行时没结果

    class Meta:
        ordering = ['-start_time']