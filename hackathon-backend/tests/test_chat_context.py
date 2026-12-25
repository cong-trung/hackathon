"""Tests for the cached chat data snapshot."""

import pytest

import app.services.chat_context as context
from app.io import csv_excel


@pytest.fixture(autouse=True)
def _reset_snapshot_state():
    context._light.update({"text": "", "fingerprint": None})
    context._xrb.update({"text": "", "at": 0.0, "building": False, "missing": False})
    yield
    context._light.update({"text": "", "fingerprint": None})
    context._xrb.update({"text": "", "at": 0.0, "building": False, "missing": False})


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    def write(relative: str, content: str) -> None:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    monkeypatch.setattr(context, "DATA_DIR", tmp_path)
    monkeypatch.setattr(csv_excel, "DATA_DIR", tmp_path)
    return write


def test_snapshot_rebuilds_when_file_changes(data_dir):
    header = (
        "module_id,module_key,module_label,enabled_default,allowed_roles,"
        "sort_order,notes\n"
    )
    data_dir(
        "QualityMatrix/Settings/PYPCS_Modules.csv",
        header + "1,STHI,STHI,Y,TI,1,\n",
    )
    assert "PYPCS modules: STHI." in context.get_data_snapshot()

    data_dir(
        "QualityMatrix/Settings/PYPCS_Modules.csv",
        header + "1,STHI,STHI,Y,TI,1,\n2,LCBI,LCBI,Y,TI,2,\n",
    )
    assert "PYPCS modules: STHI, LCBI." in context.get_data_snapshot()


def test_view3_summary_normalizes_statuses(data_dir):
    data_dir(
        "View3/PYPCS_ProductActionDecisions.csv",
        "product_key,module_group,action_nbr,status,decision_state,comment,"
        "updated_by,updated_at,product_name,prodgroup3,event_id,actionable_item\n"
        "p1,HDMx,1,Y,final,,admin,d1,Product One,P1,,\n"
        "p1,HDMx,2,N,final,,admin,d1,Product One,P1,,\n"
        "p2,STHI,1,,draft,,admin,d1,Product Two,P2,,\n"
        "p2,STHI,2,N-Reviewed,final,,admin,d1,Product Two,P2,,\n"
        "p1,HDMx,3,NA,final,,admin,d1,Product One,P1,,\n",
    )
    snapshot = context.get_data_snapshot()
    assert "View 3 product action decisions: 5 rows, 2 distinct products" in snapshot
    assert "Yes=1, Pending=2, NoGo=1, NA=1" in snapshot
    assert "draft: 1" in snapshot


def test_submission_summary_counts_superseded(data_dir):
    data_dir(
        "QualityMatrix/PYPCS_Submissions.csv",
        "submission_id,created_at,updated_at,submitted_by,role,selected_modules,"
        "product_name,prodgroup3,operation,answer_count,status,previous_id,"
        "me_reviewed_modules,me_review_notified_at\n"
        "sub-1,d1,d2,ti,TI,STHI,Product One,P1,6248,3,final,,,\n"
        "sub-2,d1,d3,ti,TI,STHI,Product One,P1,6248,3,final,sub-1,,\n",
    )
    snapshot = context.get_data_snapshot()
    assert "PYPCS submissions: 2 rows (1 active, 1 superseded)" in snapshot


def test_xrb_summary_lists_latest_five_by_create_date(data_dir):
    rows = [
        ("CASE-03", "2026-01-03"),
        ("CASE-01", "2026-01-01"),
        ("CASE-06", "2026-01-06"),
        ("CASE-02", "2026-01-02"),
        ("CASE-05", "2026-01-05"),
        ("CASE-04", "2026-01-04"),
    ]
    body = "".join(
        f"{case_id},Title {case_id},Closed,Process,STHI,{created},Owner,Module,fix,desc\n"
        for case_id, created in rows
    )
    data_dir(
        "XRB.csv",
        "excursion_id,excursion_title,excursion_status,excursion_type,"
        "module_detected,create_date,problem_owner_name,responsible_func_area,"
        "root_cause_fix_summary,problem_desc\n" + body,
    )
    summary = context._build_xrb_summary()
    assert "Latest 5 cases" in summary
    assert "CASE-01" not in summary
    positions = [summary.index(case_id) for case_id in ("CASE-06", "CASE-05", "CASE-04", "CASE-03", "CASE-02")]
    assert positions == sorted(positions)
