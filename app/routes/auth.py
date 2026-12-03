"""Login with throttling, college registration, roster activation and logout."""
import re
import secrets
from datetime import timedelta
import threading
import time
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import ActivationOTP, College, User, utcnow
from ..notifications import email_enabled, notify_user, send_email, send_sms, sms_enabled
from ..validation import get_code, get_email, get_password, get_reg, get_text

bp = Blueprint("auth", __name__)

# Per-process limiter. With several Gunicorn workers the effective limit multiplies by the worker count.
_attempts = {}
_attempts_lock = threading.Lock()
_MAX_TRACKED = 10000


def reset_rate_limits():
    with _attempts_lock:
        _attempts.clear()


def _limit_key(email):
    return f"{request.remote_addr}|{email}"


def _locked(key):
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    limit = current_app.config["LOGIN_MAX_ATTEMPTS"]
    now = time.monotonic()
    with _attempts_lock:
        recent = [t for t in _attempts.get(key, []) if now - t < window]
        if recent:
            _attempts[key] = recent
        else:
            _attempts.pop(key, None)
        return len(recent) >= limit


def _record_failure(key):
    with _attempts_lock:
        if len(_attempts) >= _MAX_TRACKED and key not in _attempts:
            _attempts.clear()  # bound memory; worst case a flood briefly resets counters
        _attempts.setdefault(key, []).append(time.monotonic())


def _clear_failures(key):
    with _attempts_lock:
        _attempts.pop(key, None)


def _safe_next(target):
    """Allow only same-host, in-app redirects (blocks open redirects)."""
    if not target:
        return None
    p = urlparse(target)
    if p.scheme and p.scheme not in ("http", "https"):
        return None
    if p.netloc and p.netloc != request.host:
        return None
    path = p.path or "/"
    if not path.startswith("/") or path.startswith("//"):
        return None
    return path + (f"?{p.query}" if p.query else "")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = get_email(request.form) or ""
        password = request.form.get("password", "")
        key = _limit_key(email)
        if _locked(key):
            minutes = current_app.config["LOGIN_WINDOW_SECONDS"] // 60
            flash(f"Too many failed attempts. Wait {minutes} minutes and try again.", "error")
        else:
            user = User.query.filter_by(email=email).first() if email else None
            if user is None or not user.check_password(password):
                _record_failure(key)
                flash("Invalid email or password.", "error")
            elif user.college is not None and user.college.status != "active":
                flash(f"This college is {user.college.status}. Contact the platform administrator.", "error")
            else:
                _clear_failures(key)
                session.permanent = True
                login_user(user)
                return redirect(_safe_next(request.args.get("next")) or url_for("main.dashboard"))
    return render_template("auth_form.html", title="Log in", button="Log in", fields=[
        ("email", "Email", "email"), ("password", "Password", "password")])


@bp.route("/register-college", methods=["GET", "POST"])
def register_college():
    if request.method == "POST":
        f = request.form
        name = get_text(f, "name", 150)
        code = get_code(f, "code", 20)
        admin_name = get_text(f, "admin_name", 120)
        email = get_email(f)
        password = get_password(f)
        if not all([name, code, admin_name, email, password]):
            flash("Check every field. Passwords need 8 to 128 characters. The college code can use A-Z, 0-9, - and _.", "error")
        elif College.query.filter_by(code=code).first() or User.query.filter_by(email=email).first():
            flash("That college code or email is already registered.", "error")
        else:
            try:
                college = College(name=name, code=code, status="pending")
                db.session.add(college)
                db.session.flush()
                admin = User(email=email, name=admin_name, role="college_admin", college_id=college.id)
                admin.set_password(password)
                db.session.add(admin)
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("That college code or email is already registered.", "error")
            else:
                send_email(email, "AttendX college registration received",
                           f"Hello {admin_name},\n\nYour college registration for {name} has been received. "
                           "A platform administrator will review it. You will be notified when its status changes.")
                flash("Request submitted. A platform administrator will review it.", "success")
                return redirect(url_for("auth.login"))
    return render_template("auth_form.html", title="Register your college", button="Submit request", fields=[
        ("name", "College name", "text"), ("code", "College code, e.g. MIT01", "text"),
        ("admin_name", "Your name", "text"), ("email", "Admin email", "email"),
        ("password", "Password (8+ characters)", "password")])


