from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, authenticate, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import Group
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib import messages
from django.db.models import Count, Avg
from django.utils.timezone import localtime  # 引入时区处理工具

# 引入相关模型
from .models import User, SystemConfig
from .forms import RoleForm
from cmdb.models import Server, ServerMetric, ServerGroup, ServerGroupAuth
from ai_ops.models import AIModel  # 引入 AI 模型用于仪表盘诊断


# ===========================
# 权限检查辅助函数
# ===========================
def is_admin(user):
    return user.is_superuser


# ===========================
# 认证与账户 (Auth)
# ===========================
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        u = request.POST.get('username')
        p = request.POST.get('password')
        user = authenticate(request, username=u, password=p)

        if user:
            if user.is_active:
                login(request, user)
                return redirect('dashboard')
            else:
                messages.error(request, "账号被禁用或待审核，请联系管理员")
        else:
            messages.error(request, "用户名或密码错误")

    return render(request, 'login.html')


def register_view(request):
    if request.method == 'POST':
        u = request.POST.get('username')
        p = request.POST.get('password')
        p_conf = request.POST.get('password_confirm')

        if p != p_conf:
            messages.error(request, "两次密码输入不一致")
        elif User.objects.filter(username=u).exists():
            messages.error(request, "用户名已存在")
        else:
            user = User.objects.create_user(username=u, password=p)
            user.is_active = False  # 默认未激活，需审批
            user.save()
            messages.success(request, "注册成功，请等待管理员审核")
            return redirect('login')

    return render(request, 'register.html')


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def change_own_password(request):
    """用户修改自己的密码"""
    if request.method == 'POST':
        form = PasswordChangeForm(user=request.user, data=request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)  # 保持登录状态
            messages.success(request, "密码修改成功")
            return redirect('dashboard')
    else:
        form = PasswordChangeForm(user=request.user)
    return render(request, 'password_change.html', {'form': form})


# ===========================
# 仪表盘 (Dashboard) - 核心逻辑
# ===========================
@login_required
def dashboard(request):
    # 1. 准备下拉框数据 (所有运行中的服务器)
    all_servers = Server.objects.filter(status='Running')
    server_id = request.GET.get('server_id')

    # 初始化默认值
    cpu_val = mem_val = load_val = 0
    sys_info = {}
    trend_qs = []

    # 定义需要查询的指标字段 (包含 CPU, 内存, 网络, 磁盘)
    metric_fields = ['created_at', 'cpu_usage', 'mem_usage', 'net_in', 'net_out', 'disk_usage']

    if server_id:
        # === 单机视图 ===
        current_server = get_object_or_404(Server, id=server_id)
        latest_metric = current_server.metrics.first()

        if latest_metric:
            cpu_val = latest_metric.cpu_usage
            mem_val = latest_metric.mem_usage
            load_val = latest_metric.load_1min

        sys_info = {
            'hostname': current_server.hostname,
            'os': current_server.os_name,
            'cpu_model': f"{current_server.cpu_cores} vCPU",
            'cores': current_server.cpu_cores,
            'load': load_val,
            'uptime': 'Running',
            'ip': current_server.ip_address
        }
        # 获取该机器最近20条记录作为趋势 (倒序取最新的20条，再正序排列)
        trend_qs = current_server.metrics.values(*metric_fields).order_by('-created_at')[:20][::-1]

    else:
        # === 集群平均视图 ===
        # 计算所有 Running 服务器最新指标的平均值
        metrics_list = [s.metrics.first() for s in all_servers if s.metrics.exists()]

        if metrics_list:
            count = len(metrics_list)
            cpu_val = sum(m.cpu_usage for m in metrics_list) / count
            mem_val = sum(m.mem_usage for m in metrics_list) / count
            load_val = sum(m.load_1min for m in metrics_list) / count

        sys_info = {
            'hostname': 'Cluster Avg',
            'os': 'Mixed',
            'cpu_model': 'vCPU Pool',
            'cores': sum(s.cpu_cores for s in all_servers),
            'load': round(load_val, 2),
            'uptime': f"{all_servers.count()} Nodes",
            'ip': '-'
        }
        # 简单取全局表最近记录演示趋势 (生产环境建议按时间聚合)
        trend_qs = ServerMetric.objects.values(*metric_fields).order_by('-created_at')[:20][::-1]

    # 计算健康度 (简单算法: 100 - CPU/Mem最大值)
    system_health = ((100 - cpu_val) + (100 - mem_val)) / 2
    if system_health < 0: system_health = 0

    # 统计在线率
    total_count = Server.objects.count()
    running_count = all_servers.count()
    online_rate = (running_count / total_count * 100) if total_count > 0 else 0

    context = {
        'page_title': '仪表盘',
        'all_servers': all_servers,
        'current_server_id': int(server_id) if server_id else None,

        'server_count': total_count,
        'running_count': running_count,

        'metrics': {
            'cpu': round(cpu_val, 1),
            'mem': round(mem_val, 1),
            'health': round(system_health, 1),
            'online_rate': round(online_rate, 1)
        },
        'sys_info': sys_info,

        # 图表数据源 (使用 localtime 转换时区)
        'trend_dates': [localtime(x['created_at']).strftime('%H:%M') for x in trend_qs],
        'trend_cpu': [x['cpu_usage'] for x in trend_qs],
        'trend_mem': [x['mem_usage'] for x in trend_qs],
        'trend_net_in': [x.get('net_in', 0) for x in trend_qs],  # 网络入站
        'trend_net_out': [x.get('net_out', 0) for x in trend_qs],  # 网络出站
        'trend_disk': [x.get('disk_usage', 0) for x in trend_qs],  # 磁盘使用率

        # AI 模型列表 (用于前端“AI 诊断”下拉框)
        'ai_models': AIModel.objects.all(),
    }
    return render(request, 'index.html', context)


