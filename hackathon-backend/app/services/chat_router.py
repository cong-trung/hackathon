"""Deterministic intent router for the SOPMOD chat assistant.

Rules only - no LLM call. Classifies a question into a named intent, extracts
sticky entities (product / module / #nbr, carried from the last three user
turns), and either answers boundary intents directly (mutation requests,
out-of-scope chat) or selects one deterministic analytics function to run
before the NYRA call.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.services import chat_analytics

logger = logging.getLogger(__name__)

MUTATION_RE = re.compile(
    r"\b(update|edit|delete|remove|approve|reject|submit|create|add|save|revise|"
    r"assign|upload|change|mark|lock|unlock|close|reopen)\b"
)
MUTATION_EXEMPT = ("change log", "changelog", "changes")

DOMAIN_HINTS = (
    "module",
    "submission",
    "pypcs",
    "action item",
    "action items",
    "view 2",
    "view2",
    "view 3",
    "view3",
    "solution",
    "pdo",
    "xrb",
    "excursion",
    "prodgroup",
    "product",
    "question",
    "ticket",
    "matrix",
    "review",
    "sopmod",
    "completion",
    "evidence",
    "status",
    "owner",
    "due",
    "waiting_me",
    "waiting me",
    "me review",
    "cho duyet",
    "hoan thanh",
    "quyet dinh",
    "hanh dong",
    "den han",
    "qua han",
    "lich su",
    "phien ban",
)

FOLLOWUP_RE = re.compile(r"\b(it|its|they|them|their|this|that|those|these|the same)\b")
COUNT_RE = re.compile(r"\b(how many|count|number of|total|group by|grouped by)\b")
ID_RE = re.compile(r"#\s*(\d+)")
GLOBAL_RESET_RE = re.compile(r"\b(all|overall|every|total|across all|global|tat ca)\b")

SUGGESTED_INTENTS = [
    "List the HDMx action items",
    "What is the View 3 completion?",
    "Which submissions are due soon?",
    "What is in my review queue?",
]

MUTATION_REPLY = (
    "SOPMOD is read-only: I can look things up but cannot edit, submit, approve, or delete data. "
    "Use the matching tab (Product Info, Actionable Items, or Quality Product Matrix) to make changes."
)
OUT_OF_SCOPE_REPLY = (
    "I can only help with Quality Matrix data: modules, solutions, PdO, PYPCS submissions, "
    "View 2 action items, View 3 decisions, and XRB cases."
)
ESCALATION_REPLY = (
    "I still do not have enough context to answer that. I can look up submissions, action items, "
    "View 3 completion, solutions, or XRB cases - pick one of the suggestions below."
)


@dataclass
class StickyEntities:
    """Entities resolved from the current message or the recent history."""

    prodgroup3: str | None = None
    product_name: str | None = None
    module: str | None = None
    action_nbr: str | None = None
    source: str = "none"  # current | history | none
    ambiguous_products: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class RoutePlan:
    intent: str = "open_retrieval"
    confidence: str = "medium"  # high | medium | low
    analytics: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    reply: str | None = None
    fallback_tier: str = "none"  # none | clarify | suggest_intents | resource_handoff | escalate
    followups: list[str] = field(default_factory=list)
    entities: StickyEntities = field(default_factory=StickyEntities)


def _fold(text: object) -> str:
    folded = unicodedata.normalize("NFKD", str(text or "").casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return folded.replace("đ", "d")


def _is_followup(message: str, history: list[dict[str, str]] | None) -> bool:
    if not history:
        return False
    return bool(FOLLOWUP_RE.search(_fold(message)))


def _previous_was_clarify(history: list[dict[str, str]] | None) -> bool:
    """True when the last assistant turn was a question (clarify question)."""
    for item in reversed(history or []):
        if not isinstance(item, dict):
            continue
        if str(item.get("role", "")).casefold() != "assistant":
            continue
        return str(item.get("content", "")).strip().endswith("?")
    return False


def _first_module(message: str) -> str | None:
    terms = chat_analytics.module_terms(message)
    return terms[0] if terms else None


def _is_mutation(text: str) -> bool:
    if any(exempt in text for exempt in MUTATION_EXEMPT):
        return False
    return bool(MUTATION_RE.search(text))


def _recent_user_turns(
    history: list[dict[str, str]] | None, limit: int = 3
) -> list[str]:
    turns: list[str] = []
    for item in reversed(history or []):
        if not isinstance(item, dict):
            continue
        if str(item.get("role", "")).casefold() != "user":
            continue
        turns.append(str(item.get("content", "")))
        if len(turns) >= limit:
            break
    return turns


def _history_product(
    history: list[dict[str, str]] | None,
) -> tuple[str | None, str | None]:
    for content in _recent_user_turns(history):
        products = chat_analytics.find_products(content)
        if products:
            return products[0]
    return None, None


def extract_sticky_entities(
    message: str, history: list[dict[str, str]] | None = None
) -> StickyEntities:
    """Resolve the active product/module/#nbr: current turn first, else last 3 user turns."""
    text = _fold(message)
    entities = StickyEntities()
    products = chat_analytics.find_products(message)
    modules = chat_analytics.module_terms(message)
    id_match = ID_RE.search(message)

    if products:
        entities.prodgroup3, entities.product_name = products[0]
        entities.source = "current"
        if len(products) > 1:
            entities.ambiguous_products = list(products[:5])
    if modules:
        entities.module = modules[0]
    if id_match:
        entities.action_nbr = id_match.group(1)

    if entities.prodgroup3 is None and entities.module is None and entities.action_nbr is None:
        # Fleet questions ("across all products") must not inherit a prior product.
        if not (GLOBAL_RESET_RE.search(text) and not FOLLOWUP_RE.search(text)):
            for content in _recent_user_turns(history):
                prev_products = chat_analytics.find_products(content)
                prev_modules = chat_analytics.module_terms(content)
                prev_id = ID_RE.search(content)
                if prev_products:
                    entities.prodgroup3, entities.product_name = prev_products[0]
                    entities.source = "history"
                    break
                if prev_modules:
                    entities.module = prev_modules[0]
                    entities.source = "history"
                    break
                if prev_id:
                    entities.action_nbr = prev_id.group(1)
                    entities.source = "history"
                    break
    elif (
        entities.prodgroup3 is None
        and FOLLOWUP_RE.search(text)
        and not GLOBAL_RESET_RE.search(text)
    ):
        # "its STHI status" -> inherit the product from history.
        inherited_pg, inherited_name = _history_product(history)
        if inherited_pg:
            entities.prodgroup3 = inherited_pg
            entities.product_name = inherited_name
            if entities.source == "none":
                entities.source = "history"
    return entities


