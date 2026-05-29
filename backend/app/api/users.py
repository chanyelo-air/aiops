from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.user import User
from ..models.role import Role
from ..extensions import db
from .auth import _validate_password

bp = Blueprint('users', __name__)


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
def list_users():
    users = User.query.order_by(User.date_joined.desc()).all()
    return jsonify({'users': [u.to_dict() for u in users]})


@bp.route('/<int:uid>', methods=['GET'])
@login_required
@_admin_required
def get_user(uid):
    user = User.query.get_or_404(uid)
    return jsonify({'user': user.to_dict()})


@bp.route('/<int:uid>', methods=['PUT'])
@login_required
@_admin_required
def update_user(uid):
    user = User.query.get_or_404(uid)
    data = request.get_json(silent=True) or {}

    user.username = data.get('username', user.username)
    user.email = data.get('email', user.email)
    user.phone = data.get('phone', user.phone)
    user.department = data.get('department', user.department)

    is_superuser = data.get('is_superuser')
    if is_superuser is not None:
        if user.id == current_user.id and not is_superuser:
            return jsonify({'error': '不能取消自己的管理员权限'}), 400
        user.is_superuser = is_superuser

    db.session.commit()
    return jsonify({'user': user.to_dict()})


@bp.route('/<int:uid>/toggle', methods=['POST'])
@login_required
@_admin_required
def toggle_status(uid):
    user = User.query.get_or_404(uid)
    if user.id == current_user.id:
        return jsonify({'error': '不能禁用自己'}), 400
    user.is_active = not user.is_active
    db.session.commit()
    return jsonify({'user': user.to_dict()})


@bp.route('/<int:uid>', methods=['DELETE'])
@login_required
@_admin_required
def delete_user(uid):
    user = User.query.get_or_404(uid)
    if user.id == current_user.id:
        return jsonify({'error': '不能删除自己'}), 400
    db.session.delete(user)
    db.session.commit()
    return jsonify({'message': '用户已删除'})


@bp.route('/<int:uid>/reset-password', methods=['POST'])
@login_required
@_admin_required
def reset_password(uid):
    user = User.query.get_or_404(uid)
    data = request.get_json(silent=True) or {}
    new_password = data.get('new_password', '')

    errors = _validate_password(new_password)
    if errors:
        return jsonify({'error': '; '.join(errors)}), 400

    user.set_password(new_password)
    db.session.commit()
    return jsonify({'message': f'用户 {user.username} 密码已重置'})


@bp.route('/<int:uid>/roles', methods=['PUT'])
@login_required
@_admin_required
def update_roles(uid):
    user = User.query.get_or_404(uid)
    data = request.get_json(silent=True) or {}
    role_ids = data.get('role_ids', [])
    roles = Role.query.filter(Role.id.in_(role_ids)).all()
    user.roles = roles
    db.session.commit()
    return jsonify({'user': user.to_dict()})
