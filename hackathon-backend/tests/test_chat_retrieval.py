"""Tests for targeted chat retrieval over the app data files."""

import pytest

import app.services.chat_retrieval as retrieval


@pytest.fixture(autouse=True)
def _reset_retrieval_state():
    retrieval.clear_cache()
    yield
    retrieval.clear_cache()


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    def write(relative: str, content: str) -> None:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    write(
        "QualityMatrix/PYPCS_Submissions.csv",
        "submission_id,created_at,updated_at,submitted_by,role,selected_modules,"
        "product_name,prodgroup3,operation,answer_count,status\n"
        "sub-1,d1,d2,tester,TI,STHI,DG2-128,DG128,7460,2,draft\n"
        "sub-2,d1,d2,tester,TI,LCBI,OtherProduct,OTHER,7461,1,draft\n",
    )
    write(
        "QualityMatrix/PYPCS_SubmissionCells.csv",
        "submission_id,question_id,module_key,role,answer,updated_at,updated_by\n"
        "sub-1,product_name,,TI,DG2-128,2026-10-01T00:00:00Z,tester\n"
        "sub-1,status_check,STHI,TI,pass,2026-10-01T00:00:00Z,tester\n",
    )
    write(
        "QualityMatrix/Settings/PYPCS_Modules.csv",
        "module_id,module_key,module_label,enabled_default,allowed_roles,sort_order,notes\n"
        "1,LCBI,LCBI,Y,TI,1,\n"
        "2,STHI,STHI,Y,TI,2,\n",
    )
    write(
        "QualityMatrix/Settings/PYPCS_Questions.csv",
        "question_id,source_prefix,header,display_label,description,role,field_type,"
        "required_default,sort_order,options,dependency_rule,notes\n"
        "product_name,0,Product Name,Product Name,,TI,text,Y,1,,,\n"
        "status_check,0,Status Check,Status Check,,TI,text,N,2,,,\n",
    )
    write(
        "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv",
        "question_id,module_id,module_key,required,visible_default,source_rule,notes\n"
        "product_name,1,LCBI,Y,Y,0 common,\n"
        "status_check,2,STHI,Y,Y,0 common,\n",
    )
    write(
        "View2/PYPCS_ActionItems.csv",
        "nbr,event_id,module,ar_follow_up,actionable_item,reference,description,"
        "package,bare_die_lid,foveros,segment,xvi_tool_type,xvi_tool_comment,"
        "lts_ball,hdmx_ap_pan,update_by,scenario,updated_at\n"
        "1,11899213,HDMx,,CMMS golden file require to be updated during NPI.,"
        "Audit 11899213,CMMS Golden file need to be tracked,All,All,All,All,"
        "Multiple,,All,All,Luan,scenario A,2026-10-01T02:05:35Z\n"
        "2,12172696,HDMx,,Optimize Deactuate Work Flow with function check V3 valve.,"
        "DRB 12172696,Deactuate workflow,All,All,All,All,,All,All,"
        "An,scenario B,2026-10-02T02:05:35Z\n"
        "3,11899214,STHI,,Check probe card cleaning for STHI,Ref 3,"
        "Probe card cleaning description,All,All,All,All,,,All,All,"
        "Binh,scenario C,2026-10-03T02:05:35Z\n"
        "4,11899215,LCBI,,Kiểm tra nhiệt độ khuôn,Ref 4,Mô tả,"
        "All,All,All,All,,,All,All,Chi,scenario D,2026-10-04T02:05:35Z\n",
    )
    write(
        "GL-MQR/Solution.csv",
        "ID,Module,Solution,Key Summary,Excursion Releated\n"
        "1,LCBI,Follow up with TP owner to release new TP version to re-bin 9982,"
        "Re-bin summary,\n"
        "2,STHI,Purge enable,Purge summary,\n",
    )
    write(
        "PdO/ProductSolutionMatrix_LCBI.csv",
        "PdID,SolutionID,Status,Note\n"
        "ADLN081/ ASL,1,N-reviewed,\n",
    )
    write("PdO/ProductSolutionMatrix_STHI.csv", "PdID,SolutionID,Status,Note\n")
    write(
        "TI/ProductBasisInfo_STHI.csv",
        "Product (Die code name),ProdGroup3,Module,Package,Product segment\n"
        "DG2-128 Delivery,DG128,7560,FCBGA,FVS\n",
    )
    write(
        "TI/ProductBasisInfo_LCBI.csv",
        "Product,ProdGroup3,Module,Package,Product segment\n"
        "OtherProduct,OTHER,9000,FCBGA,LCC\n",
    )
    monkeypatch.setattr(retrieval, "DATA_DIR", tmp_path)
    return tmp_path


