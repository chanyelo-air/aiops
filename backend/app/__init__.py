import os
from flask import Flask
from flask_cors import CORS
from .extensions import db, login_manager, migrate, socketio
from .config import Config


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    CORS(app, supports_credentials=True, origins=app.config.get('CORS_ORIGINS', ['http://localhost:5173']))
    socketio.init_app(app, cors_allowed_origins="*", async_mode='eventlet')

    from .api import auth_bp, users_bp, roles_bp, servers_bp, scripts_bp, dashboard_bp, settings_bp
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(users_bp, url_prefix='/api/users')
    app.register_blueprint(roles_bp, url_prefix='/api/roles')
    app.register_blueprint(servers_bp, url_prefix='/api/servers')
    app.register_blueprint(scripts_bp, url_prefix='/api/scripts')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')
    app.register_blueprint(settings_bp, url_prefix='/api/settings')

    with app.app_context():
        db.create_all()
        _seed_admin(app)

    return app


def _seed_admin(app):
    from .models.user import User
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            email='admin@aiops.local',
            phone='',
            department='系统管理',
            is_superuser=True,
            is_active=True,
        )
        admin.set_password('Admin@1234')
        db.session.add(admin)
        db.session.commit()
