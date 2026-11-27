"""Product-type check layer: actions a product type rules out default to NA.

The layer reads the action's View 2 applicability (`package`, `bare_die_lid`) and the
product's own answers, then an undecided cell reads as NA instead of Pending.
"""

import csv
import io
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
MATRIX = "/pypcs/product-action-matrix"

USERS = [
    {
        "username": "admin1", "display_name": "admin1", "email": "admin@example.com",
        "role": "admin", "status": "active", "password_hash": "",
    },
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    data_dir = tmp_path / "data"
    for folder in ("QualityMatrix", "View2", "View3"):
        shutil.copytree(SOURCE_DATA_DIR / folder, data_dir / folder)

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
    user_file.parent.mkdir(parents=True, exist_ok=True)
    with user_file.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=auth.USER_HEADERS)
        writer.writeheader()
        writer.writerows(USERS)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(matrix_service, "DATA_DIR", data_dir)
    monkeypatch.setattr(matrix_service, "EVIDENCE_DIR", tmp_path / "evidence")
    monkeypatch.setattr(auth, "USER_FILE", user_file)
    monkeypatch.setattr(auth, "AUDIT_FILE", data_dir / "Auth" / "AuditLog.csv")
    monkeypatch.setattr(auth_router, "USER_FILE", user_file, raising=False)
    matrix_service.invalidate_product_action_matrix_cache()
    pypcs_service._canonical_module_keys.cache_clear()

    client = TestClient(app)
    client.data_dir = data_dir
    token, _expires = auth.issue_token("admin1")
    client.headers.update({"Authorization": f"Bearer {token}"})
    yield client
    client.close()
    matrix_service.invalidate_product_action_matrix_cache()
    pypcs_service._canonical_module_keys.cache_clear()


def _all_rows(client):
    rows, offset = [], 0
    while True:
        page = client.get(MATRIX, params={"view": "page", "limit": 200, "offset": offset}).json()
        rows.extend(page["items"])
        offset += 200
        if offset >= page["total"]:
            return rows


def _constrained_actions(data_dir):
    """Action nbrs whose View 2 applicability restricts the product type."""
    with (data_dir / "View2" / "PYPCS_ActionItems.csv").open(encoding="utf-8-sig", newline="") as source:
        actions = list(csv.DictReader(source))
    by_package = {
        row["nbr"] for row in actions if (row.get("package") or "").strip().casefold() == "bga"
    }
    by_bare_die = {
        row["nbr"] for row in actions if (row.get("bare_die_lid") or "").strip().casefold() == "bare die"
    }
    return by_package, by_bare_die


def test_product_type_verdict_rules_out_mismatched_types():
    from app.services.product_action_matrix_service import product_type_verdict

    bga_bare_die = {"package": "BGA", "bare_die_lid": "Bare die"}
    lga_lidded = {"package": "LGA", "bare_die_lid": "Lidded"}

    assert product_type_verdict(bga_bare_die, {"package": "LGA", "bare_die_lid": "Lidded"}) == (
        "na",
        "package BGA not in LGA",
    )
    assert product_type_verdict(lga_lidded, {"package": "All", "bare_die_lid": "Bare die"}) == (
        "na",
        "bare die / lid Lidded not in Bare die",
    )
    # Matches stay applicable.
    assert product_type_verdict(bga_bare_die, {"package": "BGA", "bare_die_lid": "Bare die"})[0] == "applies"
    assert product_type_verdict(lga_lidded, {"package": "BGA|LGA", "bare_die_lid": "All"})[0] == "applies"


def test_product_type_verdict_stays_unknown_when_it_cannot_tell():
    from app.services.product_action_matrix_service import product_type_verdict

    # Whatever the product says, an open action is never ruled out.
    for open_action in ("All", "NA", "Multiple", "All|BGA", ""):
        assert product_type_verdict({"package": "LGA"}, {"package": open_action})[0] == "unknown"
    # No product value for the constrained field -> cannot rule it out either.
    assert product_type_verdict({"package": ""}, {"package": "BGA"})[0] == "unknown"
    assert product_type_verdict({"package": "NA"}, {"package": "BGA"})[0] == "unknown"
    # Free-text product answers still match on word boundaries.
    messy = {"package": "LGA (for AHMT, Class) and BGA (for fuse, EQA, PLTS)"}
    assert product_type_verdict(messy, {"package": "BGA"})[0] == "applies"


