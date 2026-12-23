"""Admin-only endpoints for the field-level change log."""

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth import require_admin
from app.config import QUALITY_MATRIX_PUBLIC_URL
from app.services import change_watch
from app.services.due_reminder_service import run_daily_due_reminders
from app.services.change_log import (
    ENTITY_TYPES,
    ChangeFilters,
    build_entity_history,
    build_json_feed,
    build_rss_feed,
    compare_versions,
    entity_change_rows,
    filter_changes,
    group_events,
    iter_change_rows_csv,
    read_change_log,
    summarize_changes,
)

router = APIRouter()


class WatchCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str = Field(default="", max_length=40)
    entity_id: str = Field(default="", max_length=200)
    username: str = Field(default="", max_length=128)
    notify_email: str = Field(default="", max_length=254)


class WatchUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool


def _parse_date(value: str | None, field: str) -> str:
    if not value:
        return ""
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={"field": field, "code": "invalid_date", "message": "Use YYYY-MM-DD."},
        ) from None


def _filters(
    entity_type: str | None,
    entity_id: str | None,
    username: str | None,
    q: str | None,
    date_from: str | None,
    date_to: str | None,
) -> ChangeFilters:
    entity = (entity_type or "").strip()
    if entity and entity not in ENTITY_TYPES:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "entity_type",
                "code": "invalid_entity_type",
                "message": f"Values must be one of: {', '.join(ENTITY_TYPES)}.",
            },
        )
    return ChangeFilters(
        entity_type=entity,
        entity_id=entity_id or "",
        username=username or "",
        q=q or "",
        date_from=_parse_date(date_from, "from"),
        date_to=_parse_date(date_to, "to"),
    )


@router.get("/admin/changes")
def list_admin_changes(
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None, max_length=200),
    username: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _admin: dict = Depends(require_admin),
):
    filters = _filters(entity_type, entity_id, username, q, date_from, date_to)
    rows = filter_changes(read_change_log(), filters)
    return {"items": rows[offset : offset + limit], "total": len(rows)}


@router.get("/admin/changes/stats")
def admin_changes_stats(
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None, max_length=200),
    username: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    days: int = Query(default=30, ge=1, le=365),
    _admin: dict = Depends(require_admin),
):
    filters = _filters(entity_type, entity_id, username, q, date_from, date_to)
    rows = filter_changes(read_change_log(), filters)
    return summarize_changes(rows, days=days)


@router.get("/admin/changes/export.csv")
def export_admin_changes(
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None, max_length=200),
    username: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    _admin: dict = Depends(require_admin),
):
    filters = _filters(entity_type, entity_id, username, q, date_from, date_to)
    rows = filter_changes(read_change_log(), filters)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return StreamingResponse(
        iter_change_rows_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="change-log-{stamp}.csv"',
            "Cache-Control": "no-store",
        },
    )


def _feed_urls(request: Request, feed_name: str) -> tuple[str, str]:
    home_url = f"{QUALITY_MATRIX_PUBLIC_URL}/admin/users?tab=activity"
    query = request.url.query
    feed_url = f"{QUALITY_MATRIX_PUBLIC_URL}/api/admin/changes/{feed_name}"
    if query:
        feed_url = f"{feed_url}?{query}"
    return feed_url, home_url


def _feed_events(
    request: Request,
    feed_name: str,
    *,
    entity_type: str | None,
    entity_id: str | None,
    username: str | None,
    q: str | None,
    date_from: str | None,
    date_to: str | None,
    limit: int,
) -> tuple[list[dict[str, object]], str, str]:
    filters = _filters(entity_type, entity_id, username, q, date_from, date_to)
    rows = filter_changes(read_change_log(), filters)[:limit]
    feed_url, home_url = _feed_urls(request, feed_name)
    return group_events(rows), feed_url, home_url


@router.get("/admin/changes/entity")
def admin_entity_history(
    entity_type: str = Query(min_length=1),
    entity_id: str = Query(min_length=1, max_length=200),
    compare_from: int | None = Query(default=None, ge=1),
    compare_to: int | None = Query(default=None, ge=1),
    _admin: dict = Depends(require_admin),
):
    if entity_type not in ENTITY_TYPES:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "entity_type",
                "code": "invalid_entity_type",
                "message": f"Values must be one of: {', '.join(ENTITY_TYPES)}.",
            },
        )
    rows = entity_change_rows(read_change_log(), entity_type, entity_id)
    history = build_entity_history(rows)
    if compare_from is not None and compare_to is not None:
        history["comparison"] = compare_versions(history, compare_from, compare_to)
    return history


@router.get("/admin/changes/feed.rss")
def admin_changes_feed_rss(
    request: Request,
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None, max_length=200),
    username: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    _admin: dict = Depends(require_admin),
):
    events, feed_url, home_url = _feed_events(
        request,
        "feed.rss",
        entity_type=entity_type,
        entity_id=entity_id,
        username=username,
        q=q,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return Response(
        content=build_rss_feed(events, feed_url=feed_url, home_url=home_url),
        media_type="application/rss+xml; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/admin/changes/feed.json")
def admin_changes_feed_json(
    request: Request,
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None, max_length=200),
    username: str | None = Query(default=None, max_length=128),
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    _admin: dict = Depends(require_admin),
):
    events, feed_url, home_url = _feed_events(
        request,
        "feed.json",
        entity_type=entity_type,
        entity_id=entity_id,
        username=username,
        q=q,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return JSONResponse(
        content=build_json_feed(events, feed_url=feed_url, home_url=home_url),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/admin/reminders/due/run")
def run_admin_due_reminders(
    dry_run: bool = Query(default=False),
    as_of: str | None = Query(default=None),
    _user: dict = Depends(require_admin),
):
    """Run the daily expected-completion-date reminders now (admin trigger for the scheduler)."""
    parsed = _parse_date(as_of, "as_of") if as_of else ""
    target = date.fromisoformat(parsed) if parsed else None
    return run_daily_due_reminders(target, dry_run=dry_run)


@router.get("/admin/watches")
def list_admin_watches(_admin: dict = Depends(require_admin)):
    items = change_watch.list_watches()
    return {"items": items, "total": len(items)}


@router.post("/admin/watches", status_code=201)
def create_admin_watch(
    payload: WatchCreateRequest, admin: dict = Depends(require_admin)
):
    watch = change_watch.create_watch(
        created_by=admin.get("username", ""),
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        username=payload.username,
        notify_email=payload.notify_email,
    )
    return {"watch": watch}


@router.patch("/admin/watches/{watch_id}")
def update_admin_watch(
    watch_id: str,
    payload: WatchUpdateRequest,
    _admin: dict = Depends(require_admin),
):
    watch = change_watch.set_watch_active(watch_id, payload.active)
    if watch is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "watch_not_found", "message": "Watch rule not found."},
        )
    return {"watch": watch}


@router.delete("/admin/watches/{watch_id}", status_code=204)
def delete_admin_watch(watch_id: str, _admin: dict = Depends(require_admin)):
    if not change_watch.delete_watch(watch_id):
        raise HTTPException(
            status_code=404,
            detail={"code": "watch_not_found", "message": "Watch rule not found."},
        )
    return Response(status_code=204)
