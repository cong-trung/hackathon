"""Append-only field-level change log stored at Auth/ChangeLog.csv under DATA_DIR.

One row per changed field. Rows written by one save request share a request_id.
The file is created lazily; a missing file reads as empty.
"""

import csv
import io
import logging
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

from fastapi import HTTPException

from app import config
from app.auth import timestamp_now
from app.io.concurrency import append_bytes, locked_files
from app.io.csv_excel import value_to_str
from app.io.generic_csv import split_pipe_value
from app.services.pypcs_service import ACTION_ITEM_HEADERS, canonical_module_key

CHANGE_LOG_HEADERS = [
    "change_id",
    "changed_at",
    "username",
    "role",
    "entity_type",
    "entity_id",
    "ticket_label",
    "action",
    "field",
    "module_key",
    "old_value",
    "new_value",
    "request_id",
]
ENTITY_TYPES = ("product_info", "action_item", "matrix_decision", "user", "option")
ENTITY_TYPE_LABELS = {
    "product_info": "Product Info",
    "action_item": "Action item",
    "matrix_decision": "Matrix",
    "user": "User",
    "option": "Field option",
}
JSON_FEED_VERSION = "https://jsonfeed.org/version/1.1"
FEED_TITLE = "Quality Matrix change log"
FEED_DESCRIPTION = "Field-level change events recorded in the Quality Matrix."
BLANK_VALUE = "(blank)"
MAX_VALUE_LENGTH = 2000
EXPORT_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SECRET_FIELD_MARKERS = ("password", "token", "secret", "hash")
_UTF8_BOM = b"\xef\xbb\xbf"
logger = logging.getLogger(__name__)
_SEARCH_FIELDS = ("ticket_label", "field", "old_value", "new_value")
_ATOM_NS = "http://www.w3.org/2005/Atom"
_DC_NS = "http://purl.org/dc/elements/1.1/"
ET.register_namespace("atom", _ATOM_NS)
ET.register_namespace("dc", _DC_NS)

PRODUCT_INFO_SUBMISSION_FIELDS = (
    "status",
    "selected_modules",
    "product_name",
    "prodgroup3",
    "previous_id",
)
ACTION_ITEM_LOG_FIELDS = tuple(
    header for header in ACTION_ITEM_HEADERS if header not in {"nbr", "updated_at"}
)
MATRIX_DECISION_FIELDS = ("status", "decision_state", "comment")


@dataclass(frozen=True)
class FieldChange:
    field: str
    old_value: str = ""
    new_value: str = ""
    module_key: str = ""
    action: str = ""


@dataclass(frozen=True)
class ChangeFilters:
    entity_type: str = ""
    entity_id: str = ""
    username: str = ""
    q: str = ""
    date_from: str = ""
    date_to: str = ""


def change_log_path() -> Path:
    return config.DATA_DIR / "Auth" / "ChangeLog.csv"


def new_request_id() -> str:
    return str(uuid.uuid4())


def _clip(value: object) -> str:
    return value_to_str(value)[:MAX_VALUE_LENGTH]


def _append_rows(rows: list[dict[str, str]]) -> None:
    """Append audit rows. Failures are logged at ERROR and never raised to the caller.

    The business write has already been committed when this runs; an audit write
    failure must not turn a saved change into a 5xx response.
    """
    path = change_log_path()
    try:
        with locked_files(path):
            is_new = not path.exists() or path.stat().st_size == 0
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=CHANGE_LOG_HEADERS, lineterminator="\r\n")
            if is_new:
                writer.writeheader()
            writer.writerows(rows)
            data = buffer.getvalue().encode("utf-8")
            if is_new:
                data = _UTF8_BOM + data
            append_bytes(path, data)
    except Exception:  # noqa: BLE001 - audit failure must not fail the saved change
        logger.exception("Change log write failed; %d row(s) were not recorded", len(rows))
        return
    try:
        from app.services.change_watch import notify_change_watchers

        notify_change_watchers(rows)
    except Exception:  # noqa: BLE001 - a watch failure must not fail the saved change
        logger.exception("Change watch notification failed after a change-log append")


