from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.server import Server, ServerGroup, ServerMetric, SSLCertificate, CloudAccount
from ..models.role import ServerGroupAuth
from ..extensions import db

bp = Blueprint('servers', __name__)


def _get_visible_servers():
    """Return base queryset filtered by RBAC for non-admins."""
    if current_user.is_superuser:
        return Server.query
    role_ids = [r.id for r in current_user.roles]
    if not role_ids:
        return Server.query.filter(Server.id < 0)
    allowed_gids = [a.server_group_id for a in ServerGroupAuth.query.filter(ServerGroupAuth.role_id.in_(role_ids)).all()]
    return Server.query.filter(Server.group_id.in_(allowed_gids))


@bp.route('/', methods=['GET'])
@login_required
def list_servers():
    servers = _get_visible_servers().order_by(Server.created_at.desc()).all()
    groups = ServerGroup.query.all()
    return jsonify({
        'servers': [s.to_dict() for s in servers],
        'groups': [g.to_dict() for g in groups],
    })


@bp.route('/', methods=['POST'])
@login_required
def create_server():
    data = request.get_json(silent=True) or {}
    required = ['hostname', 'ip_address']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'{f} 不能为空'}), 400

    if Server.query.filter_by(ip_address=data['ip_address']).first():
        return jsonify({'error': 'IP地址已存在'}), 400

    server = Server(
        hostname=data['hostname'],
        ip_address=data['ip_address'],
        port=data.get('port', 22),
        username=data.get('username', 'root'),
        password=data.get('password', ''),
        cpu_cores=data.get('cpu_cores', 1),
        memory_gb=data.get('memory_gb', 1),
        os_name=data.get('os_name', 'CentOS 7.9'),
        provider=data.get('provider', 'private'),
        status=data.get('status', 'Running'),
        group_id=data.get('group_id'),
    )
    db.session.add(server)
    db.session.commit()
    return jsonify({'server': server.to_dict()}), 201


@bp.route('/<int:sid>', methods=['PUT'])
@login_required
def update_server(sid):
    server = Server.query.get_or_404(sid)
    data = request.get_json(silent=True) or {}

    for field in ['hostname', 'ip_address', 'port', 'username', 'cpu_cores', 'memory_gb', 'os_name', 'provider', 'status', 'group_id']:
        if field in data:
            setattr(server, field, data[field])
    if data.get('password'):
        server.password = data['password']

    db.session.commit()
    return jsonify({'server': server.to_dict()})


@bp.route('/<int:sid>', methods=['DELETE'])
@login_required
def delete_server(sid):
    server = Server.query.get_or_404(sid)
    db.session.delete(server)
    db.session.commit()
    return jsonify({'message': '服务器已删除'})


@bp.route('/<int:sid>/metrics', methods=['GET'])
@login_required
def get_metrics(sid):
    server = Server.query.get_or_404(sid)
    metrics = server.metrics.limit(20).all()
    return jsonify({'metrics': [m.to_dict() for m in reversed(metrics)]})


# --- Server Groups ---

@bp.route('/groups', methods=['GET'])
@login_required
def list_groups():
    groups = ServerGroup.query.all()
    return jsonify({'groups': [g.to_dict() for g in groups]})


@bp.route('/groups', methods=['POST'])
@login_required
def create_group():
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '分组名称不能为空'}), 400
    group = ServerGroup(name=name, parent_id=data.get('parent_id'))
    db.session.add(group)
    db.session.commit()
    return jsonify({'group': group.to_dict()}), 201


# --- SSL Certificates ---

@bp.route('/ssl', methods=['GET'])
@login_required
def list_ssl():
    certs = SSLCertificate.query.all()
    return jsonify({'certificates': [c.to_dict() for c in certs]})


@bp.route('/ssl', methods=['POST'])
@login_required
def add_ssl():
    data = request.get_json(silent=True) or {}
    domain = data.get('domain', '').strip()
    if not domain:
        return jsonify({'error': '域名不能为空'}), 400
    cert = SSLCertificate(domain=domain, port=data.get('port', 443))
    db.session.add(cert)
    db.session.commit()
    return jsonify({'certificate': cert.to_dict()}), 201


@bp.route('/ssl/<int:cid>', methods=['DELETE'])
@login_required
def delete_ssl(cid):
    cert = SSLCertificate.query.get_or_404(cid)
    db.session.delete(cert)
    db.session.commit()
    return jsonify({'message': '已删除'})
