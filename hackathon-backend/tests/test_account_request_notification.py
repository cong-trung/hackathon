"""An account request must email every active admin."""

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


ADMIN_EMAIL = "admin.one@example.com"
OUTSIDE_EMAIL = "outside.admin@outside.test"
REQUESTER_EMAIL = "new.user@example.com"
PASSWORD = "request-pass-1"


def _write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _user(username, *, role="admin", status="active", email=""):
    return {
        "username": username,
        "display_name": username.title(),
        "email": email,
        "password_hash": "",
        "role": role,
        "status": status,
        "created_at": "2026-01-01T00:00:00Z",
        "decided_by": "",
        "decided_at": "",
    }


class FakeSMTP:
    """Stands in for smtplib.SMTP; records every message it is asked to send."""

    created = []
    sent = []
    recipients = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        FakeSMTP.created.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def starttls(self, context=None):
        return None

    def login(self, username, password):
        return None

    def send_message(self, message, to_addrs=None):
        FakeSMTP.sent.append(message)
        FakeSMTP.recipients.append(to_addrs)


@pytest.fixture
def mail(monkeypatch):
    import app.services.notification_service as notification_service

    FakeSMTP.created, FakeSMTP.sent, FakeSMTP.recipients = [], [], []
    monkeypatch.setattr(notification_service.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_TRANSPORT", "smtp")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_HOST", "smtp.test")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_PORT", 2525)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_STARTTLS", False)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_USERNAME", "")
    return FakeSMTP


def _build(tmp_path, monkeypatch, users):
    data_dir = tmp_path / "data"

    import app.auth as auth
    import app.config as config
    import app.io.concurrency as concurrency
    import app.io.generic_csv as generic_csv
    import app.routers.auth as auth_router
    from app.main import app

    user_file = data_dir / "Auth" / "Users.csv"
    _write_csv(user_file, users, auth.USER_HEADERS)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(auth, "USER_FILE", user_file)
    monkeypatch.setattr(auth, "AUDIT_FILE", data_dir / "Auth" / "AuditLog.csv")
    monkeypatch.setattr(auth_router, "USER_FILE", user_file, raising=False)

    return SimpleNamespace(client=TestClient(app), data_dir=data_dir, users_file=user_file)


@pytest.fixture
def env(tmp_path, monkeypatch, mail):
    build = _build(
        tmp_path,
        monkeypatch,
        [
            _user("admin1", email=ADMIN_EMAIL),
            _user("admin2"),
            _user("admin3", email=OUTSIDE_EMAIL),
            _user("admin4", status="pending", email="pending.admin@example.com"),
            _user("viewer1", role="viewer", email="viewer@example.com"),
        ],
    )
    yield build
    build.client.close()


def _request(client, username="newuser", email=REQUESTER_EMAIL):
    return client.post(
        "/auth/request-account",
        json={
            "username": username,
            "display_name": "New User",
            "email": email,
            "password": PASSWORD,
        },
    )


def _plain(message):
    return message.get_body(preferencelist=("plain",)).get_content()


def test_request_account_emails_every_active_admin(env, mail):
    response = _request(env.client)
    assert response.status_code == 201, response.text

    from app.services.notification_service import (
        QUALITY_MATRIX_MAIL_FROM,
        QUALITY_MATRIX_PUBLIC_URL,
    )

    assert len(mail.sent) == 1
    message = mail.sent[0]
    assert message["To"] == ADMIN_EMAIL
    assert message["From"] == QUALITY_MATRIX_MAIL_FROM
    assert message["Reply-To"] == REQUESTER_EMAIL
    # The fixed admin Bcc list rides every mail, including account requests.
    assert message["Bcc"] == "cong.trung.nguyen@intel.com, hoang.viet.dang@intel.com"
    assert "cong.trung.nguyen@intel.com" in mail.recipients[0]
    assert "hoang.viet.dang@intel.com" in mail.recipients[0]
    assert message["Subject"].startswith("Quality Matrix account request")
    assert "New User (newuser)" in message["Subject"]

    body = _plain(message)
    assert "New User (newuser) has requested a Quality Matrix account." in body
    assert f"Email: {REQUESTER_EMAIL}" in body
    assert f"Review pending accounts at: {QUALITY_MATRIX_PUBLIC_URL}/admin/users" in body

    with env.users_file.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert rows[-1]["username"] == "newuser"
    assert rows[-1]["status"] == "pending"
    assert rows[-1]["role"] == "viewer"


def test_request_without_email_is_rejected_and_sends_no_mail(env, mail):
    response = _request(env.client, username="noemail", email="")
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "email_required"
    assert mail.sent == []


def test_duplicate_request_is_rejected_and_sends_no_second_email(env, mail):
    assert _request(env.client).status_code == 201
    duplicate = _request(env.client)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "username_taken"
    assert len(mail.sent) == 1


def test_no_mail_when_no_active_admin_has_an_email(tmp_path, monkeypatch, mail):
    build = _build(
        tmp_path,
        monkeypatch,
        [_user("admin1"), _user("admin2", status="pending", email=ADMIN_EMAIL)],
    )
    try:
        response = _request(build.client)
        assert response.status_code == 201, response.text
        assert mail.sent == []
        assert mail.created == []
    finally:
        build.client.close()
