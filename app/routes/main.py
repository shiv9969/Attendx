"""Dashboards, people and subject management, QR attendance sessions and reports."""
import csv
import io
import re

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import AttendanceSession, College, Enrollment, Subject, User
from ..notifications import notify_user
from ..services import (attendance_counts, can_manage, find_session_by_token, mark_attendance,
                        qr_svg, scan_url, start_session, subject_report)
from ..validation import get_choice, get_code, get_email, get_id, get_reg, get_text

bp = Blueprint("main", __name__)
MAX_ID = "<int(max=2147483647):{}>"  # oversized ids become 404 instead of a DB overflow


def _subject_or_403(sid):
    subject = db.get_or_404(Subject, sid)
    if not can_manage(subject, current_user):
        abort(403)
    return subject


def _session_or_403(sid):
    session = db.get_or_404(AttendanceSession, sid)
    if not can_manage(session.subject, current_user):
        abort(403)
    return session


def _require(*roles):
    if current_user.role not in roles:
        abort(403)


def _csv_safe(value):
    """Neutralise spreadsheet formula injection in exported cells."""
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


@bp.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="ok"), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Health check failed")
        return jsonify(status="error", database="unavailable"), 503


@bp.get("/")
def index():
    return redirect(url_for("main.dashboard" if current_user.is_authenticated else "auth.login"))


@bp.get("/dashboard")
@login_required
def dashboard():
    role, ctx = current_user.role, {}
    if role == "admin":
        ctx["colleges"] = College.query.order_by(College.created_at.desc()).all()
    elif role == "college_admin":
        cid = current_user.college_id
        ctx["subjects"] = Subject.query.filter_by(college_id=cid).order_by(Subject.name).all()
        ctx["people"] = (User.query.filter(User.college_id == cid, User.role.in_(("teacher", "student")))
                         .order_by(User.role, User.name).all())
    elif role == "teacher":
        ctx["subjects"] = Subject.query.filter_by(teacher_id=current_user.id).order_by(Subject.name).all()
    else:
        ctx["rows"] = []
        for e in Enrollment.query.filter_by(student_id=current_user.id).all():
            present, total, pct = attendance_counts(e.subject_id, current_user.id)
            ctx["rows"].append({"subject": e.subject, "present": present, "total": total, "percent": pct})
    return render_template("dashboard.html", **ctx)


@bp.post("/admin/colleges/<int(max=2147483647):cid>")
@login_required
def college_status(cid):
    _require("admin")
    college = db.get_or_404(College, cid)
    action = get_choice(request.form, "action", ("approve", "reject", "suspend"))
    if action is None:
        abort(400)
    college.status = {"approve": "active", "reject": "rejected", "suspend": "suspended"}[action]
    db.session.commit()
    college_admin = User.query.filter_by(college_id=college.id, role="college_admin").first()
    if college_admin:
        notify_user(college_admin, "AttendX college status update",
                    f"Your college {college.name} has been {college.status}.")
    flash(f"{college.name} is now {college.status}.", "success")
    return redirect(url_for("main.dashboard"))


@bp.post("/people")
@login_required
def add_person():
    _require("college_admin")
    f = request.form
    role = get_choice(f, "role", ("teacher", "student"))
    name = get_text(f, "name", 120)
    email = get_email(f)
    reg_no = get_reg(f)
    phone = (f.get("phone") or "").strip() or None
    if phone and not re.fullmatch(r"\+[1-9]\d{7,14}", phone):
        phone = "__invalid__"
    if not (role and name and email and reg_no) or phone == "__invalid__":
        flash("Check the role, name, email and registration number. Use letters, numbers, / _ or - in the number.", "error")
    elif User.query.filter_by(email=email).first():
        flash("That email is already registered.", "error")
    elif User.query.filter(User.college_id == current_user.college_id, User.role == role,
                           func.lower(User.reg_no) == reg_no.lower()).first():
        flash("That registration number is already on the roster.", "error")
    else:
        try:
            person = User(email=email, name=name, reg_no=reg_no, role=role,
                          phone=phone, college_id=current_user.college_id)
            db.session.add(person)
            db.session.commit()
            notify_user(person, "AttendX account created",
                        f"Hello {name}, your {role} account has been added to the college roster. "
                        "Activate it at the AttendX /activate page using your email and registration number.")
            flash(f"{name} added. They can activate their account now.", "success")
        except IntegrityError:
            db.session.rollback()
            flash("That email is already registered.", "error")
    return redirect(url_for("main.dashboard"))


