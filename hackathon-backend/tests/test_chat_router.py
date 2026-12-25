"""Tests for the deterministic chat intent router (no LLM calls)."""

from app.services.chat_router import route_question


def test_mutation_request_is_redirected_without_llm(chat_data):
    plan = route_question("Please delete submission sub-1")
    assert plan.intent == "mutation_redirect"
    assert plan.reply
    assert plan.fallback_tier == "resource_handoff"
    assert plan.analytics is None


def test_mutation_words_inside_questions_do_not_redirect(chat_data):
    plan = route_question("How many action items were updated by Luan?")
    assert plan.intent != "mutation_redirect"


def test_out_of_scope_first_turn(chat_data):
    plan = route_question("tell me a joke")
    assert plan.intent == "out_of_scope"
    assert plan.reply
    assert plan.fallback_tier == "suggest_intents"


def test_follow_up_is_not_out_of_scope(chat_data):
    history = [{"role": "user", "content": "show PG1"}]
    plan = route_question("what about it?", history=history)
    assert plan.intent != "out_of_scope"


def test_loop_breaker_escalates_after_a_clarify_question(chat_data):
    history = [
        {"role": "user", "content": "show something"},
        {"role": "assistant", "content": "Which product do you mean?"},
    ]
    plan = route_question("what about that?", history=history)
    assert plan.fallback_tier == "escalate"
    assert plan.reply
    assert plan.intent == "fallback"


def test_my_queue_intent(chat_data):
    plan = route_question("What is in my review queue?")
    assert plan.intent == "my_queue"
    assert plan.analytics == "get_my_work_queue"


def test_me_review_queue_intent(chat_data):
    plan = route_question("Which submissions are waiting for ME review?")
    assert plan.intent == "me_review_queue"
    assert plan.analytics == "query_submissions"
    assert plan.params == {"status": "waiting_me"}


def test_due_timeline_intent(chat_data):
    plan = route_question("Which tickets are due soon?")
    assert plan.intent == "due_timeline"
    assert plan.analytics == "query_due_submissions"


def test_view3_completion_intent(chat_data):
    plan = route_question("What is the View 3 completion?")
    assert plan.intent == "view3_completion"
    assert plan.analytics == "query_view3_matrix"


def test_xrb_intent_carries_module(chat_data):
    plan = route_question("Show XRB cases for HDMx")
    assert plan.intent == "xrb_analytics"
    assert plan.analytics == "query_xrb"
    assert plan.params["module"] == "HDMx"


def test_product_360_intent_when_a_product_is_named(chat_data):
    plan = route_question("What is the status of Product One?")
    assert plan.intent == "product_360"
    assert plan.analytics == "get_product_360"


def test_count_group_intent(chat_data):
    plan = route_question("How many action items are there?")
    assert plan.intent == "count_group"
    assert plan.analytics == "query_action_items"


def test_short_id_lookup(chat_data):
    plan = route_question("What is action item #16?")
    assert plan.intent == "record_lookup"
    assert plan.analytics == "query_action_items"
    assert plan.params == {"nbr": "16"}


def test_module_named_action_items_use_analytics(chat_data):
    plan = route_question("List the HDMx action items")
    assert plan.analytics == "query_action_items"
    assert plan.params == {"module": "HDMx"}


def test_open_retrieval_for_generic_domain_question(chat_data):
    plan = route_question("Tell me about the quality matrix process")
    assert plan.intent == "open_retrieval"
    assert plan.analytics is None


STICKY_HISTORY = [
    {"role": "user", "content": "What is the status of Product One?"},
    {"role": "assistant", "content": "Product One has one active submission."},
]


def test_sticky_followup_scopes_view3_to_product(chat_data):
    plan = route_question("What about its View 3 status?", STICKY_HISTORY)
    assert plan.intent == "view3_completion"
    assert plan.params.get("prodgroup3") == "PG1"
    assert plan.entities.source == "history"


def test_sticky_followup_who_owns_it(chat_data):
    plan = route_question("who owns it?", STICKY_HISTORY)
    assert plan.intent == "product_360"
    assert plan.params == {"query": "PG1"}


def test_sticky_pivot_to_new_product(chat_data):
    plan = route_question("What about Product Two?", STICKY_HISTORY)
    assert plan.entities.prodgroup3 == "PG2"
    assert plan.entities.source == "current"


def test_global_reset_clears_sticky_product(chat_data):
    plan = route_question("Show the View 3 completion for all products", STICKY_HISTORY)
    assert plan.entities.prodgroup3 is None
    assert "prodgroup3" not in plan.params


def test_module_followup_inherits_product(chat_data):
    plan = route_question("What about its STHI status?", STICKY_HISTORY)
    assert plan.entities.module == "STHI"
    assert plan.entities.prodgroup3 == "PG1"


def test_ambiguous_products_offer_disambiguation(chat_data):
    plan = route_question("Compare Product One and Product Two")
    assert plan.intent == "product_360"
    assert len(plan.followups) >= 2
