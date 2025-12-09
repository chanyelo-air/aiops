from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'ws/k8s/shell/$', consumers.K8sShellConsumer.as_asgi()),
]