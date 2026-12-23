import csv
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


os.environ.setdefault(
    "QUALITY_MATRIX_AUTH_SECRET", "test-auth-secret-at-least-thirty-two-characters"
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATA_DIR = BACKEND_ROOT / "data"
QUESTION_MODULE_MAP = "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv"
SUBMISSIONS_FILE = "QualityMatrix/PYPCS_Submissions.csv"
SUBMISSION_CELLS_FILE = "QualityMatrix/PYPCS_SubmissionCells.csv"


def _write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _user(username, role, status="active", email=""):
    return {
        "username": username,
        "display_name": username,
        "email": email,
        "role": role,
        "status": status,
        "password_hash": "",
    }


USERS = [
    _user("admin1", "admin", email="admin@example.com"),
    _user("ti1", "TI", email="ti@example.com"),
    _user("me1", "ME", email="owner.b@example.com"),
    _user("viewer1", "viewer", email="viewer@example.com"),
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("EDIT_PIN", raising=False)
    data_dir = tmp_path / "data"
    for folder in ("QualityMatrix", "View2", "View3"):
        shutil.copytree(SOURCE_DATA_DIR / folder, data_dir / folder)

    # Turn off required flags so a final submit only needs the cells we send.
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


def _save(client, headers, **payload):
    body = {"status": "draft", **payload}
    if body.get("status") == "final":
        # A final save must carry the reviewed mail (mandatory review gate).
        body.setdefault("mail_reviewed", True)
    return client.post("/pypcs/matrix-submission", json=body, headers=headers)


def _draft_ticket(client, headers, answer="owner.a@example.com"):
    response = _save(
        client,
        headers,
        selected_modules=["STHI"],
        product_name="Revision Product",
        cells=[
            {
                "question_id": "product_name",
                "module_key": "STHI",
                "answer": "Revision Product",
            },
            {"question_id": "pdo_owner", "module_key": "STHI", "answer": answer},
        ],
    )
    assert response.status_code == 200, response.text
    return response.json()["submission_id"]


def _set_submission_status(data_dir, submission_id, status):
    path = data_dir / SUBMISSIONS_FILE
    rows = _read_csv(path)
    for row in rows:
        if row["submission_id"] == submission_id:
            row["status"] = status
    _write_csv(path, rows, list(rows[0]))


def _submission_row(data_dir, submission_id):
    return next(
        row
        for row in _read_csv(data_dir / SUBMISSIONS_FILE)
        if row["submission_id"] == submission_id
    )


def _cells_by_question(data_dir, submission_id):
    return {
        row["question_id"]: row["answer"]
        for row in _read_csv(data_dir / SUBMISSION_CELLS_FILE)
        if row["submission_id"] == submission_id
    }


def _final_ticket(client, data_dir, headers):
    submission_id = _draft_ticket(client, headers)
    _set_submission_status(data_dir, submission_id, "final")
    return submission_id


def _revision_cells(answer="owner.b@example.com"):
    return [
        {
            "question_id": "product_name",
            "module_key": "STHI",
            "answer": "Revision Product",
        },
        {"question_id": "pdo_owner", "module_key": "STHI", "answer": answer},
    ]


def _revise(client, headers, submission_id, status="final", **extra):
    return _save(
        client,
        headers,
        submission_id=submission_id,
        status=status,
        selected_modules=["STHI"],
        product_name="Revision Product",
        cells=_revision_cells(),
        **extra,
    )


# --- Ticket revisions --------------------------------------------------------


def test_resaving_final_creates_linked_revision(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)

    response = _revise(client, admin, original_id, edit_reason="fix typo")
    assert response.status_code == 200, response.text
    result = response.json()
    new_id = result["submission_id"]

    assert result["message"] == "revised"
    assert new_id != original_id
    assert result["previous_id"] == original_id
    assert result["status"] == "final"

    # The original final ticket is untouched.
    original_row = _submission_row(data_dir, original_id)
    assert original_row["status"] == "final"
    assert original_row["previous_id"] == ""
    assert (
        _cells_by_question(data_dir, original_id)["pdo_owner"]
        == "owner.a@example.com"
    )

    # The revision follows the chain and carries the updated cells.
    revision_row = _submission_row(data_dir, new_id)
    assert revision_row["previous_id"] == original_id
    assert revision_row["status"] == "final"
    assert (
        _cells_by_question(data_dir, new_id)["pdo_owner"]
        == "owner.b@example.com"
    )


def test_revision_records_history_and_change_log(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)
    new_id = _revise(
        client, admin, original_id, edit_reason="fix typo"
    ).json()["submission_id"]

    history = client.get(
        f"/pypcs/submissions/{original_id}/history", headers=admin
    ).json()
    revise_entries = [entry for entry in history if entry["action"] == "revise"]
    assert revise_entries, "the old ticket must record a revise entry"
    assert new_id in revise_entries[0]["reason"]
    assert "fix typo" in revise_entries[0]["reason"]

    log_rows = _read_csv(data_dir / "Auth" / "ChangeLog.csv")
    revision_rows = [row for row in log_rows if row["entity_id"] == new_id]
    assert revision_rows
    assert any(
        row["field"] == "previous_id" and row["new_value"] == original_id
        for row in revision_rows
    )


def test_draft_revision_keeps_chain_when_saved_and_finalized(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)

    first = _revise(client, admin, original_id, status="draft").json()
    revision_id = first["submission_id"]
    assert first["message"] == "revised"
    assert revision_id != original_id
    assert first["previous_id"] == original_id
    assert first["status"] == "draft"

    second = _revise(client, admin, revision_id, status="draft").json()
    assert second["submission_id"] == revision_id
    assert second["message"] == "updated"
    assert second["previous_id"] == original_id

    finalized = _revise(client, admin, revision_id, status="final").json()
    assert finalized["submission_id"] == revision_id
    assert finalized["status"] == "final"
    assert finalized["previous_id"] == original_id

    chained = _revise(client, admin, revision_id, status="final").json()
    assert chained["submission_id"] != revision_id
    assert chained["previous_id"] == revision_id


def test_ti_can_revise_final_ticket(env):
    client, data_dir, auth = env
    original_id = _final_ticket(client, data_dir, _headers(auth, "admin1"))
    ti = _headers(auth, "ti1")

    response = _revise(client, ti, original_id, edit_reason="TI fix")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["message"] == "revised"
    assert result["previous_id"] == original_id
    assert result["submission_id"] != original_id

    revision_row = _submission_row(data_dir, result["submission_id"])
    assert revision_row["previous_id"] == original_id
    # The original final ticket is untouched.
    assert _submission_row(data_dir, original_id)["status"] == "final"

    detail = client.get(f"/pypcs/submissions/{original_id}", headers=ti).json()
    assert detail["permissions"]["can_edit"] is True
    assert detail["permissions"]["can_delete"] is False
    # Deleting a final ticket stays admin-only.
    denied = client.delete(f"/pypcs/submissions/{original_id}", headers=ti)
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "admin_required"


def test_me_and_viewer_cannot_revise_final_ticket(env):
    client, data_dir, auth = env
    original_id = _final_ticket(client, data_dir, _headers(auth, "admin1"))

    me_response = _revise(client, _headers(auth, "me1"), original_id)
    assert me_response.status_code == 403
    assert me_response.json()["detail"]["code"] in {
        "final_edit_forbidden", "me_cannot_change_status",
    }

    viewer_response = _revise(client, _headers(auth, "viewer1"), original_id)
    assert viewer_response.status_code == 403
    assert _submission_row(data_dir, original_id)["status"] == "final"

    for username in ("me1", "viewer1"):
        detail = client.get(
            f"/pypcs/submissions/{original_id}", headers=_headers(auth, username)
        ).json()
        assert detail["permissions"]["can_edit"] is False


def test_revision_conflict_check_uses_original_ticket_version(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)

    stale = _revise(client, admin, original_id, expected_version="stale-version")
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "conflict"

    detail = client.get(f"/pypcs/submissions/{original_id}", headers=admin).json()
    current_version = detail["submission"]["versions"]["ALL"]
    ok = _revise(client, admin, original_id, expected_version=current_version)
    assert ok.status_code == 200, ok.text
    assert ok.json()["previous_id"] == original_id


def test_list_and_detail_expose_chain(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)
    new_id = _revise(client, admin, original_id).json()["submission_id"]

    listing = client.get("/pypcs/submissions", headers=admin).json()
    items = {item["submission_id"]: item for item in listing["items"]}
    assert items[new_id]["previous_id"] == original_id
    assert items[new_id]["superseded_by"] == ""
    assert items[original_id]["previous_id"] == ""
    assert items[original_id]["superseded_by"] == new_id

    detail = client.get(f"/pypcs/submissions/{original_id}", headers=admin).json()
    assert detail["submission"]["previous_id"] == ""
    assert detail["superseded_by"] == new_id

    revision_detail = client.get(
        f"/pypcs/submissions/{new_id}", headers=admin
    ).json()
    assert revision_detail["submission"]["previous_id"] == original_id
    assert revision_detail["superseded_by"] == ""


def test_direct_final_revision_sends_no_mail(env, monkeypatch):
    client, data_dir, auth = env
    import app.routers.pypcs as pypcs_router

    calls = []
    monkeypatch.setattr(
        pypcs_router,
        "notify_final_submission",
        lambda **kwargs: calls.append(kwargs),
    )

    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)
    _revise(client, admin, original_id)

    # Resaving a final ticket keeps the final-submission mail silent;
    # only a fresh draft-to-final submit notifies stakeholders.
    assert calls == []


def test_finalizing_a_draft_revision_sends_mail_once(env, monkeypatch):
    client, data_dir, auth = env
    import app.routers.pypcs as pypcs_router

    calls = []
    monkeypatch.setattr(
        pypcs_router,
        "notify_final_submission",
        lambda **kwargs: calls.append(kwargs),
    )

    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)
    revision_id = _revise(client, admin, original_id, status="draft").json()[
        "submission_id"
    ]
    assert calls == []

    finalized = _revise(client, admin, revision_id, status="final")
    assert finalized.status_code == 200, finalized.text
    assert [call["submission_id"] for call in calls] == [revision_id]


def test_duplicate_keeps_its_own_token(env):
    client, data_dir, auth = env
    admin = _headers(auth, "admin1")
    original_id = _final_ticket(client, data_dir, admin)
    revision_id = _revise(client, admin, original_id, status="draft").json()[
        "submission_id"
    ]

    duplicated = client.post(
        f"/pypcs/submissions/{revision_id}/duplicate", headers=admin
    )
    assert duplicated.status_code == 201, duplicated.text
    duplicate_id = duplicated.json()["submission_id"]

    # A duplicate is a fresh copy, not a linked revision.
    assert _submission_row(data_dir, duplicate_id)["previous_id"] == ""
    # The draft revision keeps its own chain.
    assert _submission_row(data_dir, revision_id)["previous_id"] == original_id
