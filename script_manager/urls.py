from django.urls import path
from . import views

urlpatterns = [
    path('list/', views.script_list, name='script_list'),
    path('add/', views.script_add, name='script_add'),
    path('edit/<int:pk>/', views.script_edit, name='script_edit'),
    path('delete/<int:pk>/', views.script_delete, name='script_delete'),
    path('optimize/', views.script_optimize, name='script_optimize'), # AI 接口
    path('execute/', views.script_execute, name='script_execute'),   # 执行接口
]