def record_changes(
    *,
    username: str,
    role: str,
    entity_type: str,
    entity_id: str,
    ticket_label: str,
    action: str,
    request_id: str,
    changes: Iterable[FieldChange],
) -> None:
    """Append one row per change. Values of secret-looking fields are never written."""
    items = list(changes)
    if not items:
        return
    if entity_type not in ENTITY_TYPES:
        raise ValueError(f"Unknown change-log entity type: {entity_type}")
    changed_at = timestamp_now()
    rows = []
    for change in items:
        field = value_to_str(change.field)
        secret = any(marker in field.casefold() for marker in _SECRET_FIELD_MARKERS)
        rows.append(
            {
                "change_id": str(uuid.uuid4()),
                "changed_at": changed_at,
                "username": value_to_str(username),
                "role": value_to_str(role),
                "entity_type": entity_type,
                "entity_id": value_to_str(entity_id),
                "ticket_label": _clip(ticket_label),
                "action": change.action or action,
                "field": field,
                "module_key": value_to_str(change.module_key),
                "old_value": "" if secret else _clip(change.old_value),
                "new_value": "" if secret else _clip(change.new_value),
                "request_id": request_id,
            }
        )
    _append_rows(rows)


def read_change_log() -> list[dict[str, str]]:
    """Read all audit rows without taking the write lock.

    Appends are whole-record writes, so a reader may only see a partially written
    final line. That line has no trailing newline and is skipped.
    """
    path = change_log_path()
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    if raw and not raw.endswith(b"\n"):
        last_newline = raw.rfind(b"\n")
        raw = raw[: last_newline + 1] if last_newline >= 0 else b""
    if raw.startswith(_UTF8_BOM):
        raw = raw[len(_UTF8_BOM):]
    text = raw.decode("utf-8", errors="replace")
    return [dict(row) for row in csv.DictReader(io.StringIO(text, newline=""))]


def has_status_entry(submission_id: str, status: str) -> bool:
    """True when the log already records a product_info status change to `status`."""
    return any(
        row.get("entity_type") == "product_info"
        and value_to_str(row.get("entity_id", "")) == submission_id
        and row.get("field") == "status"
        and value_to_str(row.get("new_value", "")) == status
        for row in read_change_log()
    )


def filter_changes(
    rows: list[dict[str, str]], filters: ChangeFilters
) -> list[dict[str, str]]:
    """Return matching rows newest first (the file is append-only, so reverse order)."""
    needle = filters.q.strip().casefold()
    entity_id = filters.entity_id.strip()
    username = filters.username.strip().casefold()
    result = []
    for row in reversed(rows):
        if filters.entity_type and row.get("entity_type", "") != filters.entity_type:
            continue
        if entity_id and value_to_str(row.get("entity_id", "")) != entity_id:
            continue
        if username and value_to_str(row.get("username", "")).casefold() != username:
            continue
        day = value_to_str(row.get("changed_at", ""))[:10]
        if filters.date_from and day < filters.date_from:
            continue
        if filters.date_to and day > filters.date_to:
            continue
        if needle and not any(
            needle in value_to_str(row.get(field, "")).casefold() for field in _SEARCH_FIELDS
        ):
            continue
        result.append(row)
    return result


def _change_key(field: str, module_key: str) -> str:
    return f"{module_key}::{field}" if module_key else field


def group_events(rows: Iterable[Mapping[str, str]]) -> list[dict[str, object]]:
    """Group change-log rows that share a request_id into one event, keeping first-seen order.

    Rows without a request_id fall back to their change_id so nothing is merged.
    """
    events: list[dict[str, object]] = []
    by_request: dict[str, dict[str, object]] = {}
    for row in rows:
        request_id = value_to_str(row.get("request_id", "")) or value_to_str(
            row.get("change_id", "")
        )
        event = by_request.get(request_id)
        if event is None:
            event = {
                "request_id": request_id,
                "changed_at": value_to_str(row.get("changed_at", "")),
                "username": value_to_str(row.get("username", "")),
                "role": value_to_str(row.get("role", "")),
                "entity_type": value_to_str(row.get("entity_type", "")),
                "entity_id": value_to_str(row.get("entity_id", "")),
                "ticket_label": value_to_str(row.get("ticket_label", "")),
                "action": value_to_str(row.get("action", "")),
                "changes": [],
            }
            by_request[request_id] = event
            events.append(event)
        field = value_to_str(row.get("field", ""))
        module_key = value_to_str(row.get("module_key", ""))
        event["changes"].append(
            {
                "key": _change_key(field, module_key),
                "field": field,
                "module_key": module_key,
                "old_value": value_to_str(row.get("old_value", "")),
                "new_value": value_to_str(row.get("new_value", "")),
                "action": value_to_str(row.get("action", "")),
            }
        )
    return events


def entity_type_label(entity_type: str) -> str:
    return ENTITY_TYPE_LABELS.get(entity_type, entity_type or "Change")


