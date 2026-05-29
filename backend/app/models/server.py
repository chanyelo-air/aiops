import uuid
from datetime import datetime, timezone
from ..extensions import db


class ServerGroup(db.Model):
    __tablename__ = 'server_groups'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('server_groups.id'), nullable=True)

    children = db.relationship('ServerGroup', backref=db.backref('parent', remote_side='ServerGroup.id'), lazy='dynamic')
    servers = db.relationship('Server', backref='group', lazy='dynamic')

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'parent_id': self.parent_id}


class Server(db.Model):
    __tablename__ = 'servers'

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('server_groups.id'), nullable=True)
    hostname = db.Column(db.String(100), nullable=False)
    ip_address = db.Column(db.String(45), unique=True, nullable=False)
    port = db.Column(db.Integer, default=22)
    username = db.Column(db.String(50), default='root')
    password = db.Column(db.String(256), default='')
    cpu_cores = db.Column(db.Integer, default=1)
    memory_gb = db.Column(db.Integer, default=1)
    os_name = db.Column(db.String(100), default='CentOS 7.9')
    provider = db.Column(db.String(20), default='private')
    instance_id = db.Column(db.String(100), default='')
    status = db.Column(db.String(20), default='Running')
    use_agent = db.Column(db.Boolean, default=False)
    agent_token = db.Column(db.String(64), unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    metrics = db.relationship('ServerMetric', backref='server', lazy='dynamic', order_by='ServerMetric.created_at.desc()')

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.agent_token:
            self.agent_token = uuid.uuid4().hex

    def to_dict(self):
        return {
            'id': self.id,
            'group_id': self.group_id,
            'group_name': self.group.name if self.group else None,
            'hostname': self.hostname,
            'ip_address': self.ip_address,
            'port': self.port,
            'username': self.username,
            'cpu_cores': self.cpu_cores,
            'memory_gb': self.memory_gb,
            'os_name': self.os_name,
            'provider': self.provider,
            'status': self.status,
            'use_agent': self.use_agent,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ServerMetric(db.Model):
    __tablename__ = 'server_metrics'

    id = db.Column(db.Integer, primary_key=True)
    server_id = db.Column(db.Integer, db.ForeignKey('servers.id'), nullable=False)
    cpu_usage = db.Column(db.Float, default=0.0)
    mem_usage = db.Column(db.Float, default=0.0)
    disk_usage = db.Column(db.Float, default=0.0)
    load_1min = db.Column(db.Float, default=0.0)
    net_in = db.Column(db.Float, default=0.0)
    net_out = db.Column(db.Float, default=0.0)
    disk_read_rate = db.Column(db.Float, default=0.0)
    disk_write_rate = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    def to_dict(self):
        return {
            'cpu_usage': self.cpu_usage,
            'mem_usage': self.mem_usage,
            'disk_usage': self.disk_usage,
            'load_1min': self.load_1min,
            'net_in': self.net_in,
            'net_out': self.net_out,
            'disk_read_rate': self.disk_read_rate,
            'disk_write_rate': self.disk_write_rate,
            'created_at': self.created_at.strftime('%H:%M') if self.created_at else '',
        }


class CloudAccount(db.Model):
    __tablename__ = 'cloud_accounts'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    access_key = db.Column(db.String(100), nullable=False)
    secret_key = db.Column(db.String(256), nullable=False)
    region = db.Column(db.String(50), default='cn-hangzhou')
    type = db.Column(db.String(20), default='aliyun')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'access_key': self.access_key,
            'region': self.region,
            'type': self.type,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class TerminalLog(db.Model):
    __tablename__ = 'terminal_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    server_id = db.Column(db.Integer, db.ForeignKey('servers.id'), nullable=True)
    channel_name = db.Column(db.String(100), default='')
    log_file = db.Column(db.String(256), default='')
    start_time = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    end_time = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', backref='terminal_logs')
    server = db.relationship('Server', backref='terminal_logs')


class HighRiskAudit(db.Model):
    __tablename__ = 'high_risk_audits'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    server_id = db.Column(db.Integer, db.ForeignKey('servers.id'), nullable=False)
    command = db.Column(db.Text, nullable=False)
    risk_level = db.Column(db.String(20), default='High')
    action = db.Column(db.String(20), default='blocked')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User')
    server = db.relationship('Server')


class SSLCertificate(db.Model):
    __tablename__ = 'ssl_certificates'

    id = db.Column(db.Integer, primary_key=True)
    domain = db.Column(db.String(100), unique=True, nullable=False)
    port = db.Column(db.Integer, default=443)
    issuer = db.Column(db.String(200), default='')
    start_date = db.Column(db.DateTime, nullable=True)
    expire_date = db.Column(db.DateTime, nullable=True)
    remaining_days = db.Column(db.Integer, default=0)
    is_valid = db.Column(db.Boolean, default=True)
    error_msg = db.Column(db.Text, default='')
    auto_alert = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'domain': self.domain,
            'port': self.port,
            'issuer': self.issuer,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'expire_date': self.expire_date.isoformat() if self.expire_date else None,
            'remaining_days': self.remaining_days,
            'is_valid': self.is_valid,
            'error_msg': self.error_msg,
        }
