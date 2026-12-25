"""Tests for the deterministic chat analytics helpers."""

import pytest

import app.services.chat_analytics as analytics


@pytest.fixture(autouse=True)
def _stub_view3(monkeypatch):
    """View 3 lives in the real data dir; stub the service wrapper for temp fixtures."""
    monkeypatch.setattr(
        analytics,
        "_view3_page",
        lambda **kwargs: {"items": [], "total": 0, "overall": {}},
    )


def test_find_products_matches_prodgroup3_and_name(chat_analytics_data):
    assert analytics.find_products("what about PG1?") == [("PG1", "Product One")]
    assert analytics.find_products("Product Two status") == [("PG2", "Product Two")]
    assert analytics.find_products("nothing here") == []


def test_product_360_joins_revisions_and_cells(chat_analytics_data):
    result = analytics.get_product_360("What is the status of PG1?")
    assert result is not None
    assert "Product PG1 (Product One): 2 submission(s), 1 active, 1 superseded." in result.summary
    assert "Latest active ticket: sub-2" in result.summary
    assert "status=draft" in result.summary
    assert "implementation_stage: HVM" in result.summary
    assert "expected_completion_date: 01/10/2026" in result.summary
    assert "me@intel.com" in result.owners
    assert "ti_user" in result.owners
    routes = [item["route"] for item in result.citations]
    assert "/product-info?detail=sub-2" in routes
    assert result.followups


def test_product_360_unknown_product_returns_none(chat_analytics_data):
    assert analytics.get_product_360("nothing matches here") is None


def test_query_submissions_active_only_skips_superseded(chat_analytics_data):
    result = analytics.query_submissions()
    assert "PYPCS submissions matched: 3" in result.summary
    assert "sub-1" not in result.summary
    assert "sub-2" in result.summary


def test_query_submissions_status_filter(chat_analytics_data):
    result = analytics.query_submissions(status="draft")
    assert "PYPCS submissions matched: 1" in result.summary
    assert "sub-2" in result.summary


def test_query_submissions_module_filter(chat_analytics_data):
    result = analytics.query_submissions(module="LCBI")
    assert "PYPCS submissions matched: 1" in result.summary
    assert "sub-3" in result.summary


def test_query_action_items_by_module_and_nbr(chat_analytics_data):
    module_result = analytics.query_action_items(module="HDMx")
    assert "View 2 action items matched: 1" in module_result.summary
    assert "CMMS golden file update" in module_result.summary
    nbr_result = analytics.query_action_items(nbr="2")
    assert "Check probe card cleaning" in nbr_result.summary
    assert "STHI" in nbr_result.summary


def test_query_action_items_by_update_by(chat_analytics_data):
    result = analytics.query_action_items(update_by="Binh")
    assert "View 2 action items matched: 1" in result.summary
    assert "Check probe card cleaning" in result.summary


def test_query_solutions_by_module(chat_analytics_data):
    result = analytics.query_solutions(module="LCBI")
    assert "GL-MQR solutions matched: 1" in result.summary
    assert "Follow up with TP owner" in result.summary


def test_my_queue_requires_an_email(chat_analytics_data):
    result = analytics.get_my_work_queue(None)
    assert "no email address" in result.summary
    assert analytics.get_my_work_queue({"email": ""}).summary == result.summary


def test_my_queue_lists_pending_owned_modules(chat_analytics_data):
    result = analytics.get_my_work_queue({"email": "ME@intel.com"})
    assert "Your ME review queue (me@intel.com): 1 ticket(s)." in result.summary
    assert "sub-4" in result.summary
    assert "HDMx_Class" in result.summary
    assert any(item["route"].endswith("sub-4") for item in result.citations)


def test_my_queue_empty_for_other_email(chat_analytics_data):
    result = analytics.get_my_work_queue({"email": "nobody@intel.com"})
    assert "No waiting_me tickets" in result.summary


def test_real_data_headers_have_the_analytics_columns():
    """Schema-drift guard: the columns chat_analytics relies on exist in the real files."""
    from pathlib import Path

    data_dir = Path(__file__).resolve().parents[1] / "data"

    required = {
        "QualityMatrix/PYPCS_Submissions.csv": {
            "submission_id",
            "status",
            "selected_modules",
            "previous_id",
            "me_reviewed_modules",
            "prodgroup3",
            "product_name",
        },
        "View2/PYPCS_ActionItems.csv": {"nbr", "module", "actionable_item", "update_by"},
        "GL-MQR/Solution.csv": {"ID", "Module", "Solution"},
    }
    for relative, columns in required.items():
        path = data_dir / relative
        if not path.exists():
            pytest.skip(f"{relative} not present in this checkout")
        header = path.read_text(encoding="utf-8-sig").splitlines()[0]
        found = {name.strip() for name in header.split(",")}
        assert columns <= found, relative
