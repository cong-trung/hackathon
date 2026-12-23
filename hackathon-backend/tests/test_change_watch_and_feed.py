import csv
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


os.environ.setdefault(
    "QUALITY_MATRIX_AUTH_SECRET", "test-auth-secret-at-least-thirty-two-characters"
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _user(username, display, email, role, status="active"):
    return {
        "username": username,
        "display_name": display,
        "email": email,
        "password_hash": "",
        "role": role,
        "status": status,
        "created_at": "2026-12-01T00:00:00Z",
        "decided_by": "",
        "decided_at": "",
    }


USERS = [
    _user("admin1", "Admin One", "admin@example.com", "admin"),
    _user("ti1", "TI One", "ti@example.com", "ti"),
    _user("viewer1", "Viewer One", "viewer@example.com", "viewer"),
    _user("noemail", "No Email", "", "admin"),
]


class FakeSMTP:
    """Stands in for smtplib.SMTP so no real mail is sent."""

    sent = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port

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


@pytest.fixture
def env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    auth_dir = data_dir / "Auth"
    auth_dir.mkdir(parents=True)
    user_file = auth_dir / "Users.csv"

    import app.auth as auth
    import app.config as config
    import app.io.concurrency as concurrency
    import app.io.generic_csv as generic_csv
    import app.routers.auth as auth_router
    import app.services.notification_service as notification_service
    from app.main import app

    app.dependency_overrides.clear()
    _write_csv(user_file, [dict(row) for row in USERS], auth.USER_HEADERS)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(auth, "USER_FILE", user_file)
    monkeypatch.setattr(auth, "AUDIT_FILE", auth_dir / "AuditLog.csv")
    monkeypatch.setattr(auth_router, "USER_FILE", user_file, raising=False)

    FakeSMTP.sent = []
    monkeypatch.setattr(notification_service.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_TRANSPORT", "smtp")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_HOST", "smtp.test")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_PORT", 2525)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_STARTTLS", False)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_USERNAME", "")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_BCC", ())
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", ())
    monkeypatch.setattr(notification_service, "ALWAYS_ADMIN_BCC", ())

    client = TestClient(app)
    yield SimpleNamespace(client=client, data_dir=data_dir, auth=auth, smtp=FakeSMTP)
    client.close()


def _headers(env, username):
    token, _expires_at = env.auth.issue_token(username)
    return {"Authorization": f"Bearer {token}"}


def _record(env, *, username, entity_type, entity_id, changes, ticket_label="", action="update", request_id=None):
    from app.services.change_log import FieldChange, new_request_id, record_changes

    record_changes(
        username=username,
        role="ti",
        entity_type=entity_type,
        entity_id=entity_id,
        ticket_label=ticket_label or entity_id,
        action=action,
        request_id=request_id or new_request_id(),
        changes=[FieldChange(field, old, new, module_key=module) for field, old, new, module in changes],
    )


def _create_watch(env, **body):
    response = env.client.post("/admin/watches", json=body, headers=_headers(env, "admin1"))
    assert response.status_code == 201, response.text
    return response.json()["watch"]


