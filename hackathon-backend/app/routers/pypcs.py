"""PYPCS dynamic questionnaire/matrix endpoints: modules, questions, submissions."""

import html
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request

from app.auth import (
    OWNER_SCOPED_ROLES,
    ROLE_ADMIN,
    ROLE_TI,
    find_user,
    get_optional_user,
    require_action_item_editor,
    require_admin,
    require_product_info_editor,
    require_ti_or_admin,
    validate_email,
)
from app.config import is_allowed_email_domain
from app.services.permissions import (
    build_owner_index,
    me_owned_folded,
    out_of_scope_cell_fields,
    owned_modules,
    pdo_owner_emails,
    submission_field_changes,
    submission_permissions,
    user_email,
)
from app.io.csv_excel import value_to_str
from app.io.concurrency import locked_files, record_version
from app.io.generic_csv import (
    delete_rows_from_csv,
    read_generic_csv,
    read_generic_csv_headers,
    read_optional_csv,
    safe_int,
    split_pipe_value,
    upsert_rows_to_csv,
    write_rows_to_csv,
)
from app.io.table_filters import parse_column_filters, split_filter_terms
from app.models.pypcs import (
    PYPCSMatrixMailPreviewRequest,
    PYPCSMatrixSubmissionRequest,
    PYPCSActionItemRequest,
    PYPCSMeReviewRequest,
    PYPCSQuestionDescriptionUpdate,
    PYPCSVisibleQuestionsRequest,
)
from app.services.pypcs_service import (
    PYPCS_QUESTION_MODULE_MAP_FILE,
    PYPCS_QUESTIONS_FILE,
    PYPCS_MODULES_FILE,
    PYPCS_SUBMISSION_CELLS_FILE,
    PYPCS_SUBMISSIONS_FILE,
    ACTION_ITEM_APPLICABILITY_FIELDS,
    ACTION_ITEM_HEADERS,
    PYPCS_ACTION_ITEMS_FILE,
    EXPECTED_COMPLETION_DATE_QUESTION_ID,
    IMPLEMENTATION_STAGE_QUESTION_ID,
    MIN_TP_NAME_LENGTH,
    build_action_item_options,
    build_pypcs_visible_questions,
    build_submission_general_info,
    canonical_multiselect_answer,
    canonical_module_group,
    canonical_module_key,
    module_group_options,
    normalize_pypcs_map,
    normalize_pypcs_module,
    normalize_pypcs_question,
    parse_expected_completion_date,
    tp_name_validation_error,
)
from app.services.change_log import (
    ACTION_ITEM_LOG_FIELDS,
    FieldChange,
    field_changes,
    has_status_entry,
    new_request_id,
    product_info_changes,
    product_info_delete_changes,
    record_changes,
)
from app.services.notification_service import (
    build_final_submission_preview,
    notify_final_submission,
    notify_me_review_complete,
    notify_waiting_me_submission,
)
from app.services.me_review import (
    ME_NOTIFIED_FIELD,
    ME_REVIEWED_FIELD,
    carried_reviewed_modules,
    me_review_summary,
    review_modules,
    reviewed_modules,
)
from app.services.product_action_matrix_service import invalidate_product_action_matrix_cache
from app.services.submission_history import (
    PYPCS_SUBMISSION_HISTORY_FILE,
    PYPCS_SUBMISSION_HISTORY_HEADERS,
    action_item_timestamp,
    append_submission_history as _append_submission_history,
    normalize_status,
)

logger = logging.getLogger(__name__)
router = APIRouter()

EMAIL_LIST_QUESTION_IDS = ("pdo_owner", "product_group_email")
MAX_EMAIL_LIST_ADDRESSES = 10
PYPCS_SUBMISSION_CELL_HEADERS = [
    "submission_id",
    "question_id",
    "module_key",
    "role",
    "answer",
    "updated_at",
    "updated_by",
]


def normalize_email_list(value: str, field: str) -> str:
    """Split on commas/semicolons/newlines and return unique addresses joined by ', '."""
    addresses: list[str] = []
    seen: set[str] = set()
    for raw in re.split(r"[,;\r\n]+", value):
        raw = raw.strip()
        if not raw:
            continue
        try:
            email = validate_email(raw)
        except HTTPException:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": field,
                    "message": f"Invalid email: {html.escape(raw[:100])}",
                },
            ) from None
        if not is_allowed_email_domain(email):
            raise HTTPException(
                status_code=422,
                detail={"field": field, "message": f"Email domain not allowed: {email}"},
            )
        if email.casefold() in seen:
            continue
        seen.add(email.casefold())
        addresses.append(email)
        if len(addresses) > MAX_EMAIL_LIST_ADDRESSES:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": field,
                    "message": f"Too many email addresses (max {MAX_EMAIL_LIST_ADDRESSES}).",
                },
            )
    return ", ".join(addresses)


MAX_MAIL_REVIEW_ADDRESSES = 50


def validate_mail_recipients(values: list[str], field: str) -> list[str]:
    """Validated, allowed, de-duplicated addresses from a reviewed mail To/Cc list."""
    addresses: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = value_to_str(raw).strip()
        if not value:
            continue
        try:
            email = validate_email(value)
        except HTTPException:
            raise HTTPException(
                status_code=422,
                detail={"field": field, "message": f"Invalid email: {html.escape(value[:100])}"},
            ) from None
        if not is_allowed_email_domain(email):
            raise HTTPException(
                status_code=422,
                detail={"field": field, "message": f"Email domain not allowed: {email}"},
            )
        if email.casefold() in seen:
            continue
        seen.add(email.casefold())
        addresses.append(email)
        if len(addresses) > MAX_MAIL_REVIEW_ADDRESSES:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": field,
                    "message": f"Too many email addresses (max {MAX_MAIL_REVIEW_ADDRESSES}).",
                },
            )
    return addresses


def validate_action_item(payload: PYPCSActionItemRequest) -> None:
    for field in ("actionable_item", "reference"):
        if not getattr(payload, field):
            raise HTTPException(
                status_code=422,
                detail={"field": field, "message": f"{field} is required."},
            )

    if len(payload.event_id) > 50 or "|" in payload.event_id:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "event_id",
                "message": "event_id must be at most 50 characters and cannot contain '|'.",
            },
        )

    allowed_by_field = build_action_item_options()["fields"]

    module_options = allowed_by_field["module"]
    modules = [canonical_module_group(value) for value in payload.module if value.strip()]
    if not modules:
        raise HTTPException(
            status_code=422,
            detail={"field": "module", "message": "module is required."},
        )
    if any(module not in module_options for module in modules):
        raise HTTPException(
            status_code=422,
            detail={
                "field": "module",
                "message": f"Values must be selected from: {', '.join(module_options)}.",
            },
        )
    payload.module = [option for option in module_options if option in modules]

    for field in ACTION_ITEM_APPLICABILITY_FIELDS:
        options = allowed_by_field[field]
        values = [
            value.strip()
            for value in getattr(payload, field)
            if value.strip()
        ]
        setattr(payload, field, values)

        if "Other" in options and "Other" in values:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": field,
                    "message": f"Please specify the Other value for {field}.",
                },
            )

        invalid = [
            value
            for value in values
            if value not in options
            and not (
                "Other" in options
                and len(value) <= 100
                and "|" not in value
                and value.casefold() not in {"all", "na", "multiple", "other"}
            )
        ]
        if invalid:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": field,
                    "message": (
                        f"Values must be selected from: "
                        f"{', '.join(options)}."
                    ),
                },
            )

    if "Multiple" in payload.xvi_tool_type and not payload.xvi_tool_comment:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "xvi_tool_comment",
                "message": "xvi_tool_comment is required when xvi_tool_type includes Multiple.",
            },
        )


def action_item_row(
    nbr: int, payload: PYPCSActionItemRequest, updated_at: str
) -> dict[str, str]:
    row = {key: value for key, value in payload.model_dump(exclude={"expected_version"}).items()}
    for field in ACTION_ITEM_APPLICABILITY_FIELDS:
        values = row[field]
        row[field] = "All" if "All" in values else "|".join(values)
    row["module"] = "|".join(row["module"])
    row["nbr"] = str(nbr)
    row["updated_at"] = updated_at
    return row


def normalize_action_item(row: dict[str, str]) -> dict:
    item = {
        key: value_to_str(row.get(key, ""))
        for key in ACTION_ITEM_HEADERS
        if key not in ACTION_ITEM_APPLICABILITY_FIELDS
        and key not in {"nbr", "updated_at", "module"}
    }
    item["nbr"] = safe_int(row.get("nbr", ""))
    item["updated_at"] = value_to_str(row.get("updated_at", ""))
    item["module"] = list(
        dict.fromkeys(
            canonical_module_group(module)
            for module in split_pipe_value(row.get("module", ""))
        )
    )
    for field in ACTION_ITEM_APPLICABILITY_FIELDS:
        item[field] = split_pipe_value(row.get(field, ""))
    item["version"] = record_version(
        {header: value_to_str(row.get(header, "")) for header in ACTION_ITEM_HEADERS}
    )
    return item


@router.get("/pypcs/action-items/meta")
def get_pypcs_action_items_meta():
    items = _normalized_action_items()
    tabs = [
        {
            "key": group,
            "label": group,
            "count": sum(
                1 for item in items if any(value.casefold() == group.casefold() for value in item["module"])
            ),
        }
        for group in module_group_options()
    ]
    return {"tabs": tabs, "total": len(items)}


