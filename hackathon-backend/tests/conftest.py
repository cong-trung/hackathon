import pytest

TEST_MAIL_DOMAINS = frozenset({"example.com", "intel.com"})


@pytest.fixture(autouse=True)
def _test_mail_settings(monkeypatch):
    """Log-only mail transport and test domains; tests needing other values override them."""
    import app.config as config
    import app.services.notification_service as notification_service

    for module in (config, notification_service):
        monkeypatch.setattr(module, "QUALITY_MATRIX_MAIL_TRANSPORT", "log")
    monkeypatch.setattr(config, "QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS", TEST_MAIL_DOMAINS)


@pytest.fixture()
def chat_data(tmp_path, monkeypatch):
    """Tiny chat data folder: two modules, one product, one submission."""
    import app.services.chat_analytics as chat_analytics

    def write(relative: str, content: str) -> None:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    write(
        "QualityMatrix/PYPCS_Submissions.csv",
        "submission_id,created_at,updated_at,submitted_by,role,selected_modules,"
        "product_name,prodgroup3,operation,answer_count,status,previous_id,"
        "me_reviewed_modules,me_review_notified_at\n"
        "sub-1,c1,u1,ti_user,TI,HDMx_Class|STHI,Product One,PG1,6248,5,draft,,,\n"
        "sub-9,c1,u1,other,TI,LCBI,Product Two,PG2,6249,2,final,,,\n",
    )
    write(
        "QualityMatrix/Settings/PYPCS_Modules.csv",
        "module_id,module_key,module_label,enabled_default,allowed_roles,"
        "sort_order,notes\n"
        "1,LCBI,LCBI,Y,TI,1,\n"
        "2,STHI,STHI,Y,TI,2,\n"
        "3,HDMx_Class,HDMx_Class,Y,TI,3,\n",
    )
    monkeypatch.setattr(chat_analytics, "DATA_DIR", tmp_path)
    chat_analytics.clear_cache()
    yield tmp_path
    chat_analytics.clear_cache()


@pytest.fixture()
def chat_analytics_data(tmp_path, monkeypatch):
    """Richer chat data folder for the analytics tests (2 products, revisions)."""
    import app.services.chat_analytics as chat_analytics

    def write(relative: str, content: str) -> None:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    write(
        "QualityMatrix/PYPCS_Submissions.csv",
        "submission_id,created_at,updated_at,submitted_by,role,selected_modules,"
        "product_name,prodgroup3,operation,answer_count,status,previous_id,"
        "me_reviewed_modules,me_review_notified_at\n"
        "sub-1,2026-01-01,2026-01-01,ti_user,TI,HDMx_Class|STHI,Product One,PG1,6248,5,draft,,,\n"
        "sub-2,2026-01-02,2026-01-03,ti_user,TI,HDMx_Class|STHI,Product One,PG1,6248,6,draft,sub-1,,\n"
        "sub-3,2026-01-04,2026-01-04,other,TI,LCBI,Product Two,PG2,6249,2,final,,,\n"
        "sub-4,2026-01-05,2026-01-05,ti_user,TI,HDMx_Class,Product Three,PG3,6248,2,waiting_me,,,\n",
    )
    write(
        "QualityMatrix/PYPCS_SubmissionCells.csv",
        "submission_id,question_id,module_key,role,answer,updated_at,updated_by\n"
        "sub-2,implementation_stage,HDMx_Class,TI,HVM,2026-01-03,ti_user\n"
        "sub-2,expected_completion_date,HDMx_Class,TI,01/10/2026,2026-01-03,ti_user\n"
        "sub-2,pdo_owner,HDMx_Class,ME,me@intel.com,2026-01-03,ti_user\n"
        "sub-4,pdo_owner,HDMx_Class,ME,me@intel.com,2026-01-05,ti_user\n",
    )
    write(
        "View2/PYPCS_ActionItems.csv",
        "nbr,event_id,module,ar_follow_up,actionable_item,reference,description,"
        "package,bare_die_lid,foveros,segment,xvi_tool_type,xvi_tool_comment,"
        "lts_ball,hdmx_ap_pan,update_by,scenario,updated_at\n"
        "1,11899213,HDMx,,CMMS golden file update,Audit 11899213,desc,All,All,All,"
        "All,,,All,All,Luan,scenario A,2026-10-01T02:05:35Z\n"
        "2,11899214,STHI,,Check probe card cleaning,Ref 2,desc,All,All,All,"
        "All,,,All,All,Binh,scenario B,2026-10-02T02:05:35Z\n",
    )
    write(
        "GL-MQR/Solution.csv",
        "ID,Module,Solution,Key Summary,Excursion Releated\n"
        "1,LCBI,Follow up with TP owner,Re-bin summary,\n"
        "2,STHI,Purge enable,Purge summary,\n",
    )
    write(
        "QualityMatrix/Settings/PYPCS_Modules.csv",
        "module_id,module_key,module_label,enabled_default,allowed_roles,"
        "sort_order,notes\n"
        "1,LCBI,LCBI,Y,TI,1,\n"
        "2,STHI,STHI,Y,TI,2,\n"
        "3,HDMx_Class,HDMx_Class,Y,TI,3,\n",
    )
    monkeypatch.setattr(chat_analytics, "DATA_DIR", tmp_path)
    chat_analytics.clear_cache()
    yield tmp_path
    chat_analytics.clear_cache()