def event_title(event: Mapping[str, object]) -> str:
    username = value_to_str(event.get("username", "")) or "someone"
    label = value_to_str(event.get("ticket_label", "")) or value_to_str(
        event.get("entity_id", "")
    )
    what = entity_type_label(value_to_str(event.get("entity_type", ""))).lower()
    action = value_to_str(event.get("action", "")) or "changed"
    return f"{username} {action} {what}{': ' + label if label else ''}"


def _display_value(value: str) -> str:
    return value if value else BLANK_VALUE


def event_summary_lines(event: Mapping[str, object]) -> list[str]:
    lines = []
    for change in event.get("changes", []):
        field = value_to_str(change.get("field", ""))
        module_key = value_to_str(change.get("module_key", ""))
        location = f"{field} [{module_key}]" if module_key else field
        lines.append(
            f"{location}: {_display_value(value_to_str(change.get('old_value', '')))} -> "
            f"{_display_value(value_to_str(change.get('new_value', '')))}"
        )
    return lines


def event_summary_text(event: Mapping[str, object]) -> str:
    return "\n".join(event_summary_lines(event))


def _rss_date(changed_at: str) -> str:
    try:
        parsed = datetime.fromisoformat(changed_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return format_datetime(parsed.astimezone(timezone.utc), usegmt=True)
    except (TypeError, ValueError):
        return format_datetime(datetime.now(timezone.utc), usegmt=True)


def build_rss_feed(
    events: list[dict[str, object]], *, feed_url: str, home_url: str
) -> bytes:
    """RSS 2.0 document for change events (newest first) as UTF-8 XML bytes."""
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = FEED_TITLE
    ET.SubElement(channel, "link").text = home_url
    ET.SubElement(channel, "description").text = FEED_DESCRIPTION
    ET.SubElement(channel, "language").text = "en"
    ET.SubElement(
        channel,
        f"{{{_ATOM_NS}}}link",
        {"href": feed_url, "rel": "self", "type": "application/rss+xml"},
    )
    if events:
        ET.SubElement(channel, "lastBuildDate").text = _rss_date(
            value_to_str(events[0].get("changed_at", ""))
        )
    for event in events:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = event_title(event)
        ET.SubElement(item, "link").text = home_url
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = value_to_str(
            event.get("request_id", "")
        )
        ET.SubElement(item, "pubDate").text = _rss_date(
            value_to_str(event.get("changed_at", ""))
        )
        ET.SubElement(item, f"{{{_DC_NS}}}creator").text = (
            value_to_str(event.get("username", "")) or "unknown"
        )
        entity_type = value_to_str(event.get("entity_type", ""))
        if entity_type:
            ET.SubElement(item, "category").text = entity_type_label(entity_type)
        ET.SubElement(item, "description").text = event_summary_text(event)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def build_json_feed(
    events: list[dict[str, object]], *, feed_url: str, home_url: str
) -> dict[str, object]:
    """JSON Feed 1.1 document for change events (newest first)."""
    return {
        "version": JSON_FEED_VERSION,
        "title": FEED_TITLE,
        "description": FEED_DESCRIPTION,
        "home_page_url": home_url,
        "feed_url": feed_url,
        "items": [
            {
                "id": value_to_str(event.get("request_id", "")),
                "url": home_url,
                "title": event_title(event),
                "content_text": event_summary_text(event),
                "date_published": value_to_str(event.get("changed_at", "")),
                "authors": [
                    {"name": value_to_str(event.get("username", "")) or "unknown"}
                ],
                "tags": [
                    tag
                    for tag in (
                        value_to_str(event.get("entity_type", "")),
                        value_to_str(event.get("action", "")),
                    )
                    if tag
                ],
            }
            for event in events
        ],
    }


def entity_change_rows(
    rows: Iterable[Mapping[str, str]], entity_type: str, entity_id: str
) -> list[dict[str, str]]:
    """Rows for one entity in file order (oldest first)."""
    return [
        dict(row)
        for row in rows
        if value_to_str(row.get("entity_type", "")) == entity_type
        and value_to_str(row.get("entity_id", "")) == entity_id
    ]


def build_entity_history(rows: list[dict[str, str]]) -> dict[str, object]:
    """Per-version snapshots and field changes for one entity (oldest version first)."""
    events = group_events(rows)
    state: dict[str, str] = {}
    field_meta: dict[str, dict[str, str]] = {}
    versions: list[dict[str, object]] = []
    for number, event in enumerate(events, start=1):
        for change in event["changes"]:
            key = value_to_str(change.get("key", ""))
            state[key] = value_to_str(change.get("new_value", ""))
            field_meta.setdefault(
                key,
                {
                    "key": key,
                    "field": value_to_str(change.get("field", "")),
                    "module_key": value_to_str(change.get("module_key", "")),
                },
            )
        snapshot = [{"key": key, "value": state[key]} for key in sorted(state)]
        versions.append({**event, "version": number, "snapshot": snapshot})
    ticket_label = next(
        (
            value_to_str(version.get("ticket_label", ""))
            for version in reversed(versions)
            if version.get("ticket_label")
        ),
        "",
    )
    first = rows[0] if rows else {}
    last = rows[-1] if rows else {}
    return {
        "entity_type": value_to_str(first.get("entity_type", "")),
        "entity_id": value_to_str(first.get("entity_id", "")),
        "ticket_label": ticket_label,
        "total_changes": len(rows),
        "versions": versions,
        "fields": [field_meta[key] for key in sorted(field_meta)],
        "first_changed_at": value_to_str(first.get("changed_at", "")),
        "last_changed_at": value_to_str(last.get("changed_at", "")),
    }


def compare_versions(
    history: Mapping[str, object], from_version: int, to_version: int
) -> dict[str, object]:
    """Field-level difference between two snapshots of one entity history."""
    versions = history.get("versions", [])
    count = len(versions)
    if not (1 <= from_version <= count) or not (1 <= to_version <= count):
        raise HTTPException(
            status_code=422,
            detail={
                "field": "version",
                "code": "invalid_version",
                "message": f"Versions must be between 1 and {count}.",
            },
        )
    before = {item["key"]: item["value"] for item in versions[from_version - 1]["snapshot"]}
    after = {item["key"]: item["value"] for item in versions[to_version - 1]["snapshot"]}
    meta = {item["key"]: item for item in history.get("fields", [])}
    changes = []
    for key in sorted(set(before) | set(after)):
        old = before.get(key, "")
        new = after.get(key, "")
        if old == new:
            continue
        changes.append(
            {
                **meta.get(key, {"key": key, "field": key, "module_key": ""}),
                "from_value": old,
                "to_value": new,
            }
        )
    return {"from_version": from_version, "to_version": to_version, "changes": changes}


def _is_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _counter_rows(counter: Counter[str]) -> list[dict[str, object]]:
    return [{"key": key, "count": count} for key, count in counter.most_common()]


def _daily_series(by_day: Counter[str], days: int) -> list[dict[str, object]]:
    """Continuous daily counts (oldest first) ending on the latest day seen.

    The range is anchored to the most recent change rather than "today" so the chart
    has no clock/timezone dependency and never shows a trailing run of empty days.
    """
    latest = [key for key in by_day if _is_iso_date(key)]
    if not latest:
        return []
    end = date.fromisoformat(max(latest))
    start = end - timedelta(days=days - 1)
    series = []
    cursor = start
    while cursor <= end:
        key = cursor.isoformat()
        series.append({"date": key, "count": by_day.get(key, 0)})
        cursor += timedelta(days=1)
    return series


def summarize_changes(
    rows: Iterable[dict[str, str]], *, top_users: int = 8, days: int = 30
) -> dict[str, object]:
    """Aggregate change-log rows for the admin dashboard (same rows as the list view)."""
    by_type: Counter[str] = Counter()
    by_action: Counter[str] = Counter()
    by_role: Counter[str] = Counter()
    by_user: Counter[str] = Counter()
    by_day: Counter[str] = Counter()
    user_role: dict[str, str] = {}
    entities: set[tuple[str, str]] = set()
    events: set[str] = set()
    total = 0
    for row in rows:
        total += 1
        entity_type = value_to_str(row.get("entity_type", ""))
        if entity_type:
            by_type[entity_type] += 1
        action = value_to_str(row.get("action", ""))
        if action:
            by_action[action] += 1
        role = value_to_str(row.get("role", ""))
        if role:
            by_role[role] += 1
        username = value_to_str(row.get("username", ""))
        if username:
            by_user[username] += 1
            user_role.setdefault(username, role)
        day = value_to_str(row.get("changed_at", ""))[:10]
        if _is_iso_date(day):
            by_day[day] += 1
        entity_id = value_to_str(row.get("entity_id", ""))
        if entity_type and entity_id:
            entities.add((entity_type, entity_id))
        request_id = value_to_str(row.get("request_id", ""))
        if request_id:
            events.add(request_id)
    return {
        "total": total,
        "events": len(events),
        "users": len(by_user),
        "entities": len(entities),
        "by_type": _counter_rows(by_type),
        "by_action": _counter_rows(by_action),
        "by_role": _counter_rows(by_role),
        "top_users": [
            {"key": username, "role": user_role.get(username, ""), "count": count}
            for username, count in by_user.most_common(top_users)
        ],
        "by_day": _daily_series(by_day, days),
    }


def sanitize_export_value(value: object) -> str:
    """Prefix formula-like values with an apostrophe so spreadsheets do not run them."""
    text = value_to_str(value)
    return "'" + text if text.startswith(EXPORT_FORMULA_PREFIXES) else text


def iter_change_rows_csv(rows: Iterable[dict[str, str]]) -> Iterator[bytes]:
    """Yield the export CSV one row at a time so large exports are not built in memory."""
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=CHANGE_LOG_HEADERS, lineterminator="\r\n", extrasaction="ignore"
    )
    writer.writeheader()
    yield _UTF8_BOM + buffer.getvalue().encode("utf-8")
    for row in rows:
        buffer.seek(0)
        buffer.truncate(0)
        writer.writerow({header: sanitize_export_value(row.get(header, "")) for header in CHANGE_LOG_HEADERS})
        yield buffer.getvalue().encode("utf-8")