def _normalized_action_items() -> list[dict]:
    rows = read_generic_csv(PYPCS_ACTION_ITEMS_FILE)
    rows.sort(key=lambda row: safe_int(row.get("nbr", "")))
    return [normalize_action_item(row) for row in rows]


def _action_item_matches(item: dict, term: str) -> bool:
    for key, value in item.items():
        if key == "version":
            continue
        text = " ".join(value) if isinstance(value, list) else str(value if value is not None else "")
        if term in text.casefold():
            return True
    return False


ACTION_ITEM_TEXT_FILTER_FIELDS = frozenset(
    {
        "nbr",
        "event_id",
        "actionable_item",
        "reference",
        "description",
        "update_by",
        "scenario",
    }
)
ACTION_ITEM_FILTER_FIELDS = (
    ACTION_ITEM_TEXT_FILTER_FIELDS
    | {"module", "updated_at"}
    | set(ACTION_ITEM_APPLICABILITY_FIELDS)
)
_UPDATED_AT_FORMATS = (
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d",
    "%Y-%m-%d",
    "%m/%d/%Y",
)


def _action_item_sort_key(sort: str):
    if sort == "nbr":
        return lambda item: safe_int(item.get("nbr", ""))
    if sort == "updated_at":
        return lambda item: value_to_str(item.get("updated_at", ""))

    def key(item: dict) -> list:
        value = item.get(sort, "")
        if isinstance(value, list):
            value = " ".join(str(part) for part in value)
        return [
            (0, int(part), "") if part.isdigit() else (1, 0, part)
            for part in re.split(r"(\d+)", str(value).casefold())
            if part
        ]

    return key


def _parse_filter_datetime(text: str) -> datetime | None:
    candidate = value_to_str(text).strip()
    if not candidate:
        return None
    try:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
        for fmt in _UPDATED_AT_FORMATS:
            try:
                parsed = datetime.strptime(candidate, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _updated_at_filter_bounds(raw: str) -> list[tuple[datetime | None, datetime | None]]:
    """Parse f__updated_at values: preset:30d, 2026-01-01, ranges and from:/to:."""

    def invalid(message: str) -> HTTPException:
        return HTTPException(
            status_code=422, detail={"field": "f__updated_at", "message": message}
        )

    now = datetime.now(timezone.utc)
    bounds: list[tuple[datetime | None, datetime | None]] = []
    for term in [part.strip() for part in raw.split("|") if part.strip()]:
        lowered = term.casefold()
        if lowered.startswith("preset:"):
            match = re.fullmatch(r"(\d{1,4})d", lowered[len("preset:"):].strip())
            if not match:
                raise invalid("Unknown date preset; use preset:30d.")
            bounds.append((now - timedelta(days=int(match.group(1))), None))
        elif ".." in term:
            start_text, _, end_text = term.partition("..")
            start = _parse_filter_datetime(start_text)
            end = _parse_filter_datetime(end_text)
            if start is None or end is None:
                raise invalid("Use a range like 2026-01-01..2026-06-30.")
            if len(end_text.strip()) <= 10:
                end = end + timedelta(days=1)
            bounds.append((start, end))
        elif lowered.startswith(("from:", "after:")):
            start = _parse_filter_datetime(term.split(":", 1)[1])
            if start is None:
                raise invalid("Use from:2026-01-01.")
            bounds.append((start, None))
        elif lowered.startswith(("to:", "before:")):
            end_text = term.split(":", 1)[1]
            end = _parse_filter_datetime(end_text)
            if end is None:
                raise invalid("Use to:2026-12-31.")
            if len(end_text.strip()) <= 10:
                end = end + timedelta(days=1)
            bounds.append((None, end))
        else:
            day = _parse_filter_datetime(term)
            if day is None:
                raise invalid("Use YYYY-MM-DD, preset:30d or a range like 2026-01-01..2026-06-30.")
            bounds.append((day, day + timedelta(days=1)))
    return bounds


def _updated_at_matches(value: str, raw: str) -> bool:
    bounds = _updated_at_filter_bounds(raw)
    when = _parse_filter_datetime(value)
    if when is None:
        return False
    return any(
        (start is None or when >= start) and (end is None or when < end)
        for start, end in bounds
    )


def _action_item_matches_filters(item: dict, filters: dict[str, str]) -> bool:
    for column, raw in filters.items():
        if column == "updated_at":
            if not _updated_at_matches(value_to_str(item.get("updated_at", "")), raw):
                return False
        elif column in ACTION_ITEM_TEXT_FILTER_FIELDS:
            value = value_to_str(item.get(column, "")).casefold()
            if not any(term in value for term in split_filter_terms(raw)):
                return False
        else:
            values = {str(entry).casefold() for entry in (item.get(column) or [])}
            if values.isdisjoint(split_filter_terms(raw)):
                return False
    return True


@router.get("/pypcs/action-items")
def get_pypcs_action_items(
    request: Request,
    view: Literal["page"] | None = Query(default=None),
    module: str | None = Query(default=None, max_length=100),
    q: str | None = Query(default=None, max_length=200),
    sort: Literal[
        "nbr",
        "event_id",
        "actionable_item",
        "reference",
        "description",
        "update_by",
        "scenario",
        "updated_at",
    ]
    | None = Query(default=None),
    dir: Literal["asc", "desc"] = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    items = _normalized_action_items()
    if view != "page":
        return {"count": len(items), "items": items}
    filters = parse_column_filters(
        request.query_params.multi_items(), ACTION_ITEM_FILTER_FIELDS
    )

    group = ""
    if module and module.strip():
        group = canonical_module_group(module)
        if group.casefold() not in {value.casefold() for value in module_group_options()}:
            raise HTTPException(
                status_code=422,
                detail={"field": "module", "message": "Unknown module group."},
            )
        items = [
            item for item in items if any(value.casefold() == group.casefold() for value in item["module"])
        ]
    term = (q or "").strip().casefold()
    if term:
        items = [item for item in items if _action_item_matches(item, term)]
    if filters:
        items = [item for item in items if _action_item_matches_filters(item, filters)]
    if sort:
        items = sorted(items, key=_action_item_sort_key(sort), reverse=dir == "desc")
    elif dir == "desc":
        items = items[::-1]
    return {
        "module": group,
        "items": items[offset : offset + limit],
        "total": len(items),
        "limit": limit,
        "offset": offset,
    }


@router.get("/pypcs/action-items/options")
def get_pypcs_action_item_options():
    return build_action_item_options()


@router.post("/pypcs/action-items", status_code=201)
def create_pypcs_action_item(
    payload: PYPCSActionItemRequest, user: dict = Depends(require_action_item_editor)
):
    payload.update_by = user["username"]
    validate_action_item(payload)
    with locked_files(PYPCS_ACTION_ITEMS_FILE):
        rows = read_generic_csv(PYPCS_ACTION_ITEMS_FILE)
        next_nbr = max(
            (safe_int(row.get("nbr", "")) for row in rows),
            default=0,
        ) + 1
        created = action_item_row(next_nbr, payload, action_item_timestamp())
        rows.append(created)
        write_rows_to_csv(PYPCS_ACTION_ITEMS_FILE, rows, ACTION_ITEM_HEADERS)
        _record_action_item_changes(user, next_nbr, {}, created, "create")
    invalidate_product_action_matrix_cache()
    return normalize_action_item(created)


@router.put("/pypcs/action-items/{nbr}")
def update_pypcs_action_item(
    nbr: int,
    payload: PYPCSActionItemRequest,
    user: dict = Depends(require_action_item_editor),
):
    payload.update_by = user["username"]
    validate_action_item(payload)
    with locked_files(PYPCS_ACTION_ITEMS_FILE):
        rows = read_generic_csv(PYPCS_ACTION_ITEMS_FILE)
        target_index = next(
            (
                index
                for index, row in enumerate(rows)
                if safe_int(row.get("nbr", ""), -1) == nbr
            ),
            -1,
        )
        if target_index < 0:
            raise HTTPException(status_code=404, detail="PYPCS action item not found.")
        current = normalize_action_item(rows[target_index])
        if (
            payload.expected_version is not None
            and payload.expected_version != current["version"]
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "conflict",
                    "message": "This action item was changed by someone else. Reload to see the latest version.",
                    "current": current,
                },
            )
        updated = action_item_row(nbr, payload, action_item_timestamp())
        before = rows[target_index]
        rows[target_index] = updated
        write_rows_to_csv(PYPCS_ACTION_ITEMS_FILE, rows, ACTION_ITEM_HEADERS)
        _record_action_item_changes(user, nbr, before, updated, "update")
    invalidate_product_action_matrix_cache()
    return normalize_action_item(updated)


@router.delete("/pypcs/action-items/{nbr}")
def delete_pypcs_action_item(
    nbr: int,
    expected_version: str | None = None,
    admin: dict = Depends(require_admin),
):
    with locked_files(PYPCS_ACTION_ITEMS_FILE):
        rows = read_generic_csv(PYPCS_ACTION_ITEMS_FILE)
        target_index = next(
            (
                index
                for index, row in enumerate(rows)
                if safe_int(row.get("nbr", ""), -1) == nbr
            ),
            -1,
        )
        if target_index < 0:
            raise HTTPException(status_code=404, detail="PYPCS action item not found.")
        current = normalize_action_item(rows[target_index])
        if expected_version is not None and expected_version != current["version"]:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "conflict",
                    "message": "This action item was changed by someone else. Reload to see the latest version.",
                    "current": current,
                },
            )
        deleted_row = rows[target_index]
        del rows[target_index]
        write_rows_to_csv(PYPCS_ACTION_ITEMS_FILE, rows, ACTION_ITEM_HEADERS)
        _record_action_item_changes(admin, nbr, deleted_row, {}, "delete")
    invalidate_product_action_matrix_cache()
    return {"deleted": True, "nbr": nbr}