def test_watch_endpoints_are_admin_only_and_validate(env):
    assert env.client.get("/admin/watches", headers=_headers(env, "ti1")).status_code == 403
    assert env.client.post(
        "/admin/watches", json={"entity_id": "x"}, headers=_headers(env, "ti1")
    ).status_code == 403

    empty = env.client.post("/admin/watches", json={}, headers=_headers(env, "admin1"))
    assert empty.status_code == 422
    assert empty.json()["detail"]["code"] == "empty_scope"

    bad_type = env.client.post(
        "/admin/watches",
        json={"entity_type": "unknown", "entity_id": "x"},
        headers=_headers(env, "admin1"),
    )
    assert bad_type.status_code == 422
    assert bad_type.json()["detail"]["code"] == "invalid_entity_type"

    bad_email = env.client.post(
        "/admin/watches",
        json={"entity_id": "x", "notify_email": "someone@other.org"},
        headers=_headers(env, "admin1"),
    )
    assert bad_email.status_code == 422
    assert bad_email.json()["detail"]["code"] == "invalid_email"

    no_email = env.client.post(
        "/admin/watches", json={"entity_id": "x"}, headers={"Authorization": f"Bearer {env.auth.issue_token('noemail')[0]}"}
    )
    assert no_email.status_code == 422
    assert no_email.json()["detail"]["code"] == "email_required"

    watch = _create_watch(env, entity_type="product_info", entity_id="S-1")
    assert watch["notify_email"] == "admin@example.com"
    assert watch["active"] == "true"
    assert watch["created_by"] == "admin1"

    listed = env.client.get("/admin/watches", headers=_headers(env, "admin1")).json()
    assert listed["total"] == 1
    assert listed["items"][0]["watch_id"] == watch["watch_id"]

    paused = env.client.patch(
        f"/admin/watches/{watch['watch_id']}",
        json={"active": False},
        headers=_headers(env, "admin1"),
    )
    assert paused.status_code == 200
    assert paused.json()["watch"]["active"] == "false"

    missing = env.client.patch(
        "/admin/watches/does-not-exist",
        json={"active": True},
        headers=_headers(env, "admin1"),
    )
    assert missing.status_code == 404

    deleted = env.client.delete(
        f"/admin/watches/{watch['watch_id']}", headers=_headers(env, "admin1")
    )
    assert deleted.status_code == 204
    assert env.client.get("/admin/watches", headers=_headers(env, "admin1")).json()["total"] == 0
    assert env.client.delete(
        f"/admin/watches/{watch['watch_id']}", headers=_headers(env, "admin1")
    ).status_code == 404


def test_watch_mail_bccs_the_fixed_admin_addresses(env, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(
        notification_service,
        "ALWAYS_ADMIN_BCC",
        ("cong.trung.nguyen@intel.com", "hoang.viet.dang@intel.com"),
    )
    _create_watch(
        env, entity_type="product_info", entity_id="S-BCC", notify_email="watcher@example.com"
    )
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-BCC",
        changes=[("status", "draft", "waiting_me", "")],
    )
    assert len(env.smtp.sent) == 1
    message = env.smtp.sent[0]
    assert "cong.trung.nguyen@intel.com" in message["Bcc"]
    assert "hoang.viet.dang@intel.com" in message["Bcc"]


def test_watch_emails_once_per_event_and_updates_last_notified(env):
    watch = _create_watch(
        env, entity_type="product_info", entity_id="S-1", notify_email="watcher@example.com"
    )
    assert env.smtp.sent == []

    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-1",
        ticket_label="Product (S-1)",
        changes=[("status", "draft", "waiting_me", ""), ("product_name", "Old", "New", "")],
    )
    assert len(env.smtp.sent) == 1
    message = env.smtp.sent[0]
    assert message["To"] == "watcher@example.com"
    assert "Product (S-1)" in message["Subject"]
    assert "ti1" in message["Subject"]
    body = message.get_body(preferencelist=("plain",)).get_content()
    assert "status: draft -> waiting_me" in body
    assert "product_name: Old -> New" in body

    watches = env.client.get("/admin/watches", headers=_headers(env, "admin1")).json()["items"]
    assert watches[0]["last_notified_at"]

    mail_log = _read_csv(env.data_dir / "Auth" / "MailLog.csv")
    assert any(row["event"] == "change_watch" and row["status"] == "sent" for row in mail_log)

    # A different entity does not match the rule.
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="OTHER",
        changes=[("status", "draft", "waiting_me", "")],
    )
    assert len(env.smtp.sent) == 1

    # The same entity matches again.
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-1",
        changes=[("status", "waiting_me", "final", "")],
    )
    assert len(env.smtp.sent) == 2

    # Paused rules stay silent.
    env.client.patch(
        f"/admin/watches/{watch['watch_id']}",
        json={"active": False},
        headers=_headers(env, "admin1"),
    )
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-1",
        changes=[("status", "final", "draft", "")],
    )
    assert len(env.smtp.sent) == 2


