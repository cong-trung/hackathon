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
    _user("me1", "ME", email="owner.a@example.com"),
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("EDIT_PIN", raising=False)
    data_dir = tmp_path / "data"
    for folder in ("QualityMatrix", "View2", "View3"):
        shutil.copytree(SOURCE_DATA_DIR / folder, data_dir / folder)

    # Turn off required flags so these tests only exercise the value rules they post.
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


def _post(client, headers, cells, modules, status="draft", **extra):
    product_name = next(
        (
            cell["answer"]
            for cell in cells
            if cell.get("question_id") == "product_name" and cell.get("answer")
        ),
        "Test Product",
    )
    body = {
        "selected_modules": modules,
        "status": status,
        "product_name": product_name,
        "cells": cells,
        **extra,
    }
    if status == "final":
        body.setdefault("mail_reviewed", True)
    return client.post("/pypcs/matrix-submission", json=body, headers=headers)


def _tp_cell(module_key, answer):
    return {"question_id": "tp_name", "module_key": module_key, "answer": answer}


# --- Requirement 1: TP name rules -------------------------------------------------


def test_tp_name_class_module_needs_seven_characters(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    short = _post(client, ti, [_tp_cell("HDMx_Class", "ABC12%")], ["HDMx_Class"])
    assert short.status_code == 400, short.text
    detail = short.json()["detail"]
    assert detail["invalid_cells"] == [
        {
            "question_id": "tp_name",
            "module_key": "HDMx_Class",
            "message": detail["invalid_cells"][0]["message"],
        }
    ]
    assert "7" in detail["message"]

    ok = _post(client, ti, [_tp_cell("HDMx_Class", "ADLS6P5%")], ["HDMx_Class"])
    assert ok.status_code == 200, ok.text


def test_tp_name_seven_char_rule_does_not_apply_to_other_modules(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    for module_key, answer in (("STHI", "ADLM%"), ("LCBI", "pl"), ("HDMx_EQA", "A")):
        response = _post(client, ti, [_tp_cell(module_key, answer)], [module_key])
        assert response.status_code == 200, f"{module_key}: {response.text}"


def test_tp_name_rejects_special_characters_except_percent(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    for module_key, answer in (
        ("HDMx_Class", "ADLP/682%"),
        ("STHI", "TP 123"),
        ("LCBI", "ADLM:6%"),
        ("HDMx_EQA", "ADLM_6%"),
    ):
        response = _post(client, ti, [_tp_cell(module_key, answer)], [module_key])
        assert response.status_code == 400, f"{module_key} accepted {answer!r}"
        invalid = response.json()["detail"]["invalid_cells"]
        assert invalid[0]["question_id"] == "tp_name"
        assert "%" in invalid[0]["message"]

    ok = _post(client, ti, [_tp_cell("STHI", "ADLP682%")], ["STHI"])
    assert ok.status_code == 200, ok.text


def test_tp_name_blank_is_allowed_on_draft(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")
    response = _post(client, ti, [_tp_cell("HDMx_Class", "")], ["HDMx_Class"])
    assert response.status_code == 200, response.text


def test_me_save_ignores_legacy_tp_name_in_unowned_module(env):
    client, data_dir, auth = env
    ti = _headers(auth, "ti1")

    setup = _post(
        client,
        ti,
        [
            {"question_id": "product_name", "module_key": "HDMx_Class", "answer": "Legacy Product"},
            {"question_id": "product_name", "module_key": "STHI", "answer": "Legacy Product"},
            {"question_id": "pdo_owner", "module_key": "STHI", "answer": "owner.a@example.com"},
            _tp_cell("HDMx_Class", "ADLP682"),
            _tp_cell("STHI", "ADLM%"),
        ],
        ["HDMx_Class", "STHI"],
    )
    assert setup.status_code == 200, setup.text
    submission_id = setup.json()["submission_id"]

    # Simulate a legacy value that predates the character rule in the unowned module.
    cells_path = data_dir / SUBMISSION_CELLS_FILE
    cells = _read_csv(cells_path)
    for row in cells:
        if (row["submission_id"] == submission_id
                and row["question_id"] == "tp_name"
                and row["module_key"] == "HDMx_Class"):
            row["answer"] = "Class: ADLP6%"
    _write_csv(cells_path, cells, list(cells[0]))

    me = _headers(auth, "me1")
    response = _post(
        client,
        me,
        [
            _tp_cell("HDMx_Class", "Class: ADLP6%"),
            _tp_cell("STHI", "ADLM%"),
        ],
        ["HDMx_Class", "STHI"],
        role="ME",
        submission_id=submission_id,
        product_name="Legacy Product",
    )
    assert response.status_code == 200, response.text


# --- Requirement 3: implementation stage + expected completion date --------------


def test_questions_expose_split_timeline_fields(env):
    client, _data_dir, _auth = env
    items = client.get("/pypcs/questions").json()["items"]
    by_id = {item["question_id"]: item for item in items}

    stage = by_id["implementation_stage"]
    assert stage["field_type"] == "select"
    assert stage["options"] == ["ES", "QS", "PRQ", "HVM"]
    assert stage["is_general_info"] is True

    date_question = by_id["expected_completion_date"]
    assert date_question["display_label"] == "Expected completion date (mm/dd/yyyy)"
    assert date_question["field_type"] == "date"
    assert date_question["is_general_info"] is True

    ids = [item["question_id"] for item in items]
    assert ids.index("expected_completion_date") == ids.index("implementation_stage") + 1


def test_expected_completion_date_accepts_mm_dd_yyyy_only(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    valid = _post(
        client, ti,
        [{"question_id": "expected_completion_date", "module_key": "STHI", "answer": "12/31/2026"}],
        ["STHI"],
    )
    assert valid.status_code == 200, valid.text

    for bad in ("2026-12-31", "1/5/2026", "02/30/2026", "13/01/2026", "abc"):
        response = _post(
            client, ti,
            [{"question_id": "expected_completion_date", "module_key": "STHI", "answer": bad}],
            ["STHI"],
        )
        assert response.status_code == 400, f"accepted {bad!r}"
        assert response.json()["detail"]["invalid_cells"][0]["question_id"] == "expected_completion_date"


def test_implementation_stage_options_enforced_from_waiting_me(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    draft = _post(
        client, ti,
        [{"question_id": "implementation_stage", "module_key": "STHI", "answer": "8"}],
        ["STHI"],
        status="draft",
    )
    assert draft.status_code == 200, draft.text

    bad = _post(
        client, ti,
        [{"question_id": "implementation_stage", "module_key": "STHI", "answer": "8"}],
        ["STHI"],
        status="waiting_me",
    )
    assert bad.status_code == 400
    assert bad.json()["detail"]["invalid_cells"][0]["question_id"] == "implementation_stage"

    ok = _post(
        client, ti,
        [{"question_id": "implementation_stage", "module_key": "STHI", "answer": "qs"}],
        ["STHI"],
        status="waiting_me",
    )
    assert ok.status_code == 200, ok.text
    detail = client.get(f"/pypcs/submissions/{ok.json()['submission_id']}").json()
    stages = {
        cell["answer"] for cell in detail["cells"]
        if cell["question_id"] == "implementation_stage"
    }
    assert stages == {"QS"}


# --- Requirement 4: submission detail general info -------------------------------


def test_submission_detail_returns_general_info(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    response = _post(
        client, ti,
        [
            {"question_id": "product_name", "module_key": "STHI", "answer": "Detail Product"},
            {"question_id": "product_group_email", "module_key": "STHI", "answer": "group.dl@example.com"},
            {"question_id": "implementation_stage", "module_key": "STHI", "answer": "QS"},
            {"question_id": "expected_completion_date", "module_key": "STHI", "answer": "12/31/2026"},
            _tp_cell("STHI", "ADLM%"),
        ],
        ["STHI"],
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["submission_id"]

    detail = client.get(f"/pypcs/submissions/{submission_id}").json()
    general = {item["question_id"]: item for item in detail["general_info"]}

    assert general["product_name"]["answer"] == "Detail Product"
    assert general["product_group_email"]["answer"] == "group.dl@example.com"
    assert general["implementation_stage"]["answer"] == "QS"
    assert general["expected_completion_date"]["answer"] == "12/31/2026"
    assert general["expected_completion_date"]["has_module_variance"] is False
    # tp_name is a per-module answer, not general info.
    assert "tp_name" not in general
    # Every general-info question is present, even when unanswered.
    assert general["product_remark"]["answer"] == ""

    cell = next(c for c in detail["cells"] if c["question_id"] == "implementation_stage")
    assert cell["is_general_info"] is True
    assert isinstance(cell["sort_order"], int)


def test_submission_detail_flags_general_info_module_variance(env):
    client, _data_dir, auth = env
    ti = _headers(auth, "ti1")

    response = _post(
        client, ti,
        [
            {"question_id": "product_name", "module_key": "STHI", "answer": "Variance Product"},
            {"question_id": "product_name", "module_key": "LCBI", "answer": "Variance Product"},
            {"question_id": "segment", "module_key": "STHI", "answer": "Client mobile"},
            {"question_id": "segment", "module_key": "LCBI", "answer": "Server"},
        ],
        ["STHI", "LCBI"],
    )
    assert response.status_code == 200, response.text
    detail = client.get(f"/pypcs/submissions/{response.json()['submission_id']}").json()
    segment = next(item for item in detail["general_info"] if item["question_id"] == "segment")
    assert segment["has_module_variance"] is True
    assert segment["answer"] == "Client mobile"


def test_general_info_prefers_module_answers_over_legacy(env):
    client, data_dir, auth = env
    ti = _headers(auth, "ti1")
    response = _post(
        client, ti,
        [
            {"question_id": "product_name", "module_key": "STHI", "answer": "aaaa"},
            {"question_id": "product_name", "module_key": "LCBI", "answer": "aaaa"},
        ],
        ["STHI", "LCBI"],
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["submission_id"]

    # A legacy blank-module answer must not count as a second value.
    cells_path = data_dir / SUBMISSION_CELLS_FILE
    cells = _read_csv(cells_path)
    cells.append({
        "submission_id": submission_id,
        "question_id": "product_name",
        "module_key": "",
        "role": "TI",
        "answer": "Demo",
        "updated_at": "",
        "updated_by": "legacy",
    })
    _write_csv(cells_path, cells, list(cells[0]))

    detail = client.get(f"/pypcs/submissions/{submission_id}").json()
    product = next(
        item for item in detail["general_info"] if item["question_id"] == "product_name"
    )
    assert product["answer"] == "aaaa"
    assert product["has_module_variance"] is False