def _record_action_item_changes(
    user: dict,
    nbr: int,
    before: dict,
    after: dict,
    action: str,
) -> None:
    record_changes(
        username=user["username"],
        role=value_to_str(user.get("role", "")),
        entity_type="action_item",
        entity_id=str(nbr),
        ticket_label=value_to_str((after or before).get("event_id", "")),
        action=action,
        request_id=new_request_id(),
        changes=field_changes(before, after, ACTION_ITEM_LOG_FIELDS, action=action),
    )


def _required_roles_for(status: str, role: str | None) -> set[str]:
    """Question roles whose required cells must be complete; ME saves are not checked."""
    if value_to_str(role).strip().lower() in OWNER_SCOPED_ROLES:
        return set()
    if status == "final":
        return {"TI", "ME"}
    if status == "waiting_me":
        return {"TI"}
    return set()


def _stored_answers_outside_scope(req: PYPCSMatrixSubmissionRequest) -> dict[tuple[str, str], str]:
    """Stored module answers that this save keeps, keyed like submitted answers."""
    submission_id = value_to_str(req.submission_id)
    scope = value_to_str(req.role).strip().upper() or "ALL"
    if not submission_id or scope == "ALL":
        return {}
    answers: dict[tuple[str, str], str] = {}
    for row in read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE):
        if value_to_str(row.get("submission_id", "")) != submission_id:
            continue
        module_key = canonical_module_key(row.get("module_key", ""))
        if not module_key or value_to_str(row.get("role", "")).strip().upper() == scope:
            continue
        answers[(value_to_str(row.get("question_id", "")), module_key)] = value_to_str(
            row.get("answer", "")
        )
    return answers


def _owned_folded_modules_for_save(
    req: PYPCSMatrixSubmissionRequest, user: dict
) -> set[str]:
    """Modules an owner-scoped (ME / Quality Rep) user may edit on this ticket."""
    submission_id = value_to_str(req.submission_id)
    email = value_to_str(user.get("email", "")).strip().casefold()
    if not submission_id or not email:
        return set()
    return me_owned_folded(
        build_owner_index(read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)),
        submission_id,
        email,
    )


def matrix_submission_versions(
    submission: dict[str, str],
    cells: list[dict[str, str]],
    question_rows: list[dict[str, str]],
) -> dict[str, str]:
    roles = sorted(
        {
            normalize_pypcs_question(row)["role"].strip().upper()
            for row in question_rows
            if normalize_pypcs_question(row)["role"].strip()
        }
    )
    versions = {}
    for scope in ["ALL", *roles]:
        canonical_cells = sorted(
            [
                [
                    value_to_str(cell.get("question_id", "")),
                    canonical_module_key(cell.get("module_key", "")).casefold(),
                    value_to_str(cell.get("answer", "")),
                ]
                for cell in cells
                if value_to_str(cell.get("module_key", "")).strip()
                and (
                    scope == "ALL"
                    or value_to_str(cell.get("role", "")).strip().upper() == scope
                )
            ]
        )
        versions[scope] = record_version(
            {
                "selected_modules": "|".join(
                    canonical_module_key(module)
                    for module in split_pipe_value(
                        submission.get("selected_modules", "")
                    )
                ),
                "status": normalize_status(submission.get("status", "")),
                "cells": json.dumps(
                    canonical_cells, ensure_ascii=False, separators=(",", ":")
                ),
            }
        )
    return versions


