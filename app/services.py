"""Shared business logic: permissions, QR sessions, attendance validation and reports."""
import io
import secrets
from datetime import timedelta

import qrcode
import qrcode.image.svg
from flask import current_app, url_for
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import AttendanceRecord, AttendanceSession, Enrollment, utcnow
from .notifications import notify_user

TOKEN_LEN = 64


def can_manage(subject, user):
    """Admins: everything. College admins: their college. Teachers: only their assigned subjects."""
    if user.role == "admin":
        return True
    if user.role == "college_admin":
        return subject.college_id == user.college_id
    if user.role == "teacher":
        return subject.teacher_id == user.id and subject.college_id == user.college_id
    return False


def start_session(subject):
    now = utcnow()
    ttl = current_app.config["QR_SESSION_EXPIRY_SECONDS"]
    session = AttendanceSession(subject_id=subject.id, token=secrets.token_urlsafe(32),
                                started_at=now, expires_at=now + timedelta(seconds=ttl))
    db.session.add(session)
    db.session.commit()
    return session


def find_session_by_token(token):
    if not token or len(token) > TOKEN_LEN:
        return None
    return AttendanceSession.query.filter_by(token=token).first()


def mark_attendance(token, student):
    """Server-side validation of a scanned token. Returns (ok, message). Never trusts the client."""
    session = find_session_by_token(token)
    if session is None:
        return False, "This QR code is invalid or has expired."
    if student.role != "student":
        return False, "Only students can mark attendance."
    if not session.is_open():
        return False, "This attendance session has closed or expired."
    subject = session.subject
    if student.college_id != subject.college_id:
        return False, "You are not part of this college."
    if Enrollment.query.filter_by(subject_id=subject.id, student_id=student.id).first() is None:
        return False, "You are not enrolled in this subject."
    try:
        db.session.add(AttendanceRecord(session_id=session.id, student_id=student.id, marked_at=utcnow()))
        db.session.commit()
    except IntegrityError:  # the unique constraint is the final guard against double marking
        db.session.rollback()
        return False, "Attendance already recorded for this session."
    notify_user(student, "AttendX attendance recorded",
                f"Your attendance for {subject.name} has been recorded successfully.")
    return True, f"Attendance recorded for {subject.name}."


def _pct(present, total):
    return round(100.0 * present / total, 1) if total else 0.0


def attendance_counts(subject_id, student_id):
    total = AttendanceSession.query.filter_by(subject_id=subject_id).count()
    present = (AttendanceRecord.query.join(AttendanceSession)
               .filter(AttendanceSession.subject_id == subject_id,
                       AttendanceRecord.student_id == student_id).count())
    return present, total, _pct(present, total)


def subject_report(subject):
    enrollments = Enrollment.query.filter_by(subject_id=subject.id).all()
    rows = []
    for e in sorted(enrollments, key=lambda e: e.student.name.lower()):
        present, total, pct = attendance_counts(subject.id, e.student_id)
        rows.append({"student": e.student, "present": present, "total": total, "percent": pct})
    return rows


def scan_url(token):
    """Absolute URL encoded in the QR. PUBLIC_BASE_URL lets phones reach it."""
    base = (current_app.config.get("PUBLIC_BASE_URL") or "").rstrip("/")
    if base:
        return base + url_for("main.scan", token=token)
    return url_for("main.scan", token=token, _external=True)


def qr_svg(url):
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")
