from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.system_config import SystemConfig
from ..extensions import db

bp = Blueprint('settings', __name__)

LDAP_KEYS = ['ldap_enabled', 'ldap_server_url', 'ldap_bind_dn',
             'ldap_bind_password', 'ldap_user_search_base', 'ldap_user_filter']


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
def get_settings():
    configs = {}
    for k in LDAP_KEYS:
        item = SystemConfig.query.filter_by(key=k).first()
        configs[k] = item.value if item else ''
    return jsonify({'configs': configs})


@bp.route('/ldap', methods=['POST'])
@login_required
@_admin_required
def save_ldap():
    data = request.get_json(silent=True) or {}
    for k in LDAP_KEYS:
        val = data.get(k, '').strip()
        item = SystemConfig.query.filter_by(key=k).first()
        if item:
            item.value = val
        else:
            db.session.add(SystemConfig(key=k, value=val))
    db.session.commit()
    return jsonify({'message': 'LDAP 配置已更新'})
