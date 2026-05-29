from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.server import Server, ServerMetric
from ..models.role import ServerGroupAuth
from ..extensions import db

bp = Blueprint('dashboard', __name__)


@bp.route('/', methods=['GET'])
@login_required
def index():
    base_qs = Server.query
    if not current_user.is_superuser:
        role_ids = [r.id for r in current_user.roles]
        if role_ids:
            allowed_gids = [a.server_group_id for a in ServerGroupAuth.query.filter(ServerGroupAuth.role_id.in_(role_ids)).all()]
            base_qs = base_qs.filter(Server.group_id.in_(allowed_gids))
        else:
            base_qs = base_qs.filter(Server.id < 0)

    total_count = base_qs.count()
    running_servers = base_qs.filter_by(status='Running')
    running_count = running_servers.count()

    server_id = request.args.get('server_id', type=int)

    cpu_val = mem_val = load_val = 0.0
    sys_info = {}
    trend_data = []

    if server_id:
        server = base_qs.filter_by(id=server_id).first_or_404()
        latest = server.metrics.first()
        if latest:
            cpu_val = latest.cpu_usage
            mem_val = latest.mem_usage
            load_val = latest.load_1min

        sys_info = {
            'hostname': server.hostname,
            'os': server.os_name,
            'cpu_model': f'{server.cpu_cores} vCPU',
            'cores': server.cpu_cores,
            'load': load_val,
            'uptime': 'Running',
            'ip': server.ip_address,
        }
        metrics = list(server.metrics.limit(20).all())
        trend_data = [m.to_dict() for m in reversed(metrics)]
    else:
        all_servers = running_servers.all()
        metrics_list = []
        for s in all_servers:
            m = s.metrics.first()
            if m:
                metrics_list.append(m)
        if metrics_list:
            n = len(metrics_list)
            cpu_val = sum(m.cpu_usage for m in metrics_list) / n
            mem_val = sum(m.mem_usage for m in metrics_list) / n
            load_val = sum(m.load_1min for m in metrics_list) / n

        sys_info = {
            'hostname': 'Cluster Avg',
            'os': 'Mixed',
            'cpu_model': 'vCPU Pool',
            'cores': sum(s.cpu_cores for s in all_servers),
            'load': round(load_val, 2),
            'uptime': f'{len(all_servers)} Nodes',
            'ip': '-',
        }
        recent = ServerMetric.query.join(Server).filter(
            Server.status == 'Running'
        ).order_by(ServerMetric.created_at.desc()).limit(20).all()
        trend_data = [m.to_dict() for m in reversed(recent)]

    health = ((100 - cpu_val) + (100 - mem_val)) / 2
    if health < 0:
        health = 0
    online_rate = (running_count / total_count * 100) if total_count > 0 else 0

    servers_list = [{'id': s.id, 'hostname': s.hostname, 'ip_address': s.ip_address}
                    for s in running_servers.all()]

    return jsonify({
        'server_count': total_count,
        'running_count': running_count,
        'metrics': {
            'cpu': round(cpu_val, 1),
            'mem': round(mem_val, 1),
            'health': round(health, 1),
            'online_rate': round(online_rate, 1),
        },
        'sys_info': sys_info,
        'trend': trend_data,
        'servers': servers_list,
    })
