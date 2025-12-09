from django.urls import path
from . import views

urlpatterns = [
    # 集群管理
    path('clusters/', views.cluster_list, name='k8s_cluster_list'),
    path('clusters/delete/<int:pk>/', views.cluster_delete, name='k8s_cluster_delete'),

    # 资源列表
    path('pods/', views.pod_list, name='k8s_pod_list'),
    path('deployments/', views.deployment_list, name='k8s_deployment_list'),
    path('services/', views.service_list, name='k8s_service_list'),
    path('ingresses/', views.ingress_list, name='k8s_ingress_list'),

    # 资源操作
    path('deployments/scale/', views.deployment_scale, name='k8s_deployment_scale'),
    path('pods/log/', views.get_pod_log, name='k8s_pod_log'),
    path('diagnose/', views.k8s_diagnose, name='k8s_diagnose'),

    # YAML 操作
    path('create/', views.resource_create, name='k8s_resource_create'),
    path('analyze/', views.k8s_yaml_analyze, name='k8s_yaml_analyze'),
    path('daemonsets/', views.daemonset_list, name='k8s_daemonset_list'),
    path('statefulsets/', views.statefulset_list, name='k8s_statefulset_list'),

    # 终端入口
    path('shell/<str:pod_name>/', views.pod_terminal, name='k8s_pod_terminal'),
]