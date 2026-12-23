"""Admin watch rules over the field-level change log (Auth/ChangeWatches.csv).

A watch rule emails one recipient when a new change-log event matches its non-empty
criteria (entity_type, entity_id, username). Rules are managed from the Users page
(Watches tab). `record_changes` calls `notify_change_watchers` after the rows are
appended; notification failures are logged and never fail the save request.
"""

import csv
import io
import logging
import uuid
from collections.abc import Iterable, Mapping

from fastapi import HTTPException

from app import config
from app.auth import find_user, normalize_username, timestamp_now
from app.io.concurrency import atomic_write_bytes, locked_files
from app.io.csv_excel import value_to_str
from app.services import change_log, notification_service

WATCH_FILE = "Auth/ChangeWatches.csv"
WATCH_HEADERS = [
    "watch_id",
    "created_at",
    "created_by",
    "entity_type",
    "entity_id",
    "username",
    "notify_email",
    "active",
    "last_notified_at",
]
MAX_ENTITY_ID = 200
MAX_USERNAME = 128
_UTF8_BOM = b"\xef\xbb\xbf"
logger = logging.getLogger(__name__)


def watch_path():
    return config.DATA_DIR / "Auth" / "ChangeWatches.csv"


def _invalid(field: str, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=422, detail={"field": field, "code": code, "message": message}
    )


def _csv_bytes(rows: list[dict[str, str]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output, fieldnames=WATCH_HEADERS, extrasaction="ignore", lineterminator="\r\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return _UTF8_BOM + output.getvalue().encode("utf-8")


def _read_rows() -> list[dict[str, str]]:
    path = watch_path()
    if not path.exists():
        return []
    raw = path.read_bytes()
    if raw.startswith(_UTF8_BOM):
        raw = raw[len(_UTF8_BOM):]
    text = raw.decode("utf-8", errors="replace")
    return [dict(row) for row in csv.DictReader(io.StringIO(text, newline=""))]


def _write_rows(rows: list[dict[str, str]]) -> None:
    path = watch_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, _csv_bytes(rows))


def list_watches() -> list[dict[str, str]]:
    """All watch rules, newest first (the file is append-only until edited)."""
    return [dict(row) for row in reversed(_read_rows())]


def create_watch(
    *,
    created_by: str,
    entity_type: str = "",
    entity_id: str = "",
    username: str = "",
    notify_email: str = "",
) -> dict[str, str]:
    """Validate and append one watch rule; the recipient defaults to the creator's email."""
    entity_type = value_to_str(entity_type).strip()
    entity_id = value_to_str(entity_id).strip()
    username = normalize_username(value_to_str(username))
    email_raw = value_to_str(notify_email).strip()

    if entity_type and entity_type not in change_log.ENTITY_TYPES:
        raise _invalid(
            "entity_type",
            "invalid_entity_type",
            f"Values must be one of: {', '.join(change_log.ENTITY_TYPES)}.",
        )
    if len(entity_id) > MAX_ENTITY_ID:
        raise _invalid(
            "entity_id", "invalid_entity_id", f"Keep the entity ID to {MAX_ENTITY_ID} characters."
        )
    if len(username) > MAX_USERNAME:
        raise _invalid(
            "username", "invalid_username", f"Keep the username to {MAX_USERNAME} characters."
        )
    if not (entity_type or entity_id or username):
        raise _invalid(
            "scope",
            "empty_scope",
            "Set at least one of entity type, entity ID, or username.",
        )
    if email_raw:
        email = notification_service._recipient_address(email_raw)
        if not email:
            raise _invalid(
                "notify_email",
                "invalid_email",
                "Enter an email address in an allowed mail domain.",
            )
    else:
        creator = find_user(created_by) or {}
        email = notification_service._recipient_address(
            value_to_str(creator.get("email", ""))
        )
        if not email:
            raise _invalid(
                "notify_email",
                "email_required",
                "Enter a notification email; your account has no usable email.",
            )
    row = {
        "watch_id": str(uuid.uuid4()),
        "created_at": timestamp_now(),
        "created_by": value_to_str(created_by),
        "entity_type": entity_type,
        "entity_id": entity_id,
        "username": username,
        "notify_email": email,
        "active": "true",
        "last_notified_at": "",
    }
    with locked_files(watch_path()):
        rows = _read_rows()
        rows.append(row)
        _write_rows(rows)
    return row


def set_watch_active(watch_id: str, active: bool) -> dict[str, str] | None:
    """Flip a rule's active flag; returns the updated row or None when it does not exist."""
    with locked_files(watch_path()):
        rows = _read_rows()
        target = next((row for row in rows if row.get("watch_id") == watch_id), None)
        if target is None:
            return None
        target["active"] = "true" if active else "false"
        _write_rows(rows)
    return dict(target)


def delete_watch(watch_id: str) -> bool:
    """Remove a rule; True when one row was removed."""
    with locked_files(watch_path()):
        rows = _read_rows()
        kept = [row for row in rows if row.get("watch_id") != watch_id]
        if len(kept) == len(rows):
            return False
        _write_rows(kept)
    return True


def watch_matches(watch: Mapping[str, str], event: Mapping[str, object]) -> bool:
    """True when an event satisfies every non-empty criterion of an active rule."""
    if value_to_str(watch.get("active", "")).strip().casefold() != "true":
        return False
    entity_type = value_to_str(watch.get("entity_type", "")).strip()
    entity_id = value_to_str(watch.get("entity_id", "")).strip()
    username = normalize_username(value_to_str(watch.get("username", "")))
    if not (entity_type or entity_id or username):
        return False
    if entity_type and value_to_str(event.get("entity_type", "")) != entity_type:
        return False
    if entity_id and value_to_str(event.get("entity_id", "")) != entity_id:
        return False
    if username and value_to_str(event.get("username", "")).strip().casefold() != username:
        return False
    return True


def _touch_last_notified(watch_id: str, notified_at: str) -> None:
    with locked_files(watch_path()):
        rows = _read_rows()
        for row in rows:
            if row.get("watch_id") == watch_id:
                row["last_notified_at"] = notified_at
                _write_rows(rows)
                return


def notify_change_watchers(rows: Iterable[Mapping[str, str]]) -> int:
    """Email every active watch rule matching a newly appended event; returns emails sent.

    One email is sent per matching rule per event (a save request is one event even when
    it touched several fields). Never raises: the business write already succeeded.
    """
    try:
        items = [dict(row) for row in rows]
        if not items:
            return 0
        watches = _read_rows()
        if not watches:
            return 0
        sent = 0
        for event in change_log.group_events(items):
            for watch in watches:
                if not watch_matches(watch, event):
                    continue
                transport = notification_service.notify_watch_event(watch=watch, event=event)
                if not transport:
                    continue
                sent += 1
                try:
                    _touch_last_notified(
                        watch.get("watch_id", ""),
                        value_to_str(event.get("changed_at", "")) or timestamp_now(),
                    )
                except Exception:  # noqa: BLE001 - a bookkeeping failure must not stop other watches
                    logger.exception("Could not record last_notified_at for watch %s", watch.get("watch_id", ""))
        return sent
    except Exception:  # noqa: BLE001 - watch notification must never fail the saved change
        logger.exception("Change watch notification failed")
        return 0
