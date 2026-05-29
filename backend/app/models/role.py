from ..extensions import db


class Role(db.Model):
    __tablename__ = 'roles'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)

    server_group_auths = db.relationship('ServerGroupAuth', backref='role', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'user_count': self.users.count(),
            'server_groups': [a.server_group_id for a in self.server_group_auths],
        }


class ServerGroupAuth(db.Model):
    __tablename__ = 'server_group_auths'

    id = db.Column(db.Integer, primary_key=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False)
    server_group_id = db.Column(db.Integer, db.ForeignKey('server_groups.id'), nullable=False)

    __table_args__ = (db.UniqueConstraint('role_id', 'server_group_id'),)
