from django.urls import path
from . import views

urlpatterns = [
    # 集群与看板
    path('clusters/', views.cluster_list, name='k8s_cluster_list'),
    path('clusters/delete/<int:pk>/', views.cluster_delete, name='k8s_cluster_delete'),
    path('dashboard/', views.cluster_dashboard, name='k8s_cluster_dashboard'),
    path('dashboard/diagnose/', views.k8s_cluster_diagnose, name='k8s_cluster_diagnose'),

    # 资源
    path('nodes/', views.node_list, name='k8s_node_list'),
    path('nodes/diagnose/', views.k8s_node_diagnose, name='k8s_node_diagnose'),
    path('api/report/', views.api_node_report, name='k8s_node_report'),  # Agent 上报

    path('pods/', views.pod_list, name='k8s_pod_list'),
    path('pods/log/', views.get_pod_log, name='k8s_pod_log'),
    path('shell/<str:pod_name>/', views.pod_terminal, name='k8s_pod_terminal'),
    path('diagnose/', views.k8s_diagnose, name='k8s_diagnose'),

    path('deployments/', views.deployment_list, name='k8s_deployment_list'),
    path('deployments/scale/', views.deployment_scale, name='k8s_deployment_scale'),

    path('daemonsets/', views.daemonset_list, name='k8s_daemonset_list'),
    path('statefulsets/', views.statefulset_list, name='k8s_statefulset_list'),

    path('services/', views.service_list, name='k8s_service_list'),
    path('ingresses/', views.ingress_list, name='k8s_ingress_list'),

    # 创建与分析
    path('create/', views.resource_create, name='k8s_resource_create'),
    path('analyze/', views.k8s_yaml_analyze, name='k8s_yaml_analyze'),
]