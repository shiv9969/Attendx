"""Core workflow tests. Run: python -m pytest -q"""
from datetime import timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import AttendanceRecord, AttendanceSession, College, Enrollment, Subject, User, utcnow


@pytest.fixture
def app(tmp_path):
    application = create_app({"DATABASE_URL": f"sqlite:///{tmp_path / 'test.db'}",
                              "SECRET_KEY": "test-secret", "WTF_CSRF_ENABLED": False})
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def seed(app):
    with app.app_context():
        a = College(name="Alpha", code="ALPHA", status="active")
        b = College(name="Beta", code="BETA", status="active")
        db.session.add_all([a, b])
        db.session.flush()

        def make(email, role, college, reg):
            u = User(email=email, name=email.split("@")[0], role=role, college_id=college.id, reg_no=reg)
            u.set_password("password123")
            db.session.add(u)
            return u

        teacher = make("t@a.edu", "teacher", a, "T1")
        student = make("s@a.edu", "student", a, "S1")
        make("o@b.edu", "student", b, "S9")
        db.session.flush()
        subject = Subject(college_id=a.id, name="Math", code="MTH101", teacher_id=teacher.id)
        db.session.add(subject)
        db.session.flush()
        db.session.add(Enrollment(subject_id=subject.id, student_id=student.id))
        sess = AttendanceSession(subject_id=subject.id, token="tok-open", started_at=utcnow(),
                                 expires_at=utcnow() + timedelta(minutes=5))
        db.session.add(sess)
        db.session.commit()
        return {"subject": subject.id, "session": sess.id}


def login(client, email, password="password123"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def test_health(client):
    assert client.get("/health").status_code == 200


def test_seeded_admin_can_log_in(client):
    r = login(client, "admin@attendx.local", "ChangeMe123!")
    assert b"Platform overview" in r.data


def test_pending_college_cannot_log_in(app, client):
    with app.app_context():
        c = College(name="Gamma", code="GAM", status="pending")
        db.session.add(c)
        db.session.flush()
        u = User(email="p@g.edu", name="P", role="college_admin", college_id=c.id)
        u.set_password("password123")
        db.session.add(u)
        db.session.commit()
    assert b"This college is pending" in login(client, "p@g.edu").data


def test_duplicate_attendance_is_blocked(app, client):
    seed(app)
    login(client, "s@a.edu")
    first = client.post("/scan/tok-open", follow_redirects=True)
    second = client.post("/scan/tok-open", follow_redirects=True)
    assert b"Attendance recorded" in first.data
    assert b"already recorded" in second.data
    with app.app_context():
        assert AttendanceRecord.query.count() == 1


def test_expired_session_is_rejected(app, client):
    ids = seed(app)
    with app.app_context():
        s = db.session.get(AttendanceSession, ids["session"])
        s.expires_at = utcnow() - timedelta(seconds=1)
        db.session.commit()
    login(client, "s@a.edu")
    assert b"closed or expired" in client.post("/scan/tok-open", follow_redirects=True).data
    with app.app_context():
        assert AttendanceRecord.query.count() == 0


def test_other_college_student_is_rejected(app, client):
    seed(app)
    login(client, "o@b.edu")
    assert b"not part of this college" in client.post("/scan/tok-open", follow_redirects=True).data


def test_student_cannot_open_teacher_pages(app, client):
    ids = seed(app)
    login(client, "s@a.edu")
    assert client.get(f"/subjects/{ids['subject']}").status_code == 403


def test_teacher_can_export_csv(app, client):
    ids = seed(app)
    login(client, "t@a.edu")
    r = client.get(f"/subjects/{ids['subject']}/report.csv")
    assert r.status_code == 200 and b"reg_no,name" in r.data
