from flask import Blueprint, request, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from ..models.user import User
from ..extensions import db
import re

bp = Blueprint('auth', __name__)


def _validate_password(password):
    errors = []
    if len(password) < 8:
        errors.append('密码长度至少8位')
    if not re.search(r'[A-Z]', password):
        errors.append('密码必须包含至少一个大写字母')
    if not re.search(r'[a-z]', password):
        errors.append('密码必须包含至少一个小写字母')
    if not re.search(r'[0-9]', password):
        errors.append('密码必须包含至少一个数字')
    if not re.search(r'[^A-Za-z0-9]', password):
        errors.append('密码必须包含至少一个特殊字符')
    return errors


@bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    username = data.get('username', '')
    password = data.get('password', '')

    user = User.query.filter_by(username=username).first()
    if user and user.check_password(password):
        if not user.is_active:
            return jsonify({'error': '账号被禁用或待审核，请联系管理员'}), 403
        login_user(user, remember=True)
        return jsonify({'user': user.to_dict()})
    return jsonify({'error': '用户名或密码错误'}), 401


@bp.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'message': 'ok'})


@bp.route('/me', methods=['GET'])
@login_required
def me():
    return jsonify({'user': current_user.to_dict()})


@bp.route('/register', methods=['POST'])
def register():
    data = request.get_json(silent=True) or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')
    password_confirm = data.get('password_confirm', '')

    if not username:
        return jsonify({'error': '用户名不能为空'}), 400
    if password != password_confirm:
        return jsonify({'error': '两次密码输入不一致'}), 400

    errors = _validate_password(password)
    if errors:
        return jsonify({'error': '; '.join(errors)}), 400

    if User.query.filter_by(username=username).first():
        return jsonify({'error': '用户名已存在'}), 400

    user = User(username=username, is_active=False)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify({'message': '注册成功，请等待管理员审核'}), 201


@bp.route('/change-password', methods=['POST'])
@login_required
def change_password():
    data = request.get_json(silent=True) or {}
    old_password = data.get('old_password', '')
    new_password = data.get('new_password', '')

    if not current_user.check_password(old_password):
        return jsonify({'error': '旧密码错误'}), 400

    errors = _validate_password(new_password)
    if errors:
        return jsonify({'error': '; '.join(errors)}), 400

    current_user.set_password(new_password)
    db.session.commit()
    return jsonify({'message': '密码修改成功'})
