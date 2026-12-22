"""Shared test setup: every test gets its own empty shop in a temporary folder."""

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db, init_db
from app.seed import seed

CSRF = "test-token"


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "DATABASE": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "PAYMENT_PROVIDER": "test",
    })
    (tmp_path / "uploads").mkdir(exist_ok=True)
    app.instance_path = str(tmp_path / "instance")   # test e-mails never touch your real folder
    with app.app_context():
        init_db()
        seed(get_db())
        get_db().execute("INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                         ("admin", generate_password_hash("korrekt-losen")))
        get_db().commit()
    return app


@pytest.fixture
def client(app):
    client = app.test_client()
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF          # so our test forms pass the CSRF check
    return client


@pytest.fixture
def post(client):
    """POST a form with the CSRF token already filled in."""
    def _post(url, data=None, **kwargs):
        return client.post(url, data={"csrf_token": CSRF, **(data or {})}, **kwargs)
    return _post


@pytest.fixture
def admin(client, post):
    """A client that is logged in as admin."""
    post("/admin/login", {"username": "admin", "password": "korrekt-losen"})
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF          # login starts a new session
    return client


def query(app, sql, params=()):
    with app.app_context():
        return get_db().execute(sql, params).fetchall()


def execute(app, sql, params=()):
    with app.app_context():
        get_db().execute(sql, params)
        get_db().commit()


GOOD_CHECKOUT = {
    "customer_name": "Test Testsson",
    "email": "test@example.com",
    "phone": "",
    "address": "Testvägen 1",
    "postal_code": "123 45",
    "city": "Stockholm",
    "accept_terms": "yes",
}
