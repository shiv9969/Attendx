"""Hardening tests: bad input, throttling, access revocation and error pages."""
import pytest

from app import create_app
from app.extensions import db
from app.models import College, User
from app.routes.auth import reset_rate_limits

PW = "password123"


def _config(tmp_path, **extra):
    cfg = {"DATABASE_URL": f"sqlite:///{tmp_path / 'h.db'}", "SECRET_KEY": "test-secret",
           "WTF_CSRF_ENABLED": False}
    cfg.update(extra)
    return cfg


@pytest.fixture
def app(tmp_path):
    reset_rate_limits()
    application = create_app(_config(tmp_path))
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def make_world(app):
    """College admin (ca@a.edu) and a rostered student (s@a.edu). Returns the college id."""
    with app.app_context():
        c = College(name="Alpha", code="ALPHA", status="active")
        db.session.add(c)
        db.session.flush()
        ca = User(email="ca@a.edu", name="CA", role="college_admin", college_id=c.id)
        st = User(email="s@a.edu", name="Stu", role="student", college_id=c.id, reg_no="S1")
        ca.set_password(PW)
        st.set_password(PW)
        db.session.add_all([ca, st])
        db.session.commit()
        return c.id


def login(client, email, pw=PW):
    return client.post("/login", data={"email": email, "password": pw}, follow_redirects=True)


def test_health_ok(client):
    assert client.get("/health").status_code == 200


def test_unknown_page_gets_friendly_404(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404
    assert b"Not Found" in r.data


def test_malformed_login_does_not_crash(client):
    r = client.post("/login", data={"email": "x" * 5000, "password": ""})
    assert r.status_code == 200 and b"Invalid email or password" in r.data


def test_oversized_body_is_rejected_cleanly(client):
    r = client.post("/login", data={"email": "a" * 2_000_000})
    assert r.status_code == 413


def test_repeated_failures_are_throttled(client):
    for _ in range(5):
        client.post("/login", data={"email": "s@a.edu", "password": "wrong-pass"})
    r = client.post("/login", data={"email": "s@a.edu", "password": PW})
    assert b"Too many failed attempts" in r.data


def test_suspended_college_loses_access_immediately(app, client):
    college_id = make_world(app)
    login(client, "ca@a.edu")
    assert client.get("/dashboard").status_code == 200
    with app.app_context():
        db.session.get(College, college_id).status = "suspended"
        db.session.commit()
    assert client.get("/dashboard").status_code == 302


def test_invalid_roster_entry_is_rejected(app, client):
    make_world(app)
    login(client, "ca@a.edu")
    r = client.post("/people", data={"role": "principal", "name": "X", "email": "not-an-email",
                                     "reg_no": "R1"}, follow_redirects=True)
    assert b"Check the role" in r.data
    with app.app_context():
        assert User.query.filter_by(email="not-an-email").first() is None


def test_oversized_name_is_rejected(app, client):
    make_world(app)
    login(client, "ca@a.edu")
    r = client.post("/people", data={"role": "student", "name": "a" * 500, "email": "big@a.edu",
                                     "reg_no": "R2"}, follow_redirects=True)
    assert b"Check the role" in r.data


def test_bad_subject_code_and_teacher_id_are_handled(app, client):
    make_world(app)
    login(client, "ca@a.edu")
    r = client.post("/subjects", data={"name": "Maths", "code": "bad code!"}, follow_redirects=True)
    assert b"valid code" in r.data
    r = client.post("/subjects", data={"name": "Maths", "code": "MTH1",
                                       "teacher_id": "99999999999999999999"}, follow_redirects=True)
    assert b"Choose a teacher" in r.data


def test_huge_id_in_url_is_404_not_500(app, client):
    make_world(app)
    login(client, "ca@a.edu")
    assert client.get("/sessions/99999999999999999999").status_code == 404


def test_garbage_scan_token_is_safe(app, client):
    make_world(app)
    login(client, "s@a.edu")
    r = client.get("/scan/" + "x" * 500, follow_redirects=True)
    assert r.status_code == 200 and b"invalid or has expired" in r.data


def test_csrf_failure_is_handled_gracefully(tmp_path):
    reset_rate_limits()
    application = create_app(_config(tmp_path, WTF_CSRF_ENABLED=True))
    r = application.test_client().post("/logout")
    assert r.status_code == 302
    assert "/" in r.headers["Location"]


def test_security_headers_present(client):
    r = client.get("/login")
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "default-src 'self'" in r.headers.get("Content-Security-Policy", "")