@bp.post("/subjects")
@login_required
def create_subject():
    _require("college_admin")
    f = request.form
    name = get_text(f, "name", 120)
    code = get_code(f, "code", 30)
    if not name or not code:
        flash("Enter a subject name and a valid code (A-Z, 0-9, - or _).", "error")
        return redirect(url_for("main.dashboard"))
    teacher_id = None
    raw = (f.get("teacher_id") or "").strip()
    if raw:
        tid = get_id(raw)
        teacher = (User.query.filter_by(id=tid, role="teacher", college_id=current_user.college_id).first()
                   if tid else None)
        if teacher is None:
            flash("Choose a teacher from your college.", "error")
            return redirect(url_for("main.dashboard"))
        teacher_id = teacher.id
    try:
        db.session.add(Subject(college_id=current_user.college_id, name=name, code=code, teacher_id=teacher_id))
        db.session.commit()
        flash(f"Subject {code} created.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("A subject with that code already exists.", "error")
    return redirect(url_for("main.dashboard"))


@bp.get("/subjects/<int(max=2147483647):sid>")
@login_required
def subject_view(sid):
    subject = _subject_or_403(sid)
    sessions = (AttendanceSession.query.filter_by(subject_id=sid)
                .order_by(AttendanceSession.started_at.desc()).limit(20).all())
    return render_template("subject.html", subject=subject, sessions=sessions, rows=subject_report(subject))


@bp.post("/subjects/<int(max=2147483647):sid>/enroll")
@login_required
def enroll(sid):
    subject = _subject_or_403(sid)
    email = get_email(request.form)
    student = (User.query.filter_by(email=email, role="student", college_id=subject.college_id).first()
               if email else None)
    if student is None:
        flash("No student with that email is on this college's roster.", "error")
    else:
        try:
            db.session.add(Enrollment(subject_id=sid, student_id=student.id))
            db.session.commit()
            flash(f"{student.name} enrolled.", "success")
        except IntegrityError:
            db.session.rollback()
            flash(f"{student.name} is already enrolled.", "error")
    return redirect(url_for("main.subject_view", sid=sid))


@bp.post("/subjects/<int(max=2147483647):sid>/sessions")
@login_required
def begin_session(sid):
    subject = _subject_or_403(sid)
    session = start_session(subject)
    flash("Session started. Students can scan the code now.", "success")
    return redirect(url_for("main.session_view", sid=session.id))


@bp.get("/sessions/<int(max=2147483647):sid>")
@login_required
def session_view(sid):
    session = _session_or_403(sid)
    url = scan_url(session.token)
    return render_template("session.html", s=session, svg=qr_svg(url), url=url)


@bp.get("/sessions/<int(max=2147483647):sid>/status")
@login_required
def session_status(sid):
    session = _session_or_403(sid)
    return jsonify(open=session.is_open(), students=[
        {"name": r.student.name, "reg_no": r.student.reg_no or "", "time": r.marked_at.strftime("%H:%M:%S")}
        for r in session.records])


@bp.post("/sessions/<int(max=2147483647):sid>/stop")
@login_required
def stop_session(sid):
    session = _session_or_403(sid)
    session.closed = True
    db.session.commit()
    flash("Session stopped. No more attendance can be recorded.", "success")
    return redirect(url_for("main.session_view", sid=sid))


@bp.route("/scan/<token>", methods=["GET", "POST"])
@login_required
def scan(token):
    """GET shows a confirm screen. POST records attendance, so state never changes on GET."""
    session = find_session_by_token(token)
    subject = session.subject if session else None
    if request.method == "POST":
        ok, msg = mark_attendance(token, current_user)
        return render_template("scan.html", subject=subject, done=True, ok=ok, msg=msg)
    if session is None or not session.is_open():
        return render_template("scan.html", subject=None, done=True, ok=False,
                               msg="This QR code is invalid or has expired.")
    return render_template("scan.html", subject=subject, done=False, ok=False, msg="")


@bp.get("/subjects/<int(max=2147483647):sid>/report.csv")
@login_required
def report_csv(sid):
    subject = _subject_or_403(sid)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["reg_no", "name", "email", "present", "total", "percent"])
    for r in subject_report(subject):
        s = r["student"]
        writer.writerow([_csv_safe(v) for v in (s.reg_no, s.name, s.email, r["present"], r["total"], r["percent"])])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{subject.code}-attendance.csv"'})
