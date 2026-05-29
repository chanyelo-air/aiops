from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.role import Role, ServerGroupAuth
from ..models.server import ServerGroup
from ..extensions import db

bp = Blueprint('roles', __name__)


def _admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_superuser:
            return jsonify({'error': '需要管理员权限'}), 403
        return f(*args, **kwargs)
    return decorated


@bp.route('/', methods=['GET'])
@login_required
@_admin_required
def list_roles():
    roles = Role.query.all()
    return jsonify({'roles': [r.to_dict() for r in roles]})


@bp.route('/', methods=['POST'])
@login_required
@_admin_required
def create_role():
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '角色名称不能为空'}), 400
    if Role.query.filter_by(name=name).first():
        return jsonify({'error': '角色名称已存在'}), 400

    role = Role(name=name)
    db.session.add(role)
    db.session.flush()

    group_ids = data.get('server_groups', [])
    for gid in group_ids:
        db.session.add(ServerGroupAuth(role_id=role.id, server_group_id=gid))

    db.session.commit()
    return jsonify({'role': role.to_dict()}), 201


@bp.route('/<int:rid>', methods=['PUT'])
@login_required
@_admin_required
def update_role(rid):
    role = Role.query.get_or_404(rid)
    data = request.get_json(silent=True) or {}

    name = data.get('name', role.name).strip()
    if name != role.name and Role.query.filter_by(name=name).first():
        return jsonify({'error': '角色名称已存在'}), 400
    role.name = name

    ServerGroupAuth.query.filter_by(role_id=role.id).delete()
    for gid in data.get('server_groups', []):
        db.session.add(ServerGroupAuth(role_id=role.id, server_group_id=gid))

    db.session.commit()
    return jsonify({'role': role.to_dict()})


@bp.route('/<int:rid>', methods=['DELETE'])
@login_required
@_admin_required
def delete_role(rid):
    role = Role.query.get_or_404(rid)
    db.session.delete(role)
    db.session.commit()
    return jsonify({'message': '角色已删除'})