def field_changes(
    before: Mapping[str, object],
    after: Mapping[str, object],
    fields: Iterable[str],
    *,
    action: str,
) -> list[FieldChange]:
    """Diff plain field maps. Use an empty before for create and an empty after for delete."""
    changes = []
    for field in fields:
        old = value_to_str(before.get(field, ""))
        new = value_to_str(after.get(field, ""))
        if old != new:
            changes.append(FieldChange(field, old, new, action=action))
    return changes


def matrix_decision_changes(
    before: Mapping[str, object], after: Mapping[str, object]
) -> list[FieldChange]:
    changes = []
    for field in MATRIX_DECISION_FIELDS:
        old = value_to_str(before.get(field, ""))
        new = value_to_str(after.get(field, ""))
        if old == new:
            continue
        action = "status_change" if field == "status" else "update"
        changes.append(FieldChange(field, old, new, action=action))
    return changes


def _submission_value(submission: Mapping[str, object], field: str) -> str:
    if field == "selected_modules":
        return "|".join(
            canonical_module_key(module)
            for module in split_pipe_value(value_to_str(submission.get(field, "")))
        )
    return value_to_str(submission.get(field, "")).strip()


def _module_cells(cells: Iterable[Mapping[str, object]]) -> dict[tuple[str, str], tuple[str, str]]:
    """Map (question_id, casefolded module) to (canonical module, answer); legacy blank-module rows are skipped."""
    result: dict[tuple[str, str], tuple[str, str]] = {}
    for cell in cells:
        question_id = value_to_str(cell.get("question_id", "")).strip()
        module_key = canonical_module_key(cell.get("module_key", ""))
        if not question_id or not module_key:
            continue
        result[(question_id, module_key.casefold())] = (
            module_key,
            value_to_str(cell.get("answer", "")),
        )
    return result


