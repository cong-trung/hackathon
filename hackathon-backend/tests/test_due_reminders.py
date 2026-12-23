import csv
import os
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


os.environ.setdefault(
    "QUALITY_MATRIX_AUTH_SECRET", "test-auth-secret-at-least-thirty-two-characters"
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATA_DIR = BACKEND_ROOT / "data"
QUESTION_MODULE_MAP = "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv"
SUBMISSION_CELLS_FILE = "QualityMatrix/PYPCS_SubmissionCells.csv"
MAIL_LOG_FILE = "Auth/MailLog.csv"

TODAY = date(2026, 12, 23)
OWNER = "owner.a@example.com"
GROUP = "group.dl@example.com"


def _write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _user(username, role, email=""):
    return {
        "username": username,
        "display_name": username,
        "email": email,
        "role": role,
        "status": "active",
        "password_hash": "",
    }


USERS = [
    _user("admin1", "admin", email="admin@example.com"),
    _user("ti1", "TI", email="ti@example.com"),
    _user("me1", "ME", email=OWNER),
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("EDIT_PIN", raising=False)
    data_dir = tmp_path / "data"
    for folder in ("QualityMatrix", "View2", "View3"):
        shutil.copytree(SOURCE_DATA_DIR / folder, data_dir / folder)

    map_path = data_dir / QUESTION_MODULE_MAP
    map_rows = _read_csv(map_path)
    for row in map_rows:
        row["required"] = "N"
    _write_csv(map_path, map_rows, list(map_rows[0]))

    import app.auth as auth
    import app.config as config
    import app.io.concurrency as concurrency
    import app.io.generic_csv as generic_csv
    import app.routers.auth as auth_router
    import app.services.product_action_matrix_service as matrix_service
    import app.services.pypcs_service as pypcs_service
    from app.main import app

    app.dependency_overrides.clear()
    user_file = data_dir / "Auth" / "Users.csv"
    _write_csv(user_file, USERS, auth.USER_HEADERS)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(matrix_service, "DATA_DIR", data_dir)
    monkeypatch.setattr(auth, "USER_FILE", user_file)
    monkeypatch.setattr(auth, "AUDIT_FILE", data_dir / "Auth" / "AuditLog.csv")
    monkeypatch.setattr(auth_router, "USER_FILE", user_file, raising=False)
    pypcs_service._canonical_module_keys.cache_clear()

    client = TestClient(app)
    yield client, data_dir, auth
    client.close()
    pypcs_service._canonical_module_keys.cache_clear()


def _headers(auth, username):
    token, _expires_at = auth.issue_token(username)
    return {"Authorization": f"Bearer {token}"}


def _post_ticket(client, headers, *, due, product, status="draft", module="STHI", stage="QS"):
    cells = [
        {"question_id": "product_name", "module_key": module, "answer": product},
        {"question_id": "pdo_owner", "module_key": module, "answer": OWNER},
        {"question_id": "product_group_email", "module_key": module, "answer": GROUP},
        {"question_id": "implementation_stage", "module_key": module, "answer": stage},
        {"question_id": "expected_completion_date", "module_key": module, "answer": due},
    ]
    body = {
        "selected_modules": [module],
        "status": status,
        "product_name": product,
        "cells": cells,
    }
    if status == "final":
        body["mail_reviewed"] = True
    return client.post("/pypcs/matrix-submission", json=body, headers=headers)


def _due_str(day):
    return day.strftime("%m/%d/%Y")


def _timeline_rows(data_dir):
    return [
        row for row in _read_csv(data_dir / MAIL_LOG_FILE)
        if row.get("event") == "timeline_due"
    ]


def test_due_window_boundaries(env):
    from app.services.due_reminder_service import find_due_submissions

    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")
    ids = {}
    for offset in (-1, 0, 1, 7, 8):
        response = _post_ticket(
            client, ti, due=_due_str(TODAY + timedelta(days=offset)), product=f"Due {offset}",
        )
        assert response.status_code == 200, response.text
        ids[offset] = response.json()["submission_id"]

    due_ids = {item["submission_id"] for item in find_due_submissions(TODAY)}
    assert due_ids == {ids[0], ids[1], ids[7]}


def test_superseded_and_malformed_dates_are_skipped(env):
    from app.services.due_reminder_service import find_due_submissions

    client, data_dir, auth = env
    ti = _headers(auth, "ti1")

    # A final ticket that was revised: only the latest revision is evaluated.
    original = _post_ticket(
        client, ti, due=_due_str(TODAY + timedelta(days=3)), product="Superseded", status="final",
    ).json()["submission_id"]
    revision = client.post(
        "/pypcs/matrix-submission",
        json={
            "submission_id": original,
            "selected_modules": ["STHI"],
            "status": "final",
            "mail_reviewed": True,
            "product_name": "Superseded",
            "cells": [
                {"question_id": "product_name", "module_key": "STHI", "answer": "Superseded"},
                {"question_id": "pdo_owner", "module_key": "STHI", "answer": OWNER},
                {"question_id": "product_group_email", "module_key": "STHI", "answer": GROUP},
                {"question_id": "expected_completion_date", "module_key": "STHI",
                 "answer": _due_str(TODAY + timedelta(days=3))},
            ],
        },
        headers=ti,
    )
    assert revision.status_code == 200, revision.text
    revision_id = revision.json()["submission_id"]
    assert revision.json()["previous_id"] == original

    # A malformed stored date is ignored instead of raising.
    malformed = _post_ticket(
        client, ti, due=_due_str(TODAY + timedelta(days=2)), product="Malformed",
    ).json()["submission_id"]
    cells_path = data_dir / SUBMISSION_CELLS_FILE
    cells = _read_csv(cells_path)
    for row in cells:
        if (row["submission_id"] == malformed
                and row["question_id"] == "expected_completion_date"):
            row["answer"] = "not-a-date"
    _write_csv(cells_path, cells, list(cells[0]))

    due_ids = {item["submission_id"] for item in find_due_submissions(TODAY)}
    assert revision_id in due_ids
    assert original not in due_ids
    assert malformed not in due_ids


def test_run_sends_once_per_day_and_again_next_day(env):
    from app.services.due_reminder_service import run_daily_due_reminders

    client, data_dir, auth = env
    ti = _headers(auth, "ti1")
    response = _post_ticket(
        client, ti, due=_due_str(TODAY + timedelta(days=3)), product="Remind Me",
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["submission_id"]

    first = run_daily_due_reminders(TODAY)
    assert first["logged"] == 1
    assert first["submission_ids"] == [submission_id]

    second = run_daily_due_reminders(TODAY)
    assert second["checked"] == 1
    assert second["already_notified"] == 1
    assert second["submission_ids"] == []

    rows = _timeline_rows(data_dir)
    assert len(rows) == 1
    assert rows[0]["submission_id"] == submission_id
    assert rows[0]["status"] == "logged"
    assert OWNER in rows[0]["to"]
    assert GROUP in rows[0]["to"]
    assert "ti@example.com" in rows[0]["to"]

    next_day = run_daily_due_reminders(TODAY + timedelta(days=1))
    assert next_day["submission_ids"] == [submission_id]
    assert len(_timeline_rows(data_dir)) == 2


def test_failed_attempt_is_retried_on_the_same_day(env, monkeypatch):
    import app.services.notification_service as notification_service
    from app.services.due_reminder_service import run_daily_due_reminders

    client, data_dir, auth = env
    ti = _headers(auth, "ti1")
    response = _post_ticket(
        client, ti, due=_due_str(TODAY), product="Retry Me",
    )
    assert response.status_code == 200, response.text

    original_deliver = notification_service._deliver

    def failing_deliver(message):
        raise TimeoutError("smtp down")

    monkeypatch.setattr(notification_service, "_deliver", failing_deliver)
    failed = run_daily_due_reminders(TODAY)
    assert failed["failed"] == 1

    monkeypatch.setattr(notification_service, "_deliver", original_deliver)
    retried = run_daily_due_reminders(TODAY)
    assert retried["logged"] == 1
    assert retried["already_notified"] == 0


def test_dry_run_and_admin_trigger(env):
    from app.services.due_reminder_service import run_daily_due_reminders

    client, data_dir, auth = env
    ti = _headers(auth, "ti1")
    response = _post_ticket(
        client, ti, due=_due_str(TODAY), product="Dry Run",
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["submission_id"]

    dry = run_daily_due_reminders(TODAY, dry_run=True)
    assert dry["would_notify"] == [submission_id]
    assert _timeline_rows(data_dir) == []

    denied = client.post("/admin/reminders/due/run", headers=ti)
    assert denied.status_code == 403

    admin = _headers(auth, "admin1")
    triggered = client.post(
        "/admin/reminders/due/run",
        params={"as_of": TODAY.isoformat(), "dry_run": "true"},
        headers=admin,
    )
    assert triggered.status_code == 200, triggered.text
    assert triggered.json()["would_notify"] == [submission_id]
    assert _timeline_rows(data_dir) == []

    run = client.post(
        "/admin/reminders/due/run",
        params={"as_of": TODAY.isoformat()},
        headers=admin,
    )
    assert run.status_code == 200, run.text
    assert run.json()["submission_ids"] == [submission_id]
    assert len(_timeline_rows(data_dir)) == 1
