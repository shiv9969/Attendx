"""Application factory for AttendX."""
from datetime import timedelta

from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

import info
from .extensions import csrf, db, login_manager

WEAK_SECRETS = {"", "dev-only-change-me", "replace-with-a-long-random-string", "test-secret"}


def load_settings():
    """Load all application settings from the single central info.py file."""
    return {k: getattr(info, k) for k in dir(info) if k.isupper()}


def create_app(overrides=None):
    app = Flask(__name__)
    cfg = load_settings()
    cfg.update(overrides or {})

    if cfg["COOKIE_SECURE"] and cfg["SECRET_KEY"] in WEAK_SECRETS:
        raise RuntimeError("Set a strong SECRET_KEY in info.py before enabling COOKIE_SECURE.")
    if cfg["SECRET_KEY"] in WEAK_SECRETS:
        app.logger.warning("Weak or default SECRET_KEY in use. Change it before deploying.")

    cfg["SQLALCHEMY_DATABASE_URI"] = cfg["DATABASE_URL"]
    cfg["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}
    cfg["SESSION_COOKIE_SECURE"] = cfg["COOKIE_SECURE"]
    cfg["SESSION_COOKIE_HTTPONLY"] = True
    cfg["SESSION_COOKIE_SAMESITE"] = "Lax"
    cfg["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=cfg["SESSION_HOURS"])
    cfg["MAX_CONTENT_LENGTH"] = 1024 * 1024
    cfg["WTF_CSRF_TIME_LIMIT"] = 4 * 3600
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
            # Lightweight forward migration for databases created before SMS phone support.
            if "phone" not in {c["name"] for c in inspect(db.engine).get_columns("user")}:
                db.session.execute(text("ALTER TABLE user ADD COLUMN phone VARCHAR(20)"))
                db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception("User phone column migration failed")
        try:
            seed_admin(app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"])
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.error("Admin seed skipped", exc_info=True)
    return app