def product_info_changes(
    before_submission: Mapping[str, object],
    after_submission: Mapping[str, object],
    before_cells: Iterable[Mapping[str, object]],
    after_cells: Iterable[Mapping[str, object]],
    *,
    creating: bool = False,
) -> list[FieldChange]:
    changes = []
    for field in PRODUCT_INFO_SUBMISSION_FIELDS:
        old = _submission_value(before_submission, field)
        new = _submission_value(after_submission, field)
        if old == new:
            continue
        if creating:
            action = "create"
        elif field == "status":
            action = "status_change"
        else:
            action = "update"
        changes.append(FieldChange(field, old, new, action=action))

    cell_action = "create" if creating else "update"
    before = _module_cells(before_cells)
    after = _module_cells(after_cells)
    for key in sorted(set(before) | set(after)):
        display_module = (after.get(key) or before.get(key))[0]
        old = before.get(key, ("", ""))[1]
        new = after.get(key, ("", ""))[1]
        if old == new:
            continue
        changes.append(
            FieldChange(key[0], old, new, module_key=display_module, action=cell_action)
        )
    return changes


def product_info_delete_changes(
    submission: Mapping[str, object],
    cells: Iterable[Mapping[str, object]],
) -> list[FieldChange]:
    changes = []
    for field in PRODUCT_INFO_SUBMISSION_FIELDS:
        old = _submission_value(submission, field)
        if old:
            changes.append(FieldChange(field, old, "", action="delete"))
    for (question_id, _folded), (module_key, answer) in sorted(_module_cells(cells).items()):
        if answer:
            changes.append(
                FieldChange(question_id, answer, "", module_key=module_key, action="delete")
            )
    return changes