def _persist_matrix_submission(
    req: PYPCSMatrixSubmissionRequest,
    submitted_cells: list[dict[str, str]],
    selected_modules_ordered: list[str],
    question_rows: list[dict[str, str]],
    username: str,
    user_role: str,
    submitter_email: str,
    submitter_display_name: str,
    background_tasks: BackgroundTasks,
    reviewed_to: list[str] | None = None,
    reviewed_cc: list[str] | None = None,
) -> dict:
    with locked_files(
        PYPCS_SUBMISSIONS_FILE,
        PYPCS_SUBMISSION_CELLS_FILE,
        PYPCS_SUBMISSION_HISTORY_FILE,
    ):
        submissions = read_optional_csv(PYPCS_SUBMISSIONS_FILE)
        existing_submission = next(
            (
                row
                for row in submissions
                if req.submission_id
                and value_to_str(row.get("submission_id", ""))
                == value_to_str(req.submission_id)
            ),
            None,
        )
        existing_cells = read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
        submission_id = value_to_str(req.submission_id) or str(uuid.uuid4())
        scoped_existing_cells = [
            row
            for row in existing_cells
            if value_to_str(row.get("submission_id", "")) == submission_id
        ]
        scope = req.role.strip().upper() if req.role and req.role.strip() else "ALL"

        if existing_submission and normalize_status(
            existing_submission.get("status", "")
        ) == "final":
            # Final tickets are immutable: TI and admin may both save a linked revision.
            if user_role not in {ROLE_ADMIN, ROLE_TI}:
                raise HTTPException(
                    status_code=403, detail={"code": "final_edit_forbidden"}
                )

        previous_id = ""
        is_revision = False
        if existing_submission is not None:
            previous_id = value_to_str(existing_submission.get("previous_id", ""))
            if normalize_status(existing_submission.get("status", "")) == "final":
                # A final ticket is immutable: saving it again creates a new ticket
                # that follows the old one through previous_id instead of
                # overwriting the original record.
                is_revision = True
                previous_id = submission_id
                submission_id = str(uuid.uuid4())

        is_me = user_role in OWNER_SCOPED_ROLES
        owned_folded: set[str] = set()
        if is_me:
            if scope != "ME":
                raise HTTPException(
                    status_code=403,
                    detail={"code": "forbidden_fields", "message": "ME saves must use role ME.", "fields": ["role"]},
                )
            if not existing_submission:
                raise HTTPException(status_code=403, detail={"code": "me_cannot_create"})
            if normalize_status(req.status) != normalize_status(
                existing_submission.get("status", "")
            ):
                raise HTTPException(status_code=403, detail={"code": "me_cannot_change_status"})
            owned_folded = me_owned_folded(
                build_owner_index(existing_cells),
                value_to_str(req.submission_id),
                submitter_email.strip().casefold(),
            )
            if not owned_folded:
                raise HTTPException(status_code=403, detail={"code": "me_no_owned_modules"})

        if req.expected_version is not None:
            if not existing_submission:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "conflict",
                        "message": "This submission was deleted by someone else.",
                    },
                )
            current_versions = matrix_submission_versions(
                existing_submission, scoped_existing_cells, question_rows
            )
            if req.expected_version != current_versions.get(scope):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "conflict",
                        "message": "This submission was changed by someone else. Reload it to see the latest answers.",
                        "current_versions": current_versions,
                    },
                )

        now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        if existing_submission and not is_revision:
            created_at = value_to_str(existing_submission.get("created_at", ""))
            updated_at = now
        else:
            created_at = now
            updated_at = ""
        product_name = value_to_str(req.product_name) or next(
            (
                cell["answer"]
                for cell in submitted_cells
                if cell["question_id"] == "product_name"
            ),
            "",
        )
        prodgroup3 = value_to_str(req.prodgroup3) or next(
            (
                cell["answer"]
                for cell in submitted_cells
                if cell["question_id"] == "prodgroup3"
            ),
            "",
        )
        operation = normalize_operation_value(value_to_str(req.operation)) or next(
            (
                cell["answer"]
                for cell in submitted_cells
                if cell["question_id"] == "operation"
            ),
            "",
        )
        if existing_submission:
            product_name = product_name or value_to_str(
                existing_submission.get("product_name", "")
            )
            prodgroup3 = prodgroup3 or value_to_str(
                existing_submission.get("prodgroup3", "")
            )
            operation = operation or value_to_str(
                existing_submission.get("operation", "")
            )
        prodgroup3_question = next(
            (
                normalize_pypcs_question(row)
                for row in question_rows
                if value_to_str(row.get("question_id", "")) == "prodgroup3"
            ),
            {},
        )
        if prodgroup3_question.get("field_type", "").casefold() == "multiselect":
            prodgroup3 = canonical_multiselect_answer(
                prodgroup3,
                prodgroup3_question.get("options", []),
                field="prodgroup3",
            )
        if not product_name:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Product Name is required, even for drafts.",
                    "missing_required": [
                        {
                            "question_id": "product_name",
                            "module_key": selected_modules_ordered[0]
                            if selected_modules_ordered
                            else "",
                            "display_label": "Product Name",
                            "role": "TI",
                        }
                    ],
                },
            )

        submission_row = {
            "submission_id": submission_id,
            "created_at": created_at,
            "updated_at": updated_at,
            "submitted_by": (
                value_to_str(existing_submission.get("submitted_by", "")) or username
                if existing_submission
                else username
            ),
            "role": value_to_str(req.role),
            "selected_modules": "|".join(selected_modules_ordered),
            "product_name": product_name,
            "prodgroup3": prodgroup3,
            "operation": operation,
            "answer_count": "",
            "status": req.status,
            "previous_id": previous_id,
        }
        cell_rows = [
            {
                "submission_id": submission_id,
                "question_id": cell["question_id"],
                "module_key": cell["module_key"],
                "role": cell["role"],
                "answer": cell["answer"],
                "updated_at": updated_at,
                "updated_by": username,
            }
            for cell in submitted_cells
        ]
        merged_cells = [
            row
            for row in existing_cells
            if value_to_str(row.get("submission_id", "")) != submission_id
            or not value_to_str(row.get("module_key", "")).strip()
            or (
                scope != "ALL"
                and value_to_str(row.get("role", "")).strip().upper() != scope
            )
        ] + cell_rows
        if is_revision and scope != "ALL":
            # Role-scoped revision: carry the old ticket's other-role answers over.
            merged_cells = merged_cells + [
                {**row, "submission_id": submission_id}
                for row in scoped_existing_cells
                if value_to_str(row.get("module_key", "")).strip()
                and value_to_str(row.get("role", "")).strip()
                and value_to_str(row.get("role", "")).strip().upper() != scope
            ]
        merged_cells = [
            {**row, "module_key": canonical_module_key(row.get("module_key", ""))}
            for row in merged_cells
        ]
        submission_row["answer_count"] = str(
            sum(
                value_to_str(row.get("submission_id", "")) == submission_id
                for row in merged_cells
            )
        )
        # Reviews and the TI mail marker carry over only between waiting_me saves of the same
        # ticket; leaving waiting_me or a revision starts a new review cycle. Within a cycle a
        # module stays reviewed while it is still selected and its PdO owners are unchanged.
        keep_review_cycle = bool(
            existing_submission
            and not is_revision
            and normalize_status(existing_submission.get("status", "")) == "waiting_me"
            and normalize_status(req.status) == "waiting_me"
        )
        submission_row[ME_REVIEWED_FIELD] = (
            carried_reviewed_modules(
                existing_submission,
                selected_modules_ordered,
                build_owner_index(scoped_existing_cells),
                build_owner_index(
                    [
                        row for row in merged_cells
                        if value_to_str(row.get("submission_id", "")) == submission_id
                    ]
                ),
                submission_id,
            )
            if keep_review_cycle
            else ""
        )
        submission_row[ME_NOTIFIED_FIELD] = (
            value_to_str(existing_submission.get(ME_NOTIFIED_FIELD, ""))
            if keep_review_cycle
            else ""
        )
        if is_me:
            # ME may only change ME-role cells in owned modules; the stored role is kept.
            submission_row["role"] = value_to_str(existing_submission.get("role", ""))
            forbidden_fields = sorted(
                set(
                    out_of_scope_cell_fields(
                        existing_cells, merged_cells, submission_id, owned_folded
                    )
                    + submission_field_changes(existing_submission, submission_row)
                )
            )
            if forbidden_fields:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "forbidden_fields",
                        "message": "ME users may only change ME-role answers for their owned modules.",
                        "fields": forbidden_fields,
                    },
                )
        if is_revision:
            revision_reason = f"Superseded by {submission_id}"
            if value_to_str(req.edit_reason):
                revision_reason = f"{revision_reason} - {value_to_str(req.edit_reason)}"
            _append_submission_history(
                existing_submission,
                scoped_existing_cells,
                "revise",
                username,
                revision_reason,
            )
        waiting_me_already_logged = req.status == "waiting_me" and has_status_entry(
            submission_id, "waiting_me"
        )
        submission_headers = [
            "submission_id", "created_at", "updated_at", "submitted_by", "role",
            "selected_modules", "product_name", "prodgroup3", "operation",
            "answer_count", "status", "previous_id", ME_REVIEWED_FIELD,
                        ME_NOTIFIED_FIELD,
        ]
        upsert_rows_to_csv(
            PYPCS_SUBMISSIONS_FILE,
            "submission_id",
            submission_id,
            [submission_row],
            submission_headers,
        )
        write_rows_to_csv(
            PYPCS_SUBMISSION_CELLS_FILE,
            merged_cells,
            PYPCS_SUBMISSION_CELL_HEADERS,
        )
        after_cells = [
            row
            for row in merged_cells
            if value_to_str(row.get("submission_id", "")) == submission_id
            and value_to_str(row.get("module_key", "")).strip()
        ]
        record_changes(
            username=username,
            role=user_role,
            entity_type="product_info",
            entity_id=submission_id,
            ticket_label=f"{product_name} ({prodgroup3})",
            action="update",
            request_id=new_request_id(),
            changes=product_info_changes(
                existing_submission or {},
                submission_row,
                scoped_existing_cells,
                after_cells,
                creating=existing_submission is None,
            ),
        )
        invalidate_product_action_matrix_cache()

        saved_submission = next(
            row
            for row in read_optional_csv(PYPCS_SUBMISSIONS_FILE)
            if value_to_str(row.get("submission_id", "")) == submission_id
        )
        saved_cells = [
            row
            for row in read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
            if value_to_str(row.get("submission_id", "")) == submission_id
        ]
        became_final = req.status == "final" and (
            not existing_submission
            or normalize_status(existing_submission.get("status", "")) != "final"
        )
        if became_final:
            logger.info(
                "Final-submission notification queued for %s (%s, %s).",
                submission_id,
                product_name,
                prodgroup3,
            )
            background_tasks.add_task(
                notify_final_submission,
                submission_id=submission_id,
                cells=saved_cells,
                selected_modules=selected_modules_ordered,
                product_name=product_name,
                prodgroup3=prodgroup3,
                submitter_username=username,
                submitter_display_name=submitter_display_name,
                submitter_email=submitter_email,
                # Any ticket that follows another one is a re-submission, whether the
                # revision was saved final straight away or finalized later.
                is_revision=bool(previous_id),
                reviewed_to=reviewed_to,
                reviewed_cc=reviewed_cc,
            )
        became_waiting_me = req.status == "waiting_me" and (
            not existing_submission
            or normalize_status(existing_submission.get("status", "")) == "draft"
        )
        if became_waiting_me and waiting_me_already_logged:
            logger.info("Waiting-for-ME notification skipped for %s: already sent once.", submission_id)
            became_waiting_me = False
        if became_waiting_me:
            background_tasks.add_task(
                notify_waiting_me_submission,
                submission_id=submission_id,
                cells=saved_cells,
                product_name=product_name,
                prodgroup3=prodgroup3,
                submitter_username=username,
                submitter_email=submitter_email,
            )
        return {
            "message": (
                "revised"
                if is_revision
                else "created"
                if not existing_submission
                else "updated"
            ),
            "submission_id": submission_id,
            "previous_id": previous_id,
            "created_at": created_at,
            "updated_at": updated_at,
            "status": req.status,
            "selected_modules": selected_modules_ordered,
            "role": req.role,
            "cell_count": len(cell_rows),
            "submission_file": PYPCS_SUBMISSIONS_FILE,
            "cell_file": PYPCS_SUBMISSION_CELLS_FILE,
            "versions": matrix_submission_versions(
                saved_submission, saved_cells, question_rows
            ),
        }


def normalize_operation_answer(answer: str, options: list[str]) -> str:
    values = list(dict.fromkeys(part.strip() for part in answer.split("|") if part.strip()))
    if "Other" in options and any(value.casefold() == "other" for value in values):
        raise HTTPException(
            status_code=422,
            detail={"field": "answer", "message": "Please specify the Other operation."},
        )

    invalid = [
        value
        for value in values
        if value not in options
        and not (
            "Other" in options
            and len(value) <= 100
            and value.casefold() not in {"all", "na", "multiple", "other"}
        )
    ]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "answer",
                "message": f"Operation values must be selected from: {', '.join(options)}.",
            },
        )
    return "|".join(values)


def normalize_operation_value(value: str) -> str:
    return "|".join(
        dict.fromkeys(part.strip() for part in value.split("|") if part.strip())
    )


@router.get("/pypcs/modules")
def get_pypcs_modules():
    rows = read_generic_csv(PYPCS_MODULES_FILE)
    modules = [normalize_pypcs_module(row) for row in rows]

    modules = sorted(
        modules,
        key=lambda item: item.get("sort_order", 0),
    )

    return {
        "count": len(modules),
        "items": modules,
    }


@router.get("/pypcs/questions")
def get_pypcs_questions(role: str | None = None):
    rows = read_generic_csv(PYPCS_QUESTIONS_FILE)
    questions = [normalize_pypcs_question(row) for row in rows]

    if role:
        role_upper = role.upper()
        questions = [
            question for question in questions
            if question.get("role", "").upper() == role_upper
        ]

    questions = sorted(
        questions,
        key=lambda item: item.get("sort_order", 0),
    )

    return {
        "count": len(questions),
        "items": questions,
    }


@router.patch("/pypcs/questions/{question_id}")
def update_pypcs_question_description(
    question_id: str,
    payload: PYPCSQuestionDescriptionUpdate,
    _user: dict = Depends(require_ti_or_admin),
):
    target = value_to_str(question_id)
    with locked_files(PYPCS_QUESTIONS_FILE):
        rows = read_generic_csv(PYPCS_QUESTIONS_FILE)
        idx = next(
            (
                i
                for i, row in enumerate(rows)
                if value_to_str(row.get("question_id", "")) == target
            ),
            -1,
        )
        if idx < 0:
            raise HTTPException(status_code=404, detail="PYPCS question not found.")
        headers = list(rows[0].keys())
        rows[idx]["description"] = value_to_str(payload.description)
        write_rows_to_csv(PYPCS_QUESTIONS_FILE, rows, headers)

    return {
        "message": "updated",
        "question_id": target,
        "description": rows[idx]["description"],
    }


