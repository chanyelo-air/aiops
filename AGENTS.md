# AGENTS.md

## Cursor Cloud specific instructions

### Project Overview
AiOps is a Django 4.x + Channels ASGI application (intelligent operations platform). It uses server-rendered templates (AdminLTE 3 + Bootstrap 4) with all static assets loaded from CDNs — there is no frontend build step.

### Required Services

| Service | How to Start |
|---------|-------------|
| Redis | `redis-server --requirepass 123456 --port 6379` |
| Daphne (web + WebSocket) | `daphne -b 0.0.0.0 -p 8000 ops_platform.asgi:application` |

Both require these environment variables:
```
export REDIS_HOST=127.0.0.1
export REDIS_PORT=6379
export REDIS_PASSWORD=123456
```

### Key Gotchas

- **`channels_redis` and `daphne` are not in `requirements.txt`** but are required. The update script installs them alongside `requirements.txt`.
- **`/workspace/static` directory does not exist in the repo** — Django emits `staticfiles.W004` warning. Create it with `mkdir -p static` or ignore the warning; all assets are served from CDNs anyway.
- **`reset_db.py` is interactive** — it prompts for `y` confirmation before wiping the database. Do not use it for automated setup. Instead, run `python3 manage.py makemigrations` and `python3 manage.py migrate` directly.
- **Database**: Dev mode uses SQLite (`db.sqlite3`), which ships pre-populated in the repo. Run `python3 manage.py migrate` to apply any pending migrations.
- **Superuser**: The repo ships with an `admin` superuser. If you need to reset its password: `python3 -c "import os,django; os.environ['DJANGO_SETTINGS_MODULE']='ops_platform.settings'; django.setup(); from system.models import User; u=User.objects.get(username='admin'); u.set_password('Admin@1234'); u.save()"`.
- **Django version**: Despite README saying "Django 4.x", `requirements.txt` pins `Django` without a version, so the latest (6.x) gets installed. This works fine.
- **Linting**: Use `python3 -m flake8` (install with `pip install flake8`). The codebase has pre-existing style warnings.
- **Tests**: `python3 manage.py test` — test files exist but contain no tests currently.
- **Build check**: `python3 manage.py check` runs Django system checks. `python3 manage.py collectstatic --noinput` collects static files.
- **Celery** (optional for most dev work): `celery -A ops_platform worker -l debug -P eventlet` — requires Redis.
- **Redis must be running** before starting Daphne, otherwise the Channels layer will fail on WebSocket connections.
