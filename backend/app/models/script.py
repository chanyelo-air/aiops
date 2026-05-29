from datetime import datetime, timezone
from ..extensions import db

task_servers = db.Table(
    'task_servers',
    db.Column('task_id', db.Integer, db.ForeignKey('task_executions.id'), primary_key=True),
    db.Column('server_id', db.Integer, db.ForeignKey('servers.id'), primary_key=True),
)


class Script(db.Model):
    __tablename__ = 'scripts'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    script_type = db.Column(db.String(10), default='sh')
    content = db.Column(db.Text, default='')
    description = db.Column(db.String(200), default='')
    is_dangerous = db.Column(db.Boolean, default=False)
    created_by = db.Column(db.String(50), default='system')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    history = db.relationship('ScriptHistory', backref='script', lazy='dynamic', order_by='ScriptHistory.version.desc()')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'script_type': self.script_type,
            'content': self.content,
            'description': self.description,
            'is_dangerous': self.is_dangerous,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class ScriptHistory(db.Model):
    __tablename__ = 'script_history'

    id = db.Column(db.Integer, primary_key=True)
    script_id = db.Column(db.Integer, db.ForeignKey('scripts.id'), nullable=False)
    version = db.Column(db.Integer, nullable=False)
    content = db.Column(db.Text, default='')
    created_by = db.Column(db.String(50), default='')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    memo = db.Column(db.String(200), default='')


class TaskExecution(db.Model):
    __tablename__ = 'task_executions'

    id = db.Column(db.Integer, primary_key=True)
    script_id = db.Column(db.Integer, db.ForeignKey('scripts.id'), nullable=True)
    user = db.Column(db.String(50), default='')
    concurrency = db.Column(db.Integer, default=5)
    timeout = db.Column(db.Integer, default=60)
    params = db.Column(db.JSON, default=dict)
    start_time = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    end_time = db.Column(db.DateTime, nullable=True)
    total_count = db.Column(db.Integer, default=0)
    success_count = db.Column(db.Integer, default=0)
    failed_count = db.Column(db.Integer, default=0)
    is_finished = db.Column(db.Boolean, default=False)

    script = db.relationship('Script', backref='executions')
    target_servers = db.relationship('Server', secondary=task_servers, backref='task_executions')
    logs = db.relationship('TaskLog', backref='execution', lazy='dynamic')

    def to_dict(self):
        return {
            'id': self.id,
            'script_name': self.script.name if self.script else '(deleted)',
            'user': self.user,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'total_count': self.total_count,
            'success_count': self.success_count,
            'failed_count': self.failed_count,
            'is_finished': self.is_finished,
        }


class TaskLog(db.Model):
    __tablename__ = 'task_logs'

    id = db.Column(db.Integer, primary_key=True)
    execution_id = db.Column(db.Integer, db.ForeignKey('task_executions.id'), nullable=False)
    server_id = db.Column(db.Integer, db.ForeignKey('servers.id'), nullable=False)
    status = db.Column(db.String(20), default='Pending')
    stdout = db.Column(db.Text, default='')
    stderr = db.Column(db.Text, default='')
    exit_code = db.Column(db.Integer, nullable=True)
    start_time = db.Column(db.DateTime, nullable=True)
    end_time = db.Column(db.DateTime, nullable=True)

    server = db.relationship('Server')