@router.post("/pypcs/visible-questions")
def get_pypcs_visible_questions(req: PYPCSVisibleQuestionsRequest):
    return build_pypcs_visible_questions(
        selected_modules_input=req.selected_modules,
        role=req.role,
    )


@router.get("/pypcs/submissions")
def list_pypcs_submissions(
    role: str | None = None,
    module: str | None = None,
    prodgroup3: str | None = None,
    submitted_by: str | None = None,
    status: Literal["draft", "waiting_me", "final"] | None = None,
    q: str | None = Query(default=None, max_length=200),
    assigned_to_me: bool | None = None,
    sort: Literal["created_at", "updated_at", "product_name", "prodgroup3", "status"] | None = None,
    dir: Literal["asc", "desc"] | None = None,
    limit: int = Query(200, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    user: dict | None = Depends(get_optional_user),
):
    rows = read_optional_csv(PYPCS_SUBMISSIONS_FILE)
    owner_index = build_owner_index()
    email = user_email(user)

    if role:
        role_upper = value_to_str(role).upper()
        rows = [
            row for row in rows
            if value_to_str(row.get("role", "")).upper() == role_upper
        ]

    if prodgroup3:
        targets = {
            value.casefold()
            for value in split_pipe_value(value_to_str(prodgroup3))
        }
        rows = [
            row for row in rows
            if targets.intersection(
                value.casefold()
                for value in split_pipe_value(row.get("prodgroup3", ""))
            )
        ]

    if submitted_by:
        target = value_to_str(submitted_by).lower()
        rows = [
            row for row in rows
            if value_to_str(row.get("submitted_by", "")).lower() == target
        ]

    if module:
        module_folded = canonical_module_key(module).casefold()

        rows = [
            row for row in rows
            if module_folded in [
                canonical_module_key(item).casefold()
                for item in split_pipe_value(row.get("selected_modules", ""))
            ]
        ]

    rows = sorted(
        rows,
        key=lambda row: value_to_str(row.get("created_at", "")),
        reverse=True,
    )

    if status:
        rows = [row for row in rows if normalize_status(row.get("status", "")) == status]

    if assigned_to_me:
        rows = [
            row for row in rows
            if owned_modules(owner_index, value_to_str(row.get("submission_id", "")), email)
        ]

    term = (q or "").strip().casefold()
    if term:
        rows = [
            row for row in rows
            if any(
                term in value.casefold()
                for value in (
                    value_to_str(row.get("product_name", "")),
                    value_to_str(row.get("prodgroup3", "")),
                    value_to_str(row.get("submitted_by", "")),
                    value_to_str(row.get("operation", "")),
                    *(
                        canonical_module_key(item)
                        for item in split_pipe_value(row.get("selected_modules", ""))
                    ),
                )
            )
        ]

    if sort:
        direction = dir or ("desc" if sort in {"created_at", "updated_at"} else "asc")
        if sort == "status":
            sort_key = lambda row: normalize_status(row.get("status", ""))
        else:
            sort_key = lambda row: value_to_str(row.get(sort, "")).casefold()
        rows = sorted(rows, key=sort_key, reverse=direction == "desc")
    elif dir == "asc":
        rows = rows[::-1]

    items = []
    superseded_by_lookup = {}
    for row in rows:
        parent_id = value_to_str(row.get("previous_id", ""))
        if parent_id and parent_id not in superseded_by_lookup:
            superseded_by_lookup[parent_id] = value_to_str(
                row.get("submission_id", "")
            )

    page_rows = rows[offset : offset + limit]
    for row in page_rows:
        items.append(
            {
                "submission_id": value_to_str(row.get("submission_id", "")),
                "created_at": value_to_str(row.get("created_at", "")),
                "submitted_by": value_to_str(row.get("submitted_by", "")),
                "role": value_to_str(row.get("role", "")),
                "selected_modules": split_pipe_value(
                    "|".join(
                        canonical_module_key(item)
                        for item in split_pipe_value(row.get("selected_modules", ""))
                    )
                ),
                "product_name": value_to_str(row.get("product_name", "")),
                "prodgroup3": value_to_str(row.get("prodgroup3", "")),
                "operation": value_to_str(row.get("operation", "")),
                "answer_count": value_to_str(row.get("answer_count", "")),
                "status": normalize_status(row.get("status", "")),
                "updated_at": value_to_str(row.get("updated_at", "")),
                "previous_id": value_to_str(row.get("previous_id", "")),
                "superseded_by": superseded_by_lookup.get(
                    value_to_str(row.get("submission_id", "")), ""
                ),
            }
        )

    for row, item in zip(page_rows, items):
        permissions = submission_permissions(
            user,
            item["status"],
            owned_modules(owner_index, item["submission_id"], email),
        )
        item.update(
            can_edit=permissions["can_edit"],
            can_final=permissions["can_final"],
            can_submit_ti=permissions["can_submit_ti"],
            can_delete=permissions["can_delete"],
            can_me_review=permissions["can_me_review"],
        )
        review = me_review_summary(row, owner_index, item["status"])
        # Owner emails stay private in the anonymous list (see pdo_owner_emails below).
        item["me_review"] = {key: review[key] for key in ("total", "reviewed_count", "pending", "complete")}
        if user:
            item["pdo_owner_emails"] = pdo_owner_emails(owner_index, item["submission_id"])

    return {
        "count": len(items),
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "items": items,
    }


@router.get("/pypcs/submissions/meta")
def get_pypcs_submissions_meta(user: dict | None = Depends(get_optional_user)):
    rows = read_optional_csv(PYPCS_SUBMISSIONS_FILE)
    counts = {"draft": 0, "waiting_me": 0, "final": 0}
    for row in rows:
        counts[normalize_status(row.get("status", ""))] += 1
    result = {
        "tabs": [
            {"key": "all", "count": len(rows)},
            *({"key": key, "count": counts[key]} for key in ("draft", "waiting_me", "final")),
        ],
        "total": len(rows),
    }
    email = user_email(user)
    if email:
        owner_index = build_owner_index()
        result["assigned_to_me_count"] = sum(
            1
            for row in rows
            if owned_modules(owner_index, value_to_str(row.get("submission_id", "")), email)
        )
    return result


@router.get("/pypcs/submissions/{submission_id}")
def get_pypcs_submission_detail(
    submission_id: str,
    user: dict | None = Depends(get_optional_user),
):
    target_id = value_to_str(submission_id)

    submissions = read_optional_csv(PYPCS_SUBMISSIONS_FILE)

    submission = None

    for row in submissions:
        if value_to_str(row.get("submission_id", "")) == target_id:
            submission = row
            break

    if not submission:
        raise HTTPException(
            status_code=404,
            detail="PYPCS submission not found.",
        )

    question_rows = read_optional_csv(PYPCS_QUESTIONS_FILE)
    questions_by_id = {}
    for row in question_rows:
        question = normalize_pypcs_question(row)
        if question["question_id"]:
            questions_by_id[question["question_id"]] = question

    mapping_by_pair = {}
    for row in read_optional_csv(PYPCS_QUESTION_MODULE_MAP_FILE):
        mapping = normalize_pypcs_map(row)
        if mapping["visible_default"]:
            mapping_by_pair[
                (mapping["question_id"], mapping["module_key"].casefold())
            ] = mapping

    all_cells = read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
    submission_cells = [
        row
        for row in all_cells
        if value_to_str(row.get("submission_id", "")) == target_id
    ]
    answer_cells = [
        row for row in submission_cells
        if not value_to_str(row.get("module_key", "")).strip()
    ]
    module_cells = [
        row for row in submission_cells
        if value_to_str(row.get("module_key", "")).strip()
    ]
    selected_modules = [
        canonical_module_key(module)
        for module in split_pipe_value(submission.get("selected_modules", ""))
    ]
    visible_questions_by_role = {}
    answers = []
    for row in answer_cells:
        role = value_to_str(row.get("role", ""))
        if role not in visible_questions_by_role:
            visible_result = build_pypcs_visible_questions(
                selected_modules_input=selected_modules,
                role=role or None,
            )
            visible_questions_by_role[role] = {
                item["question_id"]: item for item in visible_result["items"]
            }
        question_id = value_to_str(row.get("question_id", ""))
        question = questions_by_id.get(question_id, {})
        setup = visible_questions_by_role[role].get(question_id, {})
        answers.append(
            {
                "submission_id": value_to_str(row.get("submission_id", "")),
                "question_id": question_id,
                "answer": value_to_str(row.get("answer", "")),
                "display_label": value_to_str(
                    question.get("display_label", "")
                    or question.get("header", "")
                    or question_id
                ),
                "role": role,
                "required": "Y" if setup.get("required", False) else "N",
                "applies_to": setup.get("applies_to", []),
                "field_type": value_to_str(
                    setup.get("field_type", question.get("field_type", ""))
                ),
                "options": question.get("options", []),
                "created_at": value_to_str(row.get("updated_at", "")),
            }
        )

    cells = []

    for row in module_cells:
        question_id = value_to_str(row.get("question_id", ""))
        question = questions_by_id.get(question_id, {})
        module_key = canonical_module_key(row.get("module_key", ""))
        mapping = mapping_by_pair.get((question_id, module_key.casefold()), {})

        cells.append(
            {
                "submission_id": target_id,
                "created_at": value_to_str(submission.get("created_at", "")),
                "submitted_by": value_to_str(submission.get("submitted_by", "")),
                "role": value_to_str(row.get("role", "")),
                "product_name": value_to_str(submission.get("product_name", "")),
                "prodgroup3": value_to_str(submission.get("prodgroup3", "")),
                "operation": value_to_str(submission.get("operation", "")),
                "question_id": question_id,
                "display_label": value_to_str(
                    question.get("display_label", "")
                    or question.get("header", "")
                    or question_id
                ),
                "description": value_to_str(question.get("description", "")),
                "module_key": module_key,
                "answer": value_to_str(row.get("answer", "")),
                "required": "Y" if mapping.get("required", False) else "N",
                "editable": "Y",
                "field_type": value_to_str(question.get("field_type", "")),
                "options": question.get("options", []),
                "applies_to": split_pipe_value(module_key),
                "source_rule": value_to_str(mapping.get("source_rule", "")),
                "updated_at": value_to_str(row.get("updated_at", "")),
                "updated_by": value_to_str(row.get("updated_by", "")),
                "is_general_info": bool(question.get("is_general_info", False)),
                "sort_order": question.get("sort_order", 0),
            }
        )

    module_order = {
        module.casefold(): index for index, module in enumerate(selected_modules)
    }
    cells.sort(
        key=lambda cell: (
            cell.get("sort_order", 0),
            module_order.get(cell["module_key"].casefold(), len(module_order)),
        )
    )

    return {
        "submission": {
            "submission_id": value_to_str(submission.get("submission_id", "")),
            "created_at": value_to_str(submission.get("created_at", "")),
            "submitted_by": value_to_str(submission.get("submitted_by", "")),
            "role": value_to_str(submission.get("role", "")),
            "selected_modules": selected_modules,
            "product_name": value_to_str(submission.get("product_name", "")),
            "prodgroup3": value_to_str(submission.get("prodgroup3", "")),
            "operation": value_to_str(submission.get("operation", "")),
            "answer_count": value_to_str(submission.get("answer_count", "")),
            "status": normalize_status(submission.get("status", "")),
            "previous_id": value_to_str(submission.get("previous_id", "")),
            "updated_at": value_to_str(submission.get("updated_at", "")),
            "versions": matrix_submission_versions(
                submission, submission_cells, question_rows
            ),
        },
        "answer_count": len(answers),
        "answers": answers,
        "cell_count": len(cells),
        "cells": cells,
        "general_info": build_submission_general_info(
            questions_by_id, module_cells, answer_cells, submission, selected_modules
        ),
        "superseded_by": next(
            (
                value_to_str(row.get("submission_id", ""))
                for row in submissions
                if value_to_str(row.get("previous_id", "")) == target_id
            ),
            "",
        ),
        "permissions": submission_permissions(
            user,
            normalize_status(submission.get("status", "")),
            owned_modules(
                build_owner_index(submission_cells),
                target_id,
                user_email(user),
            ),
        ),
        "me_review": me_review_summary(
            submission,
            build_owner_index(submission_cells),
            normalize_status(submission.get("status", "")),
        ),
    }


@router.get("/pypcs/submissions/{submission_id}/history")
def get_pypcs_submission_history(submission_id: str):
    target_id = value_to_str(submission_id)
    rows = [
        row
        for row in read_optional_csv(PYPCS_SUBMISSION_HISTORY_FILE)
        if value_to_str(row.get("submission_id", "")) == target_id
    ]
    rows.sort(key=lambda row: value_to_str(row.get("changed_at", "")), reverse=True)
    return [
        {
            "history_id": value_to_str(row.get("history_id", "")),
            "action": value_to_str(row.get("action", "")),
            "changed_at": value_to_str(row.get("changed_at", "")),
            "changed_by": value_to_str(row.get("changed_by", "")),
            "reason": value_to_str(row.get("reason", "")),
        }
        for row in rows
    ]


def _missing_me_required(
    submission_cells: list[dict[str, str]], modules: list[str]
) -> list[dict[str, str]]:
    """Required ME-role cells still blank in the given modules."""
    questions = {
        question["question_id"]: question
        for question in (
            normalize_pypcs_question(row) for row in read_generic_csv(PYPCS_QUESTIONS_FILE)
        )
        if question["question_id"]
    }
    answers = {
        (
            value_to_str(row.get("question_id", "")),
            canonical_module_key(row.get("module_key", "")).casefold(),
        ): value_to_str(row.get("answer", "")).strip()
        for row in submission_cells
        if value_to_str(row.get("module_key", "")).strip()
    }
    targets = {module.casefold() for module in modules}
    missing = []
    for row in read_generic_csv(PYPCS_QUESTION_MODULE_MAP_FILE):
        mapping = normalize_pypcs_map(row)
        if not (mapping["visible_default"] and mapping["required"]):
            continue
        module_key = canonical_module_key(mapping["module_key"])
        question = questions.get(mapping["question_id"])
        if (
            module_key.casefold() not in targets
            or not question
            or question.get("role", "").strip().upper() != "ME"
        ):
            continue
        if not answers.get((mapping["question_id"], module_key.casefold())):
            missing.append(
                {
                    "question_id": mapping["question_id"],
                    "module_key": module_key,
                    "display_label": question.get("display_label", mapping["question_id"]),
                    "role": "ME",
                }
            )
    return missing


@router.post("/pypcs/submissions/{submission_id}/me-review")
def set_pypcs_me_review(
    submission_id: str,
    req: PYPCSMeReviewRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_product_info_editor),
):
    """Mark (or reopen) the ME review of modules on a waiting_me ticket.

    Owning MEs mark their own modules; admins may mark any owned module on an ME's behalf.
    When the last owned module is marked, the TI submitter is emailed that the ticket is
    ready for the final submit. TI still makes the final submit.
    """
    role = user.get("role")
    if role != ROLE_ADMIN and role not in OWNER_SCOPED_ROLES:
        raise HTTPException(status_code=403, detail={"code": "role_forbidden"})
    target_id = value_to_str(submission_id)
    with locked_files(PYPCS_SUBMISSIONS_FILE, PYPCS_SUBMISSION_CELLS_FILE):
        submission = next(
            (
                row
                for row in read_optional_csv(PYPCS_SUBMISSIONS_FILE)
                if value_to_str(row.get("submission_id", "")) == target_id
            ),
            None,
        )
        if submission is None:
            raise HTTPException(status_code=404, detail="PYPCS submission not found.")
        status = normalize_status(submission.get("status", ""))
        if status != "waiting_me":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "not_waiting_me",
                    "message": "ME review is only open while the ticket is waiting for ME.",
                },
            )
        submission_cells = [
            row
            for row in read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
            if value_to_str(row.get("submission_id", "")) == target_id
        ]
        index = build_owner_index(submission_cells)
        reviewable = review_modules(submission, index)
        if role in OWNER_SCOPED_ROLES:
            owned = {module.casefold() for module in owned_modules(index, target_id, user_email(user))}
            allowed = [module for module in reviewable if module.casefold() in owned]
            if not allowed:
                raise HTTPException(status_code=403, detail={"code": "me_no_owned_modules"})
        else:
            allowed = reviewable
        allowed_by_fold = {module.casefold(): module for module in allowed}
        if req.modules is None:
            requested = list(allowed)
        else:
            requested_keys = [canonical_module_key(module) for module in req.modules]
            outside = sorted(
                {key for key in requested_keys if key.casefold() not in allowed_by_fold}
            )
            if outside or not requested_keys:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "forbidden_modules",
                        "message": "You can only review modules where you are the PdO owner.",
                        "fields": outside,
                    },
                )
            requested = list(
                dict.fromkeys(allowed_by_fold[key.casefold()] for key in requested_keys)
            )
        if not requested:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "no_review_modules",
                    "message": "No module on this ticket has a PdO owner to review.",
                },
            )
        if req.reviewed:
            missing = _missing_me_required(submission_cells, requested)
            if missing:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "message": "Fill the required ME fields before marking the review done.",
                        "missing_required": missing,
                    },
                )

        current = reviewed_modules(submission)
        requested_folded = {module.casefold() for module in requested}
        if req.reviewed:
            current_folded = {module.casefold() for module in current}
            updated = current + [module for module in requested if module.casefold() not in current_folded]
        else:
            updated = [module for module in current if module.casefold() not in requested_folded]
        changed = [
            module
            for module in requested
            if (module.casefold() in {m.casefold() for m in current}) != req.reviewed
        ]
        saved_submission = {**submission, ME_REVIEWED_FIELD: "|".join(updated)}
        after = me_review_summary(saved_submission, index, status)
        # One TI mail per waiting_me cycle: the marker is blank until the mail is queued.
        send_ti_mail = after["complete"] and not value_to_str(
            submission.get(ME_NOTIFIED_FIELD, "")
        ).strip()
        if send_ti_mail:
            saved_submission[ME_NOTIFIED_FIELD] = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        if changed or send_ti_mail:
            headers = read_generic_csv_headers(PYPCS_SUBMISSIONS_FILE)
            upsert_rows_to_csv(
                PYPCS_SUBMISSIONS_FILE,
                "submission_id",
                target_id,
                [saved_submission],
                list(dict.fromkeys([*headers, ME_REVIEWED_FIELD, ME_NOTIFIED_FIELD])),
            )
        if changed:
            record_changes(
                username=user["username"],
                role=role,
                entity_type="product_info",
                entity_id=target_id,
                ticket_label=(
                    f"{value_to_str(submission.get('product_name', ''))} "
                    f"({value_to_str(submission.get('prodgroup3', ''))})"
                ),
                action="me_review",
                request_id=new_request_id(),
                changes=[
                    FieldChange(
                        field="me_review",
                        module_key=module,
                        old_value="pending" if req.reviewed else "done",
                        new_value="done" if req.reviewed else "pending",
                    )
                    for module in changed
                ],
            )

    if send_ti_mail:
        ti_username = value_to_str(submission.get("submitted_by", ""))
        ti_user = find_user(ti_username) or {}
        logger.info("ME review complete for %s; notifying TI %s.", target_id, ti_username)
        background_tasks.add_task(
            notify_me_review_complete,
            submission_id=target_id,
            product_name=value_to_str(submission.get("product_name", "")),
            prodgroup3=value_to_str(submission.get("prodgroup3", "")),
            ti_username=ti_username,
            ti_email=value_to_str(ti_user.get("email", "")),
            modules=after["modules"],
            reviewer_username=user["username"],
        )
    return {"submission_id": target_id, "me_review": after}


