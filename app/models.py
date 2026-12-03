from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy import UniqueConstraint
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager

ROLES = ("admin", "college_admin", "teacher", "student")


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class College(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending")  # pending|active|suspended|rejected
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    reg_no = db.Column(db.String(40))
    phone = db.Column(db.String(20))  # optional E.164 number for SMS notifications
    password_hash = db.Column(db.String(255))  # NULL until the roster entry is activated
    college_id = db.Column(db.Integer, db.ForeignKey("college.id", ondelete="CASCADE"), index=True)
    college = db.relationship("College")

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return bool(self.password_hash) and check_password_hash(self.password_hash, raw)


class ActivationOTP(db.Model):
    """Short-lived email/SMS verification code for roster account activation."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"),
                        nullable=False, unique=True, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)


class Subject(db.Model):
    __table_args__ = (UniqueConstraint("college_id", "code", name="uq_subject_code"),)
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey("college.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), index=True)
    name = db.Column(db.String(120), nullable=False)
    code = db.Column(db.String(30), nullable=False)
    teacher = db.relationship("User")


class Enrollment(db.Model):
    __table_args__ = (UniqueConstraint("subject_id", "student_id", name="uq_enrollment"),)
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = db.relationship("Subject")
    student = db.relationship("User")


class AttendanceSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="CASCADE"), nullable=False, index=True)
    token = db.Column(db.String(64), unique=True, nullable=False, index=True)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    closed = db.Column(db.Boolean, nullable=False, default=False)
    subject = db.relationship("Subject")
    records = db.relationship("AttendanceRecord", cascade="all, delete-orphan", backref="session")

    def is_open(self):
        return not self.closed and utcnow() < self.expires_at


class AttendanceRecord(db.Model):
    __table_args__ = (UniqueConstraint("session_id", "student_id", name="uq_attendance_once"),)
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("attendance_session.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    marked_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    student = db.relationship("User")


@login_manager.user_loader
def load_user(user_id):
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    user = db.session.get(User, uid)
    # A suspended or pending college loses access immediately, even mid-session.
    if user is None or (user.college is not None and user.college.status != "active"):
        return None
    return user


def seed_admin(email, password):
    if User.query.filter_by(email=email).first():
        return
    admin = User(email=email, name="Platform Admin", role="admin")
    admin.set_password(password)
    db.session.add(admin)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()  # another worker created it first
