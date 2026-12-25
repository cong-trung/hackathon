"""Golden routing cases for the conversational flow (no LLM calls)."""

import pytest

from app.services.chat_router import route_question

# (message, expected intent, expected analytics, expected fallback tier)
GOLDEN_CASES = [
    # boundary intents (zero NYRA calls)
    ("Please delete submission sub-1", "mutation_redirect", None, "resource_handoff"),
    ("tell me a joke", "out_of_scope", None, "suggest_intents"),
    # analytical intents
    ("What is in my review queue?", "my_queue", "get_my_work_queue", "none"),
    ("Which submissions are waiting for ME review?", "me_review_queue", "query_submissions", "none"),
    ("Show submissions waiting for me review for Product One", "me_review_queue", "query_submissions", "none"),
    ("Are there any overdue submissions?", "due_timeline", "query_due_submissions", "none"),
    ("Do we have any due submissions this week?", "due_timeline", "query_due_submissions", "none"),
    ("What is the View 3 completion?", "view3_completion", "query_view3_matrix", "none"),
    ("what's the view3 completion?", "view3_completion", "query_view3_matrix", "none"),
    ("Show me the View 3 completion for HDMx", "view3_completion", "query_view3_matrix", "none"),
    ("How many View 3 rows are there?", "view3_completion", "query_view3_matrix", "none"),
    ("Show XRB cases for HDMx", "xrb_analytics", "query_xrb", "none"),
    ("Which XRB cases are open?", "xrb_analytics", "query_xrb", "none"),
    ("What is the status of Product One?", "product_360", "get_product_360", "none"),
    ("what about Product Two?", "product_360", "get_product_360", "none"),
    ("How many action items are there?", "count_group", "query_action_items", "none"),
    ("How many submissions are there?", "count_group", "query_submissions", "none"),
    ("How many STHI submissions are there?", "count_group", "query_submissions", "none"),
    ("How many LCBI solutions exist?", "count_group", "query_solutions", "none"),
    ("What is action item #16?", "record_lookup", "query_action_items", "none"),
    ("List the HDMx action items", "record_lookup", "query_action_items", "none"),
    ("List all HDMx action items", "record_lookup", "query_action_items", "none"),
    ("Which action items are for STHI?", "record_lookup", "query_action_items", "none"),
    ("Show me the LCBI solutions", "record_lookup", "query_solutions", "none"),
    ("Tell me about the quality matrix process", "open_retrieval", None, "none"),
    # Vietnamese phrasing (diacritic-free and accented)
    ("Nhung submission nao dang cho duyet?", "me_review_queue", "query_submissions", "none"),
    ("Những submission nào đang chờ duyệt?", "me_review_queue", "query_submissions", "none"),
    ("Tinh trang hoan thanh View 3?", "view3_completion", "query_view3_matrix", "none"),
    ("Don nao den han?", "due_timeline", "query_due_submissions", "none"),
    ("Don nao qua han?", "due_timeline", "query_due_submissions", "none"),
]

STICKY_HISTORY = [
    {"role": "user", "content": "What is the status of Product One?"},
    {"role": "assistant", "content": "Product One has one active submission."},
]

# Sticky-entity follow-ups: (message, intent, analytics)
STICKY_CASES = [
    ("What about its View 3 status?", "view3_completion", "query_view3_matrix"),
    ("who owns it?", "product_360", "get_product_360"),
    ("what is its status?", "product_360", "get_product_360"),
]


@pytest.mark.parametrize("message, intent, analytics, fallback_tier", GOLDEN_CASES)
def test_golden_routes(chat_data, message, intent, analytics, fallback_tier):
    plan = route_question(message)
    assert plan.intent == intent
    assert plan.analytics == analytics
    assert plan.fallback_tier == fallback_tier


@pytest.mark.parametrize("message, intent, analytics", STICKY_CASES)
def test_golden_sticky_followups(chat_data, message, intent, analytics):
    plan = route_question(message, STICKY_HISTORY)
    assert plan.intent == intent
    assert plan.analytics == analytics
    assert plan.entities.prodgroup3 == "PG1"
    assert plan.entities.source == "history"


def test_golden_boundary_replies_never_call_the_llm(chat_data):
    for message in ("delete submission sub-1", "hi there"):
        plan = route_question(message)
        assert plan.reply, message
        assert plan.analytics is None