def test_submission_lookup_returns_row_and_answers(data_dir):
    out = retrieval.get_relevant_data(
        "What is the status of the submission for product DG2-128?"
    )
    assert "DG2-128" in out
    assert "sub-1" in out
    assert "status=draft" in out
    assert "Product Name" in out


def test_action_items_by_update_by(data_dir):
    out = retrieval.get_relevant_data(
        "List all action items updated by Luan with their descriptions."
    )
    assert "Luan" in out
    assert "CMMS golden file" in out


def test_solution_query_joins_pdo_rows(data_dir):
    out = retrieval.get_relevant_data(
        "Tell me about the LCBI solution to re-bin 9982."
    )
    assert "re-bin 9982" in out
    assert "ADLN081" in out


def test_questions_for_module(data_dir):
    out = retrieval.get_relevant_data("What questions does LCBI have?")
    assert "Product Name" in out
    assert "Questions visible" in out


def test_solution_module_fallback_lists_ids(data_dir):
    out = retrieval.get_relevant_data("Show me the LCBI solutions.")
    assert "ID=1" in out
    assert "re-bin 9982" in out


def test_module_terms_do_not_flood_matches(data_dir):
    out = retrieval.get_relevant_data("What questions does LCBI have?")
    assert "submissions matched" not in out


def test_unrelated_message_returns_empty(data_dir):
    assert retrieval.get_relevant_data("hello there friend") == ""


def test_xrb_missing_file_note(data_dir):
    out = retrieval.get_relevant_data("What is the status of XRB case XRB-123?")
    assert "XRB.csv was not found" in out


def test_xrb_index_build(data_dir):
    path = data_dir / "XRB.csv"
    path.write_text(
        "excursion_id,excursion_title,excursion_status,excursion_type,"
        "module_detected,create_date,problem_owner_name,responsible_func_area,"
        "root_cause_fix_summary,problem_desc\n"
        "XRB-1,Leak issue,Closed,Process,STHI,2026-01-02,Anh,Module,"
        "fix valve,desc\n",
        encoding="utf-8",
    )
    rows = retrieval._build_xrb_index()
    assert len(rows) == 1
    assert rows[0]["excursion_id"] == "XRB-1"
    assert "leak" in rows[0]["_search"]


def test_tokens_keep_vietnamese_words_and_drop_diacritics():
    tokens = retrieval._tokens("hành động")
    assert "hanh" in tokens
    assert "dong" in tokens
    assert "nh" not in tokens


def test_vietnamese_query_matches_folded_row(data_dir):
    out = retrieval.get_relevant_data("kiểm tra nhiệt độ khuôn")
    assert "Kiểm tra nhiệt độ" in out


def test_short_id_matches_action_item_nbr(data_dir):
    out = retrieval.get_relevant_data("Show action item #1")
    assert "CMMS golden file" in out
    assert "Check probe card cleaning" not in out


def test_module_term_with_content_token_does_not_flood_other_sections(data_dir):
    out = retrieval.get_relevant_data("Show me the LCBI solutions.")
    assert "GL-MQR solutions matched" in out
    assert "submissions matched" not in out


def test_module_only_question_returns_module_action_items(data_dir):
    out = retrieval.get_relevant_data("List STHI action items")
    assert "Check probe card cleaning" in out
    assert "CMMS golden file" not in out


def test_follow_up_carries_entities_from_history(data_dir):
    history = [
        {
            "role": "user",
            "content": "What is the status of the submission for product DG2-128?",
        },
        {"role": "assistant", "content": "sub-1 is a draft."},
    ]
    out = retrieval.get_relevant_data("who owns it?", history=history)
    assert "DG2-128" in out
    assert retrieval.get_relevant_data("who owns it?") == ""


