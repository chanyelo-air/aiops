from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from ..models.script import Script, ScriptHistory, TaskExecution, TaskLog
from ..models.server import Server, ServerGroup
from ..extensions import db

bp = Blueprint('scripts', __name__)


@bp.route('/', methods=['GET'])
@login_required
def list_scripts():
    scripts = Script.query.order_by(Script.updated_at.desc()).all()
    return jsonify({'scripts': [s.to_dict() for s in scripts]})


@bp.route('/<int:sid>', methods=['GET'])
@login_required
def get_script(sid):
    script = Script.query.get_or_404(sid)
    return jsonify({'script': script.to_dict()})


@bp.route('/', methods=['POST'])
@login_required
def create_script():
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': '脚本名称不能为空'}), 400

    script = Script(
        name=name,
        script_type=data.get('script_type', 'sh'),
        content=data.get('content', ''),
        description=data.get('description', ''),
        created_by=current_user.username,
    )
    db.session.add(script)
    db.session.flush()

    ScriptHistory.objects_create = ScriptHistory(
        script_id=script.id, version=1, content=script.content,
        created_by=current_user.username, memo='Initial',
    )
    db.session.add(ScriptHistory.objects_create)
    db.session.commit()
    return jsonify({'script': script.to_dict()}), 201


@bp.route('/<int:sid>', methods=['PUT'])
@login_required
def update_script(sid):
    script = Script.query.get_or_404(sid)
    data = request.get_json(silent=True) or {}

    old_content = script.content
    script.name = data.get('name', script.name)
    script.script_type = data.get('script_type', script.script_type)
    script.content = data.get('content', script.content)
    script.description = data.get('description', script.description)

    if old_content != script.content:
        last = ScriptHistory.query.filter_by(script_id=script.id).order_by(ScriptHistory.version.desc()).first()
        ver = (last.version + 1) if last else 1
        db.session.add(ScriptHistory(
            script_id=script.id, version=ver, content=old_content,
            created_by=current_user.username, memo=data.get('memo', 'Update'),
        ))

    db.session.commit()
    return jsonify({'script': script.to_dict()})


@bp.route('/<int:sid>', methods=['DELETE'])
@login_required
def delete_script(sid):
    script = Script.query.get_or_404(sid)
    db.session.delete(script)
    db.session.commit()
    return jsonify({'message': '脚本已删除'})


@bp.route('/<int:sid>/history', methods=['GET'])
@login_required
def get_history(sid):
    items = ScriptHistory.query.filter_by(script_id=sid).order_by(ScriptHistory.version.desc()).all()
    return jsonify({'history': [{
        'id': h.id, 'version': h.version, 'created_by': h.created_by,
        'created_at': h.created_at.isoformat() if h.created_at else None, 'memo': h.memo,
    } for h in items]})


@bp.route('/tasks', methods=['GET'])
@login_required
def list_tasks():
    tasks = TaskExecution.query.order_by(TaskExecution.start_time.desc()).limit(50).all()
    return jsonify({'tasks': [t.to_dict() for t in tasks]})


@bp.route('/tasks/<int:tid>', methods=['GET'])
@login_required
def get_task(tid):
    task = TaskExecution.query.get_or_404(tid)
    logs = task.logs.all()
    return jsonify({
        'task': task.to_dict(),
        'logs': [{
            'id': l.id,
            'server_hostname': l.server.hostname if l.server else '',
            'server_ip': l.server.ip_address if l.server else '',
            'status': l.status,
            'exit_code': l.exit_code,
            'stdout': l.stdout,
            'stderr': l.stderr,
        } for l in logs],
    })