@bp.route("/activate", methods=["GET", "POST"])
def activate():
    """Verify roster details, then require a short-lived email/SMS code when configured."""
    if request.method == "POST":
        # Second step: validate the one-time code.
        otp_value = (request.form.get("otp") or "").strip()
        if otp_value:
            user_id = session.get("activation_user_id")
            user = db.session.get(User, user_id) if user_id else None
            challenge = ActivationOTP.query.filter_by(user_id=user_id).first() if user else None
            if not user or not challenge:
                session.pop("activation_user_id", None)
                flash("Start account activation again to request a new code.", "error")
            elif challenge.expires_at <= utcnow() or challenge.attempts >= 5:
                db.session.delete(challenge)
                db.session.commit()
                session.pop("activation_user_id", None)
                flash("The verification code expired. Start activation again.", "error")
            elif not check_password_hash(challenge.code_hash, otp_value):
                challenge.attempts += 1
                db.session.commit()
                flash("Incorrect verification code.", "error")
                return render_template("auth_form.html", title="Verify your account", button="Verify",
                                       fields=[("otp", "6-digit verification code", "text")])
            else:
                user.password_hash = challenge.password_hash
                db.session.delete(challenge)
                db.session.commit()
                session.pop("activation_user_id", None)
                notify_user(user, "AttendX account activated",
                            "Your AttendX account is now active. You can log in.")
                flash("Account activated. You can log in now.", "success")
                return redirect(url_for("auth.login"))
            return redirect(url_for("auth.activate"))

        # First step: match the college roster and validate the chosen password.
        f = request.form
        email = get_email(f)
        reg_no = get_reg(f)
        password = get_password(f)
        user = User.query.filter_by(email=email).first() if email else None
        if (user is None or not reg_no or user.password_hash or user.role not in ("teacher", "student")
                or user.college_id is None or (user.reg_no or "").lower() != reg_no.lower()):
            flash("These details do not match your college roster, or the account is already active.", "error")
        elif password is None:
            flash("Password must be 8 to 128 characters.", "error")
        elif email_enabled() or (sms_enabled() and user.phone):
            code = f"{secrets.randbelow(1_000_000):06d}"
            ActivationOTP.query.filter_by(user_id=user.id).delete()
            challenge = ActivationOTP(
                user_id=user.id,
                code_hash=generate_password_hash(code),
                password_hash=generate_password_hash(password),
                expires_at=utcnow() + timedelta(minutes=10),
                attempts=0,
            )
            db.session.add(challenge)
            db.session.commit()
            body = f"Your AttendX verification code is {code}. It expires in 10 minutes."
            delivered = send_email(user.email, "Your AttendX verification code", body) if email_enabled() else False
            if sms_enabled() and user.phone:
                delivered = send_sms(user.phone, body) or delivered
            if delivered:
                session["activation_user_id"] = user.id
                flash("A verification code has been sent. It is valid for 10 minutes.", "success")
                return render_template("auth_form.html", title="Verify your account", button="Verify",
                                       fields=[("otp", "6-digit verification code", "text")])
            db.session.delete(challenge)
            db.session.commit()
            flash("We could not deliver the verification code. Check the email/SMS settings and try again.", "error")
        else:
            # Keep local development usable before a messaging provider is configured.
            user.set_password(password)
            db.session.commit()
            flash("Account activated. Configure SMTP or Twilio to require OTP verification.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth_form.html", title="Activate your account", button="Continue", fields=[
        ("email", "Email on roster", "email"), ("reg_no", "Registration or staff number", "text"),
        ("password", "Choose a password (8+ characters)", "password")])


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = get_email(request.form) or ""
        user = User.query.filter_by(email=email).first() if email else None
        # Always show the same response so account existence is not disclosed.
        if user and user.password_hash:
            serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
            token = serializer.dumps({"email": user.email, "password_hash": user.password_hash},
                                     salt="attendx-password-reset")
            link = url_for("auth.reset_password", token=token, _external=True)
            send_email(user.email, "Reset your AttendX password",
                       f"Use this one-time link within 1 hour to reset your password:\n\n{link}\n\n"
                       "If you did not request this, ignore this email.")
        flash("If an active account exists for that email, a password-reset link has been sent.", "success")
    return render_template("auth_form.html", title="Forgot password", button="Send reset link",
                           fields=[("email", "Account email", "email")])


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
    try:
        payload = serializer.loads(token, salt="attendx-password-reset", max_age=3600)
    except (BadSignature, SignatureExpired):
        flash("This password-reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot_password"))
    user = User.query.filter_by(email=payload.get("email")).first() if isinstance(payload, dict) else None
    if user is None or not user.password_hash or user.password_hash != payload.get("password_hash"):
        flash("This password-reset link is no longer valid or has already been used.", "error")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        password = get_password(request.form)
        if password is None:
            flash("Password must be 8 to 128 characters.", "error")
        else:
            user.set_password(password)
            db.session.commit()
            flash("Your password has been reset. You can log in now.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth_form.html", title="Choose a new password", button="Update password",
                           fields=[("password", "New password (8+ characters)", "password")])


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
