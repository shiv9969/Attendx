"""Friendly error pages, security headers and a last-resort guard for unexpected failures."""
from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from .extensions import db

FALLBACK_500 = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>AttendX</title></head>
<body style="font-family:system-ui;background:#07080d;color:#e9ebf5;padding:32px">
<h1>Something went wrong</h1><p>The problem has been logged. Please try again in a moment.</p>
<p><a style="color:#b1a4ff" href="/">Back to AttendX</a></p></body></html>"""

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'")


def register_error_handlers(app):
    @app.errorhandler(CSRFError)
    def csrf_failed(err):
        flash("Your form expired. Please submit it again.", "error")
        return redirect(url_for("main.index"))

    @app.errorhandler(HTTPException)
    def http_error(err):
        return render_template("error.html", code=err.code, heading=err.name,
                               message=err.description or "Something went wrong."), err.code

    @app.errorhandler(Exception)
    def unexpected_error(err):
        try:
            db.session.rollback()
        except Exception:
            pass
        current_app.logger.exception("Unhandled error on %s %s", request.method, request.path)
        return FALLBACK_500, 500


def register_security_headers(app):
    @app.after_request
    def add_headers(resp):
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if app.config.get("COOKIE_SECURE"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        try:
            authed = current_user.is_authenticated
        except Exception:  # DB down: never let headers turn a response into a crash
            authed = False
        if authed:
            resp.headers["Cache-Control"] = "no-store"
        return resp