@router.delete("/pypcs/submissions/{submission_id}")
def delete_pypcs_submission(
    submission_id: str,
    edit_reason: str | None = None,
    user: dict = Depends(require_ti_or_admin),
):
    target_id = value_to_str(submission_id)
    with locked_files(
        PYPCS_SUBMISSIONS_FILE,
        PYPCS_SUBMISSION_CELLS_FILE,
        PYPCS_SUBMISSION_HISTORY_FILE,
    ):
        submissions = read_optional_csv(PYPCS_SUBMISSIONS_FILE)
        previous_submission = next(
            (
                row
                for row in submissions
                if value_to_str(row.get("submission_id", "")) == target_id
            ),
            None,
        )
        if not previous_submission:
            raise HTTPException(status_code=404, detail="PYPCS submission not found.")
        previous_cells = [
            row
            for row in read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
            if value_to_str(row.get("submission_id", "")) == target_id
        ]
        is_final = normalize_status(previous_submission.get("status", "")) == "final"
        if is_final:
            if user["role"] != "admin":
                raise HTTPException(status_code=403, detail={"code": "admin_required"})
            _append_submission_history(
                previous_submission,
                previous_cells,
                "delete",
                user["username"],
                value_to_str(edit_reason),
            )
        deleted = delete_rows_from_csv(
            PYPCS_SUBMISSIONS_FILE, "submission_id", target_id
        )
        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="PYPCS submission not found.",
            )
        delete_rows_from_csv(PYPCS_SUBMISSION_CELLS_FILE, "submission_id", target_id)
        record_changes(
            username=user["username"],
            role=value_to_str(user.get("role", "")),
            entity_type="product_info",
            entity_id=target_id,
            ticket_label=(
                f"{value_to_str(previous_submission.get('product_name', ''))} "
                f"({value_to_str(previous_submission.get('prodgroup3', ''))})"
            ),
            action="delete",
            request_id=new_request_id(),
            changes=product_info_delete_changes(previous_submission, previous_cells),
        )
        invalidate_product_action_matrix_cache()

    return {"message": "deleted", "submission_id": target_id}


