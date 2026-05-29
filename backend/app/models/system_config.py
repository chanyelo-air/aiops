from ..extensions import db


class SystemConfig(db.Model):
    __tablename__ = 'system_configs'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)
    value = db.Column(db.Text, default='')
    description = db.Column(db.String(100), default='')

    def to_dict(self):
        return {'key': self.key, 'value': self.value, 'description': self.description}