# ===========================
# 用户管理 (User Management)
# ===========================
@login_required
@user_passes_test(is_admin)
def user_list(request):
    users = User.objects.all().order_by('-date_joined')
    return render(request, 'user_list.html', {'users': users, 'page_title': '用户管理'})


@login_required
@user_passes_test(is_admin)
def user_edit(request, user_id):
    """编辑用户 (修改基本信息 + 设为管理员)"""
    target_user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        target_user.username = request.POST.get('username')
        target_user.email = request.POST.get('email')
        target_user.phone = request.POST.get('phone')
        target_user.department = request.POST.get('department')

        # 处理管理员开关
        is_superuser = request.POST.get('is_superuser') == 'on'
        if target_user == request.user and not is_superuser:
            messages.error(request, "为了安全，您不能取消自己的管理员权限")
        else:
            target_user.is_superuser = is_superuser
            target_user.is_staff = is_superuser  # 同步开启后台登录权限

        target_user.save()
        messages.success(request, f"用户 {target_user.username} 信息已更新")
        return redirect('user_list')

    return render(request, 'user_form.html', {'target_user': target_user, 'page_title': '编辑用户'})


@login_required
@user_passes_test(is_admin)
def admin_reset_password(request, user_id):
    """管理员强制重置用户密码"""
    target_user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        form = SetPasswordForm(user=target_user, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, f"用户 {target_user.username} 的密码已重置")
            return redirect('user_list')
    else:
        form = SetPasswordForm(user=target_user)
    return render(request, 'password_reset.html', {'form': form, 'target_user': target_user})


@login_required
@user_passes_test(is_admin)
def toggle_user_status(request, user_id):
    """激活/禁用用户"""
    user = get_object_or_404(User, id=user_id)
    if user != request.user:
        user.is_active = not user.is_active
        user.save()
        messages.success(request, f"用户 {user.username} 状态已更新")
    return redirect('user_list')