@router.post("/pypcs/submissions/{submission_id}/duplicate", status_code=201)
def duplicate_pypcs_submission(
    submission_id: str,
    user: dict = Depends(require_ti_or_admin),
):
    """Copy a saved draft ticket into a brand-new draft owned by the caller."""
    source_id = value_to_str(submission_id)

    with locked_files(
        PYPCS_SUBMISSIONS_FILE,
        PYPCS_SUBMISSION_CELLS_FILE,
        PYPCS_SUBMISSION_HISTORY_FILE,
    ):
        source_submission = next(
            (
                row
                for row in read_optional_csv(PYPCS_SUBMISSIONS_FILE)
                if value_to_str(row.get("submission_id", "")) == source_id
            ),
            None,
        )

        if not source_submission:
            raise HTTPException(status_code=404, detail="PYPCS submission not found.")

        if normalize_status(source_submission.get("status", "")) != "draft":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "not_draft",
                    "message": "Only saved draft tickets can be duplicated. "
                    "Save the ticket as draft and retry.",
                },
            )

        source_cells = [
            row
            for row in read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)
            if value_to_str(row.get("submission_id", "")) == source_id
        ]

        now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        new_submission_id = str(uuid.uuid4())
        selected_modules_ordered = [
            canonical_module_key(module)
            for module in split_pipe_value(
                source_submission.get("selected_modules", "")
            )
        ]
        product_name = value_to_str(source_submission.get("product_name", ""))
        prodgroup3 = value_to_str(source_submission.get("prodgroup3", ""))

        new_submission = {
            "submission_id": new_submission_id,
            "created_at": now,
            "updated_at": "",
            "submitted_by": user["username"],
            "role": value_to_str(source_submission.get("role", "")),
            "selected_modules": "|".join(selected_modules_ordered),
            "product_name": product_name,
            "prodgroup3": prodgroup3,
            "operation": value_to_str(source_submission.get("operation", "")),
            "answer_count": "",
            "status": "draft",
        }
        new_cells = [
            {
                "submission_id": new_submission_id,
                "question_id": value_to_str(row.get("question_id", "")),
                "module_key": canonical_module_key(row.get("module_key", "")),
                "role": value_to_str(row.get("role", "")),
                "answer": value_to_str(row.get("answer", "")),
                "updated_at": now,
                "updated_by": user["username"],
            }
            for row in source_cells
        ]
        new_submission["answer_count"] = str(len(new_cells))

        submission_headers = [
            "submission_id", "created_at", "updated_at", "submitted_by", "role",
            "selected_modules", "product_name", "prodgroup3", "operation",
            "answer_count", "status",
        ]
        upsert_rows_to_csv(
            PYPCS_SUBMISSIONS_FILE,
            "submission_id",
            new_submission_id,
            [new_submission],
            submission_headers,
        )
        write_rows_to_csv(
            PYPCS_SUBMISSION_CELLS_FILE,
            read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE) + new_cells,
            PYPCS_SUBMISSION_CELL_HEADERS,
        )
        question_rows = read_optional_csv(PYPCS_QUESTIONS_FILE)

        record_changes(
            username=user["username"],
            role=value_to_str(user.get("role", "")),
            entity_type="product_info",
            entity_id=new_submission_id,
            ticket_label=f"{product_name} ({prodgroup3})",
            action="create",
            request_id=new_request_id(),
            changes=[
                FieldChange("duplicated_from", "", source_id, action="create"),
                *product_info_changes(
                    {},
                    new_submission,
                    [],
                    new_cells,
                    creating=True,
                ),
            ],
        )
        invalidate_product_action_matrix_cache()

    return {
        "message": "duplicated",
        "submission_id": new_submission_id,
        "duplicated_from": source_id,
        "created_at": now,
        "updated_at": "",
        "status": "draft",
        "selected_modules": selected_modules_ordered,
        "role": value_to_str(source_submission.get("role", "")),
        "cell_count": len(new_cells),
        "versions": matrix_submission_versions(
            new_submission, new_cells, question_rows
        ),
    }


@router.post("/pypcs/matrix-submission/mail-preview")
def preview_pypcs_matrix_submission_mail(
    req: PYPCSMatrixMailPreviewRequest,
    user: dict = Depends(require_product_info_editor),
):
    """Compose the final-submission mail so the submitter can review and edit it before submitting.

    Returns the derived To/Cc (editable in the review), the fixed admin Bcc copies, and the
    rendered subject and bodies. Nothing is saved or sent.
    """
    if not req.selected_modules:
        raise HTTPException(status_code=400, detail="selected_modules is required.")
    if not req.cells:
        raise HTTPException(status_code=400, detail="cells is required.")

    selected_modules_ordered = []
    selected_modules_seen: set[str] = set()
    for module in req.selected_modules:
        module_key = canonical_module_key(module)
        module_folded = module_key.casefold()
        if module_folded and module_folded not in selected_modules_seen:
            selected_modules_seen.add(module_folded)
            selected_modules_ordered.append(module_key)

    cells = [
        {
            "question_id": value_to_str(cell.question_id),
            "module_key": canonical_module_key(cell.module_key),
            "answer": value_to_str(cell.answer),
        }
        for cell in req.cells
    ]

    stored = next(
        (
            row
            for row in read_optional_csv(PYPCS_SUBMISSIONS_FILE)
            if req.submission_id
            and value_to_str(row.get("submission_id", ""))
            == value_to_str(req.submission_id)
        ),
        None,
    )
    # Mirror the send path: a mail is an "update" when it follows an earlier ticket or the
    # ticket being saved is already final (which turns the save into a linked revision).
    is_revision = bool(stored) and (
        normalize_status(stored.get("status", "")) == "final"
        or bool(value_to_str(stored.get("previous_id", "")))
    )

    def cell_answer(question_id: str) -> str:
        return next(
            (cell["answer"] for cell in cells if cell["question_id"] == question_id), ""
        )

    return build_final_submission_preview(
        cells=cells,
        selected_modules=selected_modules_ordered,
        product_name=value_to_str(req.product_name) or cell_answer("product_name"),
        prodgroup3=value_to_str(req.prodgroup3) or cell_answer("prodgroup3"),
        submitter_username=value_to_str(user.get("username", "")),
        submitter_display_name=value_to_str(user.get("display_name", "")),
        submitter_email=user_email(user),
        is_revision=is_revision,
    )