def test_watch_matches_actor_and_combined_criteria(env):
    _create_watch(env, username="ti1", notify_email="actor-watch@example.com")
    _create_watch(
        env,
        entity_type="action_item",
        entity_id="7",
        username="admin1",
        notify_email="combined@example.com",
    )

    _record(
        env,
        username="admin1",
        entity_type="product_info",
        entity_id="X",
        changes=[("status", "draft", "waiting_me", "")],
    )
    assert env.smtp.sent == []

    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="X",
        changes=[("status", "draft", "waiting_me", "")],
    )
    assert [message["To"] for message in env.smtp.sent] == ["actor-watch@example.com"]

    # Combined rule needs all three criteria to match.
    _record(
        env,
        username="admin1",
        entity_type="action_item",
        entity_id="8",
        changes=[("status", "", "Open", "")],
    )
    assert len(env.smtp.sent) == 1
    _record(
        env,
        username="admin1",
        entity_type="action_item",
        entity_id="7",
        changes=[("status", "", "Open", "")],
    )
    assert [message["To"] for message in env.smtp.sent][-1] == "combined@example.com"
    assert len(env.smtp.sent) == 2


def test_no_watch_rule_means_no_mail(env):
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-9",
        changes=[("status", "draft", "waiting_me", "")],
    )
    assert env.smtp.sent == []
    assert not (env.data_dir / "Auth" / "ChangeWatches.csv").exists()


def test_entity_history_versions_snapshots_and_compare(env):
    from app.services.change_log import new_request_id

    first = new_request_id()
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-2",
        ticket_label="Product Two (S-2)",
        action="create",
        request_id=first,
        changes=[("status", "", "draft", ""), ("product_name", "", "A", "STHI")],
    )
    _record(
        env,
        username="admin1",
        entity_type="product_info",
        entity_id="S-2",
        ticket_label="Product Two (S-2)",
        action="update",
        changes=[("product_name", "A", "B", "STHI"), ("status", "draft", "waiting_me", "")],
    )
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-3",
        changes=[("status", "", "draft", "")],
    )

    assert env.client.get(
        "/admin/changes/entity",
        params={"entity_type": "product_info", "entity_id": "S-2"},
        headers=_headers(env, "ti1"),
    ).status_code == 403

    response = env.client.get(
        "/admin/changes/entity",
        params={"entity_type": "product_info", "entity_id": "S-2"},
        headers=_headers(env, "admin1"),
    )
    assert response.status_code == 200, response.text
    history = response.json()
    assert history["total_changes"] == 4
    assert history["ticket_label"] == "Product Two (S-2)"
    assert [version["version"] for version in history["versions"]] == [1, 2]
    assert history["versions"][0]["request_id"] == first
    snapshot_one = {item["key"]: item["value"] for item in history["versions"][0]["snapshot"]}
    snapshot_two = {item["key"]: item["value"] for item in history["versions"][1]["snapshot"]}
    assert snapshot_one["status"] == "draft"
    assert snapshot_one["STHI::product_name"] == "A"
    assert snapshot_two["status"] == "waiting_me"
    assert snapshot_two["STHI::product_name"] == "B"
    assert {item["key"] for item in history["fields"]} == {"status", "STHI::product_name"}

    compared = env.client.get(
        "/admin/changes/entity",
        params={
            "entity_type": "product_info",
            "entity_id": "S-2",
            "compare_from": 1,
            "compare_to": 2,
        },
        headers=_headers(env, "admin1"),
    ).json()["comparison"]
    changed = {item["key"]: item for item in compared["changes"]}
    assert set(changed) == {"status", "STHI::product_name"}
    assert changed["STHI::product_name"]["from_value"] == "A"
    assert changed["STHI::product_name"]["to_value"] == "B"
    assert changed["status"]["from_value"] == "draft"
    assert changed["status"]["to_value"] == "waiting_me"
    assert changed["STHI::product_name"]["module_key"] == "STHI"

    same = env.client.get(
        "/admin/changes/entity",
        params={
            "entity_type": "product_info",
            "entity_id": "S-2",
            "compare_from": 1,
            "compare_to": 1,
        },
        headers=_headers(env, "admin1"),
    )
    assert same.json()["comparison"]["changes"] == []

    out_of_range = env.client.get(
        "/admin/changes/entity",
        params={
            "entity_type": "product_info",
            "entity_id": "S-2",
            "compare_from": 1,
            "compare_to": 9,
        },
        headers=_headers(env, "admin1"),
    )
    assert out_of_range.status_code == 422
    assert out_of_range.json()["detail"]["code"] == "invalid_version"

    bad_type = env.client.get(
        "/admin/changes/entity",
        params={"entity_type": "nope", "entity_id": "S-2"},
        headers=_headers(env, "admin1"),
    )
    assert bad_type.status_code == 422

    empty = env.client.get(
        "/admin/changes/entity",
        params={"entity_type": "product_info", "entity_id": "missing"},
        headers=_headers(env, "admin1"),
    )
    assert empty.status_code == 200
    assert empty.json()["total_changes"] == 0
    assert empty.json()["versions"] == []


