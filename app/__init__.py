"""Application factory for AttendX."""
import os
from datetime import timedelta

from flask import Flask
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

from .extensions import csrf, db, login_manager

WEAK_SECRETS = {"", "dev-only-change-me", "replace-with-a-long-random-string", "test-secret"}


def load_settings():
    """info.py is the main config; info_local.py overrides it; env vars can override last."""
    import info

    cfg = {k: getattr(info, k) for k in dir(info) if k.isupper()}
    try:
        import info_local
        cfg.update({k: getattr(info_local, k) for k in dir(info_local) if k.isupper()})
    except ImportError:
        pass
    for key, default in list(cfg.items()):
        if key not in os.environ:
            continue
        raw = os.environ[key]
        try:
            if isinstance(default, bool):
                cfg[key] = raw.strip().lower() in ("1", "true", "yes", "on")
            elif isinstance(default, int):
                cfg[key] = int(raw)
            else:
                cfg[key] = raw
        except ValueError as exc:
            raise RuntimeError(f"Environment variable {key} has an invalid value: {raw!r}") from exc
    return cfg


def create_app(overrides=None):
    app = Flask(__name__)
    cfg = load_settings()
    cfg.update(overrides or {})

    if cfg["COOKIE_SECURE"] and cfg["SECRET_KEY"] in WEAK_SECRETS:
        raise RuntimeError("Set a strong SECRET_KEY in info_local.py before enabling COOKIE_SECURE.")
    if cfg["SECRET_KEY"] in WEAK_SECRETS:
        app.logger.warning("Weak or default SECRET_KEY in use. Change it before deploying.")

    cfg["SQLALCHEMY_DATABASE_URI"] = cfg["DATABASE_URL"]
    cfg["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}  # survive dropped DB connections
    cfg["SESSION_COOKIE_SECURE"] = cfg["COOKIE_SECURE"]
    cfg["SESSION_COOKIE_HTTPONLY"] = True
    cfg["SESSION_COOKIE_SAMESITE"] = "Lax"
    cfg["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=cfg["SESSION_HOURS"])
    cfg["MAX_CONTENT_LENGTH"] = 1024 * 1024        # reject bodies over 1 MB
    cfg["WTF_CSRF_TIME_LIMIT"] = 4 * 3600          # forms stay valid for a long lecture
    app.config.from_mapping(cfg)

    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    csrf.init_app(app)

    from .hardening import register_error_handlers, register_security_headers
    from .routes.auth import bp as auth_bp
    from .routes.main import bp as main_bp
    register_error_handlers(app)
    register_security_headers(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    # Startup must not crash if the DB is briefly unavailable: /health reports it instead.
    with app.app_context():
        from .models import seed_admin
        try:
            db.create_all()
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("create_all failed (DB unavailable or another worker is migrating)", exc_info=True)
        try:
            seed_admin(app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"])
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Admin seed skipped", exc_info=True)
    return app
