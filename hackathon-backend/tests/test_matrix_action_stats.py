"""Per-action proliferation tokens on the Quality Product Matrix page.

Proliferation = Yes / (products the action applies to - NA).
"""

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
    yield client, auth
    client.close()
    matrix_service.invalidate_product_action_matrix_cache()
    pypcs_service._canonical_module_keys.cache_clear()


def _row(module_group, statuses):
    return {
        "module_group": module_group,
        "cells": {str(nbr): {"status": status} for nbr, status in statuses.items()},
    }


def test_action_proliferation_is_yes_over_products_minus_na():
    from app.services.product_action_matrix_service import action_stats

    rows = [
        _row("STHI", {"1": "Yes", "2": "Yes"}),
        _row("STHI", {"1": "NoGo", "2": "NA"}),
        _row("STHI", {"1": "NA", "2": ""}),          # no saved decision reads as Pending
        _row("STHI", {"1": "Pending", "2": "NoGo"}),
        _row("LCBI", {"3": "Yes"}),                 # actions 1/2 only cover STHI
    ]
    actions = [
        {"nbr": 1, "modules": ["sthi"]},             # module match is case-insensitive
        {"nbr": 2, "modules": ["STHI"]},
        {"nbr": 3, "modules": ["LCBI"]},
        {"nbr": 4, "modules": []},
    ]

    stats = action_stats(rows, actions)

    assert stats["1"] == {
        "yes": 1, "decided": 2, "na": 1, "checked": 4, "applicable": 3,
        "proliferation_pct": 33, "completion_pct": 67,
    }
    assert stats["2"] == {
        "yes": 1, "decided": 2, "na": 1, "checked": 4, "applicable": 3,
        "proliferation_pct": 33, "completion_pct": 67,
    }
    assert stats["3"] == {
        "yes": 1, "decided": 1, "na": 0, "checked": 1, "applicable": 1,
        "proliferation_pct": 100, "completion_pct": 100,
    }
    assert stats["4"] == {
        "yes": 0, "decided": 0, "na": 0, "checked": 0, "applicable": 0,
        "proliferation_pct": None, "completion_pct": None,
    }


def test_action_stats_treat_a_missing_cell_as_pending():
    from app.services.product_action_matrix_service import action_stats

    stats = action_stats([{"module_group": "STHI", "cells": {}}], [{"nbr": 7, "modules": ["STHI"]}])

    assert stats["7"]["checked"] == 1
    assert stats["7"]["applicable"] == 1
    assert stats["7"]["proliferation_pct"] == 0


def test_matrix_page_action_stats_agree_with_the_tab_totals(env):
    client, auth = env
    token, _expires = auth.issue_token("admin1")
    response = client.get(
        MATRIX, params={"view": "page", "limit": 1}, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    page = response.json()

    per_action = page["action_stats"]
    overall = page["overall"]
    assert set(per_action) == {str(action["nbr"]) for action in page["actions"]}

    for nbr, stats in per_action.items():
        assert stats["applicable"] == stats["checked"] - stats["na"]
        assert stats["applicable"] >= 0
        assert stats["yes"] <= stats["decided"] <= stats["applicable"]
        expected = round(100 * stats["yes"] / stats["applicable"]) if stats["applicable"] else None
        assert stats["proliferation_pct"] == expected, nbr
        expected_completion = (
            round(100 * stats["decided"] / stats["applicable"]) if stats["applicable"] else None
        )
        assert stats["completion_pct"] == expected_completion, nbr

    # The per-action numbers must add up to the same totals the per-row banner shows.
    assert sum(stats["applicable"] for stats in per_action.values()) == overall["applicable"]
    assert sum(stats["yes"] for stats in per_action.values()) == overall["yes"]
    assert sum(stats["decided"] for stats in per_action.values()) == overall["decided"]