def test_change_feeds_json_and_rss(env):
    from app.services.change_log import new_request_id

    first = new_request_id()
    _record(
        env,
        username="ti1",
        entity_type="product_info",
        entity_id="S-10",
        ticket_label="Product Ten (S-10)",
        request_id=first,
        changes=[("status", "draft", "waiting_me", ""), ("product_name", "A", "B", "")],
    )
    _record(
        env,
        username="admin1",
        entity_type="action_item",
        entity_id="5",
        ticket_label="Action 5",
        changes=[("status", "", "Open", "")],
    )

    assert env.client.get(
        "/admin/changes/feed.json", headers=_headers(env, "viewer1")
    ).status_code == 403
    assert env.client.get(
        "/admin/changes/feed.rss", headers=_headers(env, "viewer1")
    ).status_code == 403

    feed = env.client.get("/admin/changes/feed.json", headers=_headers(env, "admin1"))
    assert feed.status_code == 200, feed.text
    payload = feed.json()
    assert payload["version"] == "https://jsonfeed.org/version/1.1"
    assert len(payload["items"]) == 2
    # One item per request_id even when a save touched several fields.
    assert payload["items"][0]["id"] != payload["items"][1]["id"]
    newest_titles = " ".join(item["title"] for item in payload["items"])
    assert "admin1" in newest_titles and "ti1" in newest_titles
    product_item = next(item for item in payload["items"] if item["id"] == first)
    assert "Product Ten (S-10)" in product_item["title"]
    assert "status: draft -> waiting_me" in product_item["content_text"]
    assert "product_name: A -> B" in product_item["content_text"]
    assert product_item["authors"] == [{"name": "ti1"}]
    assert product_item["date_published"]

    filtered = env.client.get(
        "/admin/changes/feed.json",
        params={"entity_type": "action_item"},
        headers=_headers(env, "admin1"),
    ).json()
    assert len(filtered["items"]) == 1
    assert "Action 5" in filtered["items"][0]["title"]

    limited = env.client.get(
        "/admin/changes/feed.json", params={"limit": 1}, headers=_headers(env, "admin1")
    ).json()
    assert len(limited["items"]) == 1

    bad_filter = env.client.get(
        "/admin/changes/feed.json", params={"entity_type": "nope"}, headers=_headers(env, "admin1")
    )
    assert bad_filter.status_code == 422

    rss = env.client.get("/admin/changes/feed.rss", headers=_headers(env, "admin1"))
    assert rss.status_code == 200, rss.text
    assert "application/rss+xml" in rss.headers["content-type"]
    root = ET.fromstring(rss.content)
    assert root.tag == "rss"
    channel = root.find("channel")
    assert channel is not None
    items = channel.findall("item")
    assert len(items) == 2
    guids = {item.findtext("guid") for item in items}
    assert first in guids
    descriptions = " ".join(item.findtext("description") or "" for item in items)
    assert "status: draft -> waiting_me" in descriptions
    assert channel.findtext("title") == "Quality Matrix change log"

    rss_filtered = env.client.get(
        "/admin/changes/feed.rss",
        params={"entity_id": "5"},
        headers=_headers(env, "admin1"),
    )
    filtered_root = ET.fromstring(rss_filtered.content)
    assert len(filtered_root.findall("channel/item")) == 1
