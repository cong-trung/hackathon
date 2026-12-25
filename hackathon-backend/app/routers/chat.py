"""AI chat endpoints backed by the NYRA gateway.

The request flow is: deterministic intent router (no LLM) -> optional exact
analytics (COMPUTED RESULTS) -> NYRA call with snapshot + retrieved rows ->
response with deterministic citations, follow-ups and handoff metadata.
"""

import importlib.util
import logging
import os
import time
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_optional_user
from app.models.chat import (
    AIChatRequest,
    AIChatResponse,
    ChatCitation,
    ChatHandoff,
)
from app.services.chat_context import get_data_snapshot
from app.services.chat_retrieval import retrieve_relevant_data
from app.services.chat_router import RoutePlan, execute_plan, route_question
from app.services.chat_service import (
    NYRA_CHAT_MODEL,
    build_system_prompt,
    get_nyra_client,
)
from app.services.chat_telemetry import log_turn

router = APIRouter()
logger = logging.getLogger(__name__)


def _log_turn(
    plan: RoutePlan,
    user: dict | None,
    started: float,
    *,
    nyra_called: bool,
    status: str,
    citation_count: int = 0,
) -> None:
    log_turn(
        {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "user_role": (user or {}).get("role") or "anonymous",
            "intent": plan.intent,
            "confidence": plan.confidence,
            "fallback_tier": plan.fallback_tier,
            "sticky_source": plan.entities.source,
            "nyra_called": nyra_called,
            "citation_count": citation_count,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "status": status,
        }
    )


def _canonical_source(source: str) -> str:
    value = str(source or "").strip().casefold()
    if "pypcs_submissions" in value:
        return "pypcs_submissions"
    if "pypcs_actionitems" in value:
        return "view2_action_items"
    if value.startswith("view3"):
        return "view3"
    if "solution" in value and "productsolutionmatrix" not in value:
        return "gl_mqr_solutions"
    if "productsolutionmatrix" in value:
        return "pdo"
    if "productbasisinfo" in value:
        return "product_basis"
    if value.endswith("xrb.csv") or value == "xrb":
        return "xrb"
    return value


def _merge_citations(
    analytics_citations: list[dict], retrieval_citations: list[dict], cap: int = 8
) -> list[dict]:
    """Analytics first, then retrieval; dedupe by (source, id); drop generic pills."""
    merged: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in list(analytics_citations) + list(retrieval_citations):
        key = (
            _canonical_source(item.get("source", "")),
            str(item.get("id", "")).casefold(),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    specific = {
        _canonical_source(item.get("source", ""))
        for item in merged
        if str(item.get("id", "")).strip()
    }
    merged = [
        item
        for item in merged
        if str(item.get("id", "")).strip()
        or _canonical_source(item.get("source", "")) not in specific
    ]
    return merged[:cap]


def _merge_followups(*groups, cap: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for item in group or []:
            text = str(item).strip()
            if not text or text.casefold() in seen:
                continue
            seen.add(text.casefold())
            out.append(text)
            if len(out) >= cap:
                return out
    return out


def _build_handoff(plan: RoutePlan, result) -> ChatHandoff | None:
    if plan.fallback_tier == "escalate":
        return ChatHandoff(
            reason="unclear question after a clarifying round",
            route="",
            route_label="",
            owners=[],
            context_summary="",
        )
    if result is not None and result.owners:
        first = result.citations[0] if result.citations else {}
        return ChatHandoff(
            reason="owner lookup",
            route=first.get("route", ""),
            route_label="Open in Product Info" if first.get("route") else "",
            owners=result.owners,
            context_summary=result.summary[:400],
        )
    return None


@router.get("/chat/health")
def chat_health():
    return {
        "status": "ok",
        "nyra_api_key_configured": bool(os.getenv("NYRA_API_KEY")),
        "nyra_services_installed": importlib.util.find_spec("nyra_services") is not None,
        "model": NYRA_CHAT_MODEL,
    }


@router.post("/chat", response_model=AIChatResponse)
def chat_with_ai(req: AIChatRequest, user: dict | None = Depends(get_optional_user)):
    started = time.monotonic()
    plan = route_question(req.message, req.history, user)

    if plan.reply is not None:
        _log_turn(plan, user, started, nyra_called=False, status="answered_by_router")
        return AIChatResponse(
            answer=plan.reply,
            model="router",
            intent=plan.intent,
            fallback_tier=plan.fallback_tier,
            followups=plan.followups,
        )

    try:
        client = get_nyra_client()
    except HTTPException as exc:
        logger.error("Chat unavailable: %s", exc.detail)
        raise

    result = execute_plan(plan, user)
    bundle = retrieve_relevant_data(req.message, req.history, sticky=plan.entities)
    system_content = build_system_prompt(
        snapshot=get_data_snapshot(),
        computed=result.summary if result else "",
        relevant=bundle.text,
        today=date.today().isoformat(),
    )

    messages = [{"role": "system", "content": system_content}]

    for item in req.history[-10:]:
        role = item.get("role", "")
        content = item.get("content", "")
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": req.message})

    try:
        try:
            response = client.chat.completions.create(
                model=NYRA_CHAT_MODEL,
                messages=messages,
                temperature=0.1,
            )
        except TypeError:
            # Gateways that reject extra sampling params still answer the plain call.
            response = client.chat.completions.create(
                model=NYRA_CHAT_MODEL,
                messages=messages,
            )
    except Exception as exc:  # noqa: BLE001
        logger.exception("NYRA chat request failed")
        _log_turn(plan, user, started, nyra_called=True, status="nyra_error")
        raise HTTPException(
            status_code=500,
            detail=f"NYRA chat request failed: {exc}",
        )

    merged_citations = _merge_citations(
        result.citations if result else [], bundle.citations
    )
    citations = [ChatCitation(**item) for item in merged_citations]
    followups = _merge_followups(result.followups if result else [], bundle.followups)
    handoff = _build_handoff(plan, result)
    _log_turn(
        plan,
        user,
        started,
        nyra_called=True,
        status="ok",
        citation_count=len(citations),
    )

    return AIChatResponse(
        answer=response.choices[0].message.content,
        model=NYRA_CHAT_MODEL,
        intent=plan.intent,
        fallback_tier=plan.fallback_tier,
        citations=citations,
        followups=followups,
        handoff=handoff,
    )
