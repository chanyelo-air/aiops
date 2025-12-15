from django.urls import path
from . import views

urlpatterns = [
    path('list/', views.script_list, name='script_list'),
    path('add/', views.script_add, name='script_add'),
    path('edit/<int:pk>/', views.script_edit, name='script_edit'),
    path('delete/<int:pk>/', views.script_delete, name='script_delete'),
    path('<int:pk>/detail/', views.script_detail, name='script_detail'),
    # AI 接口
    path('optimize/', views.script_optimize, name='script_optimize'),

    # === 核心执行接口 ===
    path('execute/', views.script_execute, name='script_execute'),  # 1. 提交执行任务
    path('execute/status/', views.script_execute_status, name='script_execute_status'),  # 2. ★新增：轮询查询状态
]