@router.post("/pypcs/matrix-submission")
def create_pypcs_matrix_submission(
    req: PYPCSMatrixSubmissionRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(require_product_info_editor),
):
    if not req.selected_modules:
        raise HTTPException(
            status_code=400,
            detail="selected_modules is required.",
        )

    if user.get("role") in OWNER_SCOPED_ROLES and req.status not in {"draft", "waiting_me"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "me_cannot_change_status"},
        )

    # Preserve the caller's original module order (not sorted) for column ordering.
    selected_modules_ordered = []
    selected_modules_seen = set()
    for module in req.selected_modules:
        module_key = canonical_module_key(module)
        module_folded = module_key.casefold()
        if module_folded and module_folded not in selected_modules_seen:
            selected_modules_seen.add(module_folded)
            selected_modules_ordered.append(module_key)

    selected_modules = {module.casefold() for module in selected_modules_ordered}

    if not req.cells:
        raise HTTPException(
            status_code=400,
            detail="cells is required.",
        )

    question_rows = read_generic_csv(PYPCS_QUESTIONS_FILE)
    map_rows = read_generic_csv(PYPCS_QUESTION_MODULE_MAP_FILE)

    questions_by_id = {}

    for row in question_rows:
        question = normalize_pypcs_question(row)

        if question["question_id"]:
            questions_by_id[question["question_id"]] = question

    mapping_by_pair = {}
    applicable_pairs = set()
    required_pairs = set()

    for row in map_rows:
        mapping = normalize_pypcs_map(row)

        if not mapping["visible_default"]:
            continue

        question_id = mapping["question_id"]
        module_key = mapping["module_key"]
        pair = (question_id, module_key)

        mapping_by_pair[pair] = mapping
        applicable_pairs.add(pair)

        if mapping["required"]:
            required_pairs.add(pair)

    submitted_cells = []
    submitted_pair_to_answer = {}

    for cell in req.cells:
        question_id = value_to_str(cell.question_id)
        module_key = canonical_module_key(cell.module_key)
        answer = value_to_str(cell.answer)

        if not question_id or not module_key:
            continue

        if module_key.casefold() not in selected_modules:
            raise HTTPException(
                status_code=400,
                detail=f"Cell module {module_key} is not in selected_modules.",
            )

        if question_id not in questions_by_id:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown question_id: {question_id}",
            )

        if (question_id, module_key) not in applicable_pairs:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Question {question_id} is not applicable "
                    f"to module {module_key}."
                ),
            )

        question = questions_by_id[question_id]

        if (
            req.role
            and question.get("role", "").upper()
            != value_to_str(req.role).upper()
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Question {question_id} is not editable "
                    f"for role {req.role}."
                ),
            )

        if question.get("field_type", "").casefold() == "multiselect":
            answer = canonical_multiselect_answer(
                answer,
                question.get("options", []),
                field=question_id,
            )
        elif question_id in EMAIL_LIST_QUESTION_IDS:
            answer = normalize_email_list(answer, field=question_id)
        elif question_id == "operation":
            options_by_module = question.get("options_by_module", {})
            module_options = next(
                (
                    options
                    for key, options in options_by_module.items()
                    if key.casefold() == module_key.casefold()
                ),
                [],
            )
            answer = normalize_operation_answer(answer, module_options)
        elif question_id == IMPLEMENTATION_STAGE_QUESTION_ID:
            options = question.get("options", [])
            matched_option = next(
                (option for option in options if option.casefold() == answer.casefold()),
                None,
            )
            if matched_option is not None:
                answer = matched_option

        mapping = mapping_by_pair.get((question_id, module_key), {})

        submitted_cells.append(
            {
                "question_id": question_id,
                "module_key": module_key,
                "answer": answer,
                "role": question.get("role", ""),
                "required": "Y"
                if (question_id, module_key) in required_pairs
                else "N",
                "field_type": question.get("field_type", ""),
                "applies_to": module_key,
                "source_rule": mapping.get("source_rule", ""),
            }
        )

        submitted_pair_to_answer[(question_id, module_key)] = answer

    # TP name / implementation stage / expected completion date rules. Only non-empty
    # answers are checked. Owner-scoped users (ME / Quality Rep) own only some modules and
    # re-submit stored ME cells from the others, so those modules are left out.
    owned_for_validation: set[str] | None = None
    if user.get("role") in OWNER_SCOPED_ROLES:
        owned_for_validation = _owned_folded_modules_for_save(req, user)

    stage_options = questions_by_id.get(IMPLEMENTATION_STAGE_QUESTION_ID, {}).get(
        "options", []
    )
    invalid_cells: list[dict[str, str]] = []

    for cell in submitted_cells:
        question_id = cell["question_id"]
        answer = cell["answer"]
        if not answer:
            continue

        module_key = cell["module_key"]

        if (
            owned_for_validation is not None
            and module_key.casefold() not in owned_for_validation
        ):
            continue

        message = ""

        if question_id == "tp_name":
            message = tp_name_validation_error(answer, module_key) or ""
        elif question_id == EXPECTED_COMPLETION_DATE_QUESTION_ID:
            if parse_expected_completion_date(answer) is None:
                message = (
                    "Expected completion date must be a valid date in mm/dd/yyyy format."
                )
        elif question_id == IMPLEMENTATION_STAGE_QUESTION_ID and req.status != "draft":
            if stage_options and answer not in stage_options:
                message = (
                    f"Implementation stage must be one of: {', '.join(stage_options)}."
                )

        if message:
            invalid_cells.append(
                {
                    "question_id": question_id,
                    "module_key": module_key,
                    "message": message,
                }
            )

    if invalid_cells:
        messages = sorted({item["message"] for item in invalid_cells})
        raise HTTPException(
            status_code=400,
            detail={
                "message": (
                    messages[0]
                    if len(messages) == 1
                    else "One or more matrix cells have invalid values."
                ),
                "invalid_cells": invalid_cells,
            },
        )

    missing_required = []
    required_roles = _required_roles_for(req.status, user.get("role"))
    answers_to_check = {
        **_stored_answers_outside_scope(req),
        **submitted_pair_to_answer,
    }

    if required_roles:
        for question_id, module_key in required_pairs:
            if module_key.casefold() not in selected_modules:
                continue

            question = questions_by_id.get(question_id)

            if not question:
                continue

            if question.get("role", "").upper() not in required_roles:
                continue

            answer = answers_to_check.get((question_id, module_key), "")

            if not value_to_str(answer):
                missing_required.append(
                    {
                        "question_id": question_id,
                        "module_key": module_key,
                        "display_label": question.get(
                            "display_label",
                            question_id,
                        ),
                        "role": question.get("role", ""),
                    }
                )

        nsb_question = questions_by_id.get("nsb")
        nsb_comment_question = questions_by_id.get("nsb_comment")
        if nsb_question and nsb_comment_question and required_roles:
            for module_key in selected_modules_ordered:
                if ("nsb_comment", module_key) not in applicable_pairs:
                    continue

                if (
                    nsb_question.get("role", "").upper() not in required_roles
                    or nsb_comment_question.get("role", "").upper() not in required_roles
                ):
                    continue

                nsb_answer = value_to_str(
                    answers_to_check.get(("nsb", module_key), "")
                ).strip().upper()
                comment_answer = value_to_str(
                    answers_to_check.get(("nsb_comment", module_key), "")
                ).strip()

                if nsb_answer == "Y" and not comment_answer:
                    missing_required.append(
                        {
                            "question_id": "nsb_comment",
                            "module_key": module_key,
                            "display_label": nsb_comment_question.get(
                                "display_label",
                                "nsb_comment",
                            ),
                            "role": nsb_comment_question.get("role", ""),
                        }
                    )

    if any(item["question_id"] == "product_group_email" for item in missing_required):
        raise HTTPException(
            status_code=422,
            detail={
                "field": "product_group_email",
                "message": f"Product group email is required for {req.status} submission.",
            },
        )

    if missing_required:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Missing required PYPCS matrix cells.",
                "missing_required": missing_required,
            },
        )

    # A final save sends the notification mail, so it must carry the reviewed content: the
    # submitter has to approve the composed mail (and may edit To/Cc) before it can be sent.
    # Checked last so cell errors still surface first, and before the write so nothing is saved.
    if req.status == "final" and not req.mail_reviewed:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "mail_review_required",
                "field": "mail_reviewed",
                "message": "Review the notification mail and confirm it before submitting final.",
            },
        )

    reviewed_to = (
        validate_mail_recipients(req.mail_to, "mail_to") if req.mail_to is not None else None
    )
    reviewed_cc = (
        validate_mail_recipients(req.mail_cc, "mail_cc") if req.mail_cc is not None else None
    )
    if reviewed_to is not None and not reviewed_to:
        raise HTTPException(
            status_code=422,
            detail={"field": "mail_to", "message": "Keep at least one recipient."},
        )

    return _persist_matrix_submission(
        req,
        submitted_cells,
        selected_modules_ordered,
        question_rows,
        user["username"],
        user["role"],
        user.get("email", ""),
        user.get("display_name", ""),
        background_tasks,
        reviewed_to,
        reviewed_cc,
    )