@login_required
@user_passes_test(is_admin)
def delete_user(request, user_id):
    """删除用户"""
    user = get_object_or_404(User, id=user_id)
    if user != request.user:
        user.delete()
        messages.warning(request, f"用户 {user.username} 已删除")
    return redirect('user_list')


@login_required
@user_passes_test(is_admin)
def user_edit_role(request, user_id):
    """分配角色"""
    target_user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        role_ids = request.POST.getlist('roles')
        target_user.groups.set(role_ids)
        messages.success(request, "角色分配成功")
        return redirect('user_list')
    context = {
        'target_user': target_user,
        'all_roles': Group.objects.all(),
        'user_roles': target_user.groups.values_list('id', flat=True)
    }
    return render(request, 'user_role_edit.html', context)


# ===========================
# 角色管理 (Role - Data Permission)
# ===========================
@login_required
@user_passes_test(is_admin)
def role_list(request):
    roles = Group.objects.annotate(user_count=Count('user')).all()
    return render(request, 'role_list.html', {'roles': roles, 'page_title': '角色管理'})


@login_required
@user_passes_test(is_admin)
def role_create(request):
    """创建角色 + 绑定数据权限"""
    if request.method == 'POST':
        form = RoleForm(request.POST)
        if form.is_valid():
            role = form.save()
            # 获取勾选的服务器分组 ID
            group_ids = request.POST.getlist('server_groups')
            for gid in group_ids:
                if gid:
                    ServerGroupAuth.objects.create(role=role, server_group_id=gid)
            messages.success(request, "角色创建成功")
            return redirect('role_list')
    else:
        form = RoleForm()

    return render(request, 'role_form.html', {
        'form': form,
        'all_server_groups': ServerGroup.objects.all(),  # 供前端选择
        'page_title': '新建角色'
    })


@login_required
@user_passes_test(is_admin)
def role_edit(request, role_id):
    """编辑角色 + 更新数据权限"""
    role = get_object_or_404(Group, id=role_id)
    if request.method == 'POST':
        form = RoleForm(request.POST, instance=role)
        if form.is_valid():
            form.save()
            # 先清空旧权限
            ServerGroupAuth.objects.filter(role=role).delete()
            # 再添加新权限
            group_ids = request.POST.getlist('server_groups')
            bulk_list = [ServerGroupAuth(role=role, server_group_id=gid) for gid in group_ids if gid]
            ServerGroupAuth.objects.bulk_create(bulk_list)

            messages.success(request, "角色更新成功")
            return redirect('role_list')
    else:
        form = RoleForm(instance=role)

    # 获取当前已绑定的分组ID，用于前端回显选中状态
    current_group_ids = list(ServerGroupAuth.objects.filter(role=role).values_list('server_group_id', flat=True))

    return render(request, 'role_form.html', {
        'form': form,
        'role': role,
        'all_server_groups': ServerGroup.objects.all(),
        'current_group_ids': current_group_ids,
        'page_title': '编辑角色'
    })


@login_required
@user_passes_test(is_admin)
def role_delete(request, role_id):
    get_object_or_404(Group, id=role_id).delete()
    return redirect('role_list')


# ===========================
# 系统参数设置 (System Config)
# ===========================
@login_required
@user_passes_test(is_admin)
def sys_setting(request):
    """简单的 Key-Value 配置保存"""
    # 这里的 AI Key 配置其实已经被 ai_ops 模块取代了，保留是为了兼容旧的 Aliyun 配置
    keys = ['aliyun_ak', 'aliyun_sk', 'aliyun_region']

    if request.method == 'POST':
        for k in keys:
            SystemConfig.objects.update_or_create(key=k, defaults={'value': request.POST.get(k)})
        messages.success(request, "配置已保存")

    configs = {k: getattr(SystemConfig.objects.filter(key=k).first(), 'value', '') for k in keys}
    return render(request, 'settings.html', {'configs': configs, 'page_title': '系统参数'})