def _classify(
    message: str,
    history: list[dict[str, str]] | None,
    user: dict[str, Any] | None,
    entities: StickyEntities,
) -> RoutePlan:
    text = _fold(message)
    products = chat_analytics.find_products(message)
    followup = _is_followup(message, history)
    pg = entities.prodgroup3

    if _is_mutation(text):
        return RoutePlan(
            intent="mutation_redirect",
            confidence="high",
            reply=MUTATION_REPLY,
            fallback_tier="resource_handoff",
            followups=list(SUGGESTED_INTENTS),
        )

    has_domain_hint = (
        bool(products)
        or bool(entities.module)
        or any(hint in text for hint in DOMAIN_HINTS)
    )
    if not followup and not has_domain_hint:
        return RoutePlan(
            intent="out_of_scope",
            confidence="high",
            reply=OUT_OF_SCOPE_REPLY,
            fallback_tier="suggest_intents",
            followups=list(SUGGESTED_INTENTS),
        )

    if re.search(
        r"\b(my queue|my work|assigned to me|my review|my tasks|awaiting my review|for me to review)\b",
        text,
    ):
        return RoutePlan(
            intent="my_queue", confidence="high", analytics="get_my_work_queue"
        )

    if re.search(
        r"\b(waiting_me|waiting me|me review|pending review|awaiting review|"
        r"review pending|reviews? pending|cho duyet)\b",
        text,
    ):
        params: dict[str, Any] = {"status": "waiting_me"}
        if pg:
            params["prodgroup3"] = pg
        return RoutePlan(
            intent="me_review_queue",
            confidence="high",
            analytics="query_submissions",
            params=params,
        )

    if re.search(
        r"\b(due|overdue|deadline|expected completion|due soon|this week|den han|qua han)\b",
        text,
    ):
        return RoutePlan(
            intent="due_timeline", confidence="high", analytics="query_due_submissions"
        )

    if re.search(
        r"\b(view 3|view3|completion|no go|nogo|decision state|product action|"
        r"hoan thanh|quyet dinh)\b",
        text,
    ):
        params = {"module_group": entities.module or _first_module(message)}
        if pg:
            params["prodgroup3"] = pg
        return RoutePlan(
            intent="view3_completion",
            confidence="high",
            analytics="query_view3_matrix",
            params=params,
        )

    if "xrb" in text or "excursion" in text:
        return RoutePlan(
            intent="xrb_analytics",
            confidence="high",
            analytics="query_xrb",
            params={"module": _first_module(message)},
        )

    id_match = ID_RE.search(message)
    if id_match:
        if "action" in text or "view 2" in text:
            return RoutePlan(
                intent="record_lookup",
                confidence="high",
                analytics="query_action_items",
                params={"nbr": id_match.group(1)},
            )
        return RoutePlan(intent="record_lookup", confidence="medium")

    module = _first_module(message)

    if entities.ambiguous_products:
        return RoutePlan(
            intent="product_360",
            confidence="medium",
            analytics="get_product_360",
            params={"query": message},
            followups=[
                f"What is the status of {option}?"
                for option, _ in entities.ambiguous_products[:3]
            ],
        )

    if products and not COUNT_RE.search(text):
        return RoutePlan(
            intent="product_360",
            confidence="high",
            analytics="get_product_360",
            params={"query": message},
        )

    if COUNT_RE.search(text):
        if "action" in text or "view 2" in text:
            params = {"module": module}
            if pg:
                params["prodgroup3"] = pg
            return RoutePlan(
                intent="count_group",
                confidence="high",
                analytics="query_action_items",
                params=params,
            )
        if "solution" in text:
            return RoutePlan(
                intent="count_group",
                confidence="high",
                analytics="query_solutions",
                params={"module": module},
            )
        if "submission" in text or "pypcs" in text or "ticket" in text:
            params = {"module": module}
            if pg:
                params["prodgroup3"] = pg
            return RoutePlan(
                intent="count_group",
                confidence="high",
                analytics="query_submissions",
                params=params,
            )
        return RoutePlan(
            intent="count_group",
            confidence="medium",
            analytics="query_action_items",
            params={"module": module},
        )

    if ("action item" in text or "view 2" in text) and module:
        params = {"module": module}
        if pg:
            params["prodgroup3"] = pg
        return RoutePlan(
            intent="record_lookup",
            confidence="medium",
            analytics="query_action_items",
            params=params,
        )

    if "solution" in text and module:
        return RoutePlan(
            intent="record_lookup",
            confidence="medium",
            analytics="query_solutions",
            params={"module": module},
        )

    # Sticky follow-up: no explicit intent keyword, but a product is active.
    if pg and entities.source == "history" and followup:
        return RoutePlan(
            intent="product_360",
            confidence="medium",
            analytics="get_product_360",
            params={"query": pg},
        )

    plan = RoutePlan(intent="open_retrieval", confidence="medium")

    # 1-round loop breaker: a clarify question that did not resolve the intent
    # is not repeated - fall back to suggested intents instead.
    if plan.intent == "open_retrieval" and _previous_was_clarify(history):
        return RoutePlan(
            intent="fallback",
            confidence="medium",
            reply=ESCALATION_REPLY,
            fallback_tier="escalate",
            followups=list(SUGGESTED_INTENTS),
        )

    return plan


def route_question(
    message: str,
    history: list[dict[str, str]] | None = None,
    user: dict[str, Any] | None = None,
) -> RoutePlan:
    """Classify the message into a named intent and pick a deterministic action."""
    entities = extract_sticky_entities(message, history)
    plan = _classify(message, history, user, entities)
    plan.entities = entities
    return plan


def execute_plan(
    plan: RoutePlan, user: dict[str, Any] | None = None
) -> chat_analytics.AnalyticsResult | None:
    """Run the analytics function picked by the router (never raises)."""
    if not plan.analytics:
        return None
    if plan.analytics == "get_my_work_queue":
        try:
            return chat_analytics.get_my_work_queue(user)
        except Exception:
            logger.warning("chat analytics get_my_work_queue failed", exc_info=True)
            return None
    func = getattr(chat_analytics, plan.analytics, None)
    if func is None:
        return None
    try:
        return func(**plan.params)
    except Exception:
        logger.warning("chat analytics %s failed", plan.analytics, exc_info=True)
        return None