def test_api_row_keeps_a_saved_decision_over_the_auto_na():
    from app.services.product_action_matrix_service import PRODUCT_ACTION_MATRIX_HEADERS, _api_row

    def flat(action_nbr, decision):
        row = {header: "" for header in PRODUCT_ACTION_MATRIX_HEADERS}
        row.update({
            "product_key": "k", "module_group": "HDMx", "action_nbr": action_nbr,
            "suggested_status": "NA", "suggested_comment": "Auto: package BGA not in LGA",
            **decision,
        })
        return row

    payload = _api_row([
        flat("4", {}),                                   # nobody decided: the layer fills NA
        flat("5", {"status": "Yes", "updated_by": "someone"}),  # a person decided: keep it
    ])
    assert payload["cells"]["4"]["status"] == "NA"
    assert payload["cells"]["4"]["not_applicable"] is True
    assert payload["cells"]["5"]["status"] == "Yes"
    assert payload["cells"]["5"]["not_applicable"] is True


def test_matrix_defaults_inapplicable_cells_to_na(env):
    by_package, by_bare_die = _constrained_actions(env.data_dir)
    if not by_package or not by_bare_die:
        pytest.skip("the sample data has no product-type constrained actions")

    rows = _all_rows(env)

    checked_lidded = checked_lga = checked_bare_die = 0
    for row in rows:
        package = (row.get("package") or "").casefold()
        lid = (row.get("bare_die_lid") or "").casefold()
        cells = row.get("cells") or {}
        if lid == "lidded":
            for nbr in by_bare_die:
                cell = cells.get(nbr)
                if cell is None:
                    continue
                checked_lidded += 1
                assert cell["not_applicable"] is True, (row["product_key"], nbr)
                assert cell["status"] == "NA"
        elif lid == "bare die":
            for nbr in by_bare_die:
                cell = cells.get(nbr)
                if cell is None:
                    continue
                checked_bare_die += 1
                assert cell["not_applicable"] is False, (row["product_key"], nbr)
        if package == "lga":
            for nbr in by_package:
                cell = cells.get(nbr)
                if cell is None:
                    continue
                checked_lga += 1
                assert cell["not_applicable"] is True, (row["product_key"], nbr)
                assert cell["status"] == "NA"

    assert checked_lidded and checked_lga and checked_bare_die, (
        checked_lidded, checked_lga, checked_bare_die
    )

    # Whatever is flagged auto-NA must read as NA, never as a decided status.
    for row in rows:
        for nbr, cell in (row.get("cells") or {}).items():
            if cell.get("not_applicable"):
                assert cell["status"] == "NA", (row["product_key"], nbr, cell["status"])


def test_export_reports_the_auto_na(env):
    by_package, _by_bare_die = _constrained_actions(env.data_dir)
    if not by_package:
        pytest.skip("the sample data has no package constrained actions")

    rows = _all_rows(env)
    target = next(
        (row for row in rows if (row.get("package") or "").casefold() == "lga"), None
    )
    assert target is not None

    csv_text = env.get(f"{MATRIX}/export").content.decode("utf-8-sig")
    exported = [
        row for row in csv.DictReader(io.StringIO(csv_text, newline=""))
        if row["product_key"] == target["product_key"]
    ]
    assert exported
    for row in exported:
        if row["action_nbr"] in by_package:
            assert row["status"] == "NA", row


def test_saving_a_row_persists_the_auto_na(env):
    by_package, _by_bare_die = _constrained_actions(env.data_dir)
    if not by_package:
        pytest.skip("the sample data has no package constrained actions")

    target = next(
        (
            row for row in _all_rows(env)
            if (row.get("package") or "").casefold() == "lga"
            and any(nbr in (row.get("cells") or {}) for nbr in by_package)
        ),
        None,
    )
    assert target is not None

    # Save the row exactly as the editor would: the auto-NA cells keep NA.
    cells = [
        {"action_nbr": int(nbr), "status": "NA", "comment": "", "evidence": []}
        for nbr, cell in (target.get("cells") or {}).items()
        if cell.get("not_applicable")
    ]
    assert cells
    response = env.put(
        f"{MATRIX}/rows",
        json={
            "product_key": target["product_key"],
            "module_group": target["module_group"],
            "mode": "draft",
            "cells": cells,
        },
    )
    assert response.status_code == 200, response.text

    detail = env.get(
        f"{MATRIX}/row",
        params={"product_key": target["product_key"], "module_group": target["module_group"]},
    ).json()["row"]
    for cell in cells:
        saved = detail["cells"][str(cell["action_nbr"])]
        assert saved["status"] == "NA"
        assert saved["updated_by"] == "admin1"
