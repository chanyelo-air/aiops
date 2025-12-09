from django.db import models
from fernet_fields import EncryptedTextField  # 使用加密字段存储敏感的 KubeConfig


class K8sCluster(models.Model):
    """K8s 集群配置"""
    name = models.CharField("集群名称", max_length=50, unique=True, help_text="例如: 生产环境-北京")
    # 存储完整的 kubeconfig.yaml 文件内容
    kubeconfig = EncryptedTextField("KubeConfig内容", help_text="请粘贴 ~/.kube/config 的完整内容")
    version = models.CharField("K8s版本", max_length=20, blank=True)
    node_count = models.IntegerField("节点数", default=0)
    status = models.CharField("状态", max_length=20, default="Unknown")  # Active / Error

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name