def test_module_group_matches_child_module_term():
    assert retrieval._matches_modules("HDMx", ["hdmx_class"])
    assert retrieval._matches_modules("HDMx_Class", ["hdmx"])
    assert not retrieval._matches_modules("STHI", ["lcbi"])


def test_xrb_hint_words_trigger_retrieval():
    assert retrieval._wants_xrb("what is the root cause of the latest case")
    assert not retrieval._wants_xrb("summarize the action items")


def test_synonym_expansion_adds_alias_terms():
    import app.services.chat_bm25 as chat_bm25

    terms = dict(chat_bm25.expand_query(["nogo"], "nogo"))
    assert terms["nogo"] == 1.0
    assert abs(terms["n-reviewed"] - 0.55) < 1e-9


def test_bm25_synonym_hit_ranks_n_reviewed():
    import app.services.chat_bm25 as chat_bm25
    from app.services.chat_bm25 import BM25Index, IndexedDoc

    docs = [
        IndexedDoc("d1", "s", "f", {}, {"text": "Status N-Reviewed"}, {}),
        IndexedDoc("d2", "s", "f", {}, {"text": "Status Yes"}, {}),
    ]
    index = BM25Index().build(docs, {"text": 1.0})
    ranked = index.search(chat_bm25.expand_query(["nogo"], "nogo"))
    assert ranked and ranked[0][1].doc_id == "d1"


def test_record_cards_have_source_and_id(data_dir):
    out = retrieval.get_relevant_data(
        "What is the status of the submission for product DG2-128?"
    )
    assert "[source: QualityMatrix/PYPCS_Submissions.csv | id: sub-1]" in out
    actions = retrieval.get_relevant_data("List all action items updated by Luan")
    assert "[source: View2/PYPCS_ActionItems.csv | id: 1]" in actions


def test_retrieval_bundle_emits_citations(data_dir):
    bundle = retrieval.retrieve_relevant_data(
        "What is the status of the submission for product DG2-128?"
    )
    assert bundle.text
    assert any(
        item["source"] == "PYPCS_Submissions" and item["route"].endswith("sub-1")
        for item in bundle.citations
    )


def test_cache_invalidates_when_file_changes(data_dir):
    first = retrieval.get_relevant_data("status of DG2-128")
    assert "status=draft" in first
    path = data_dir / "QualityMatrix" / "PYPCS_Submissions.csv"
    text = path.read_text(encoding="utf-8").replace(",draft\n", ",final\n")
    path.write_text(
        text + "sub-3,d1,d2,tester,TI,STHI,DG2-128,DG128,7460,0,final\n",
        encoding="utf-8",
    )
    second = retrieval.get_relevant_data("status of DG2-128")
    assert "status=final" in second


def test_sticky_entity_injected_into_retrieval(data_dir):
    from app.services.chat_router import StickyEntities

    sticky = StickyEntities(prodgroup3="DG2-128", source="history")
    bundle = retrieval.retrieve_relevant_data("what about it", history=None, sticky=sticky)
    assert "DG2-128" in bundle.text


def test_superseded_submission_downranked(tmp_path, monkeypatch):
    (tmp_path / "QualityMatrix").mkdir(parents=True)
    (tmp_path / "QualityMatrix" / "PYPCS_Submissions.csv").write_text(
        "submission_id,created_at,updated_at,submitted_by,role,selected_modules,"
        "product_name,prodgroup3,operation,answer_count,status,previous_id,"
        "me_reviewed_modules,me_review_notified_at\n"
        "sup-1,2026-01-01,2026-01-01,ti,TI,STHI,Super Product,SPROD,6248,1,draft,,,\n"
        "sup-2,2026-01-02,2026-01-02,ti,TI,STHI,Super Product,SPROD,6248,2,draft,sup-1,,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(retrieval, "DATA_DIR", tmp_path)
    retrieval.clear_cache()
    out = retrieval.get_relevant_data("status of submission for Super Product")
    assert "sup-2" in out
    assert "sup-1" not in out

    history_out = retrieval.get_relevant_data("show the revision history for Super Product")
    assert "sup-1" in history_out
    assert "SUPERSEDED" in history_out
