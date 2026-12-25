"""Deterministic, read-only analytics helpers for the SOPMOD chat assistant.

Each function returns an ``AnalyticsResult``: a compact exact-fact block that the
chat router injects into the prompt as COMPUTED RESULTS, deterministic citations
that link back to the UI, and suggested follow-ups. Nothing here writes data.
"""

from __future__ import annotations

import csv
import logging
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

_SUBMISSIONS = "QualityMatrix/PYPCS_Submissions.csv"
_CELLS = "QualityMatrix/PYPCS_SubmissionCells.csv"
_ACTION_ITEMS = "View2/PYPCS_ActionItems.csv"
_MODULES = "QualityMatrix/Settings/PYPCS_Modules.csv"
_SOLUTIONS = "GL-MQR/Solution.csv"
_XRB = "XRB.csv"

_EMAIL_SPLIT = re.compile(r"[,;\r\n]+")

_cache: dict[str, tuple[tuple[int, int], list[dict[str, str]]]] = {}
_cache_lock = threading.Lock()


@dataclass
class AnalyticsResult:
    """Exact computed facts for one question, plus deterministic UI metadata."""

    summary: str
    citations: list[dict[str, str]] = field(default_factory=list)
    followups: list[str] = field(default_factory=list)
    owners: list[str] = field(default_factory=list)


def _fold(text: object) -> str:
    folded = unicodedata.normalize("NFKD", str(text or "").casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return folded.replace("đ", "d")


def _col(row: dict[str, str], name: str) -> str:
    value = row.get(name)
    if isinstance(value, str):
        return value
    target = name.casefold()
    for key, item in row.items():
        if (key or "").casefold() == target:
            return item or ""
    return ""


def _split_pipe(value: str) -> list[str]:
    return [part.strip() for part in str(value or "").split("|") if part.strip()]


def _read_table(relative: str) -> list[dict[str, str]]:
    """Read a CSV from DATA_DIR, cached by (mtime_ns, size)."""
    path = Path(DATA_DIR) / relative
    try:
        stat = path.stat()
    except OSError:
        return []
    key = str(path)
    with _cache_lock:
        hit = _cache.get(key)
    if hit and hit[0] == (stat.st_mtime_ns, stat.st_size):
        return hit[1]
    rows: list[dict[str, str]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            for row in csv.DictReader(handle):
                rows.append(
                    {
                        (k or "").lstrip("\ufeff").strip(): (v or "")
                        for k, v in row.items()
                    }
                )
    except Exception:
        logger.warning("chat analytics failed to read %s", path, exc_info=True)
        return []
    with _cache_lock:
        _cache[key] = ((stat.st_mtime_ns, stat.st_size), rows)
    return rows


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _superseded_ids(rows: list[dict[str, str]]) -> set[str]:
    return {
        _col(row, "previous_id").strip()
        for row in rows
        if _col(row, "previous_id").strip()
    }


def _submission_sort_key(row: dict[str, str]) -> tuple[str, str]:
    return (
        _col(row, "updated_at").strip() or _col(row, "created_at").strip(),
        _col(row, "submission_id").strip(),
    )


def _fmt_pct(value: Any) -> str:
    return "n/a" if value is None else f"{value}%"


def find_products(message: str) -> list[tuple[str, str]]:
    """Products (prodgroup3, product_name) mentioned in the message, best first."""
    text = _fold(message)
    if not text.strip():
        return []
    seen: dict[str, tuple[str, str]] = {}
    for row in _read_table(_SUBMISSIONS):
        prodgroup3 = _col(row, "prodgroup3").strip()
        product_name = _col(row, "product_name").strip()
        key = prodgroup3.casefold() or product_name.casefold()
        if key:
            seen.setdefault(key, (prodgroup3, product_name))
    matches: list[tuple[int, tuple[str, str]]] = []
    for prodgroup3, product_name in seen.values():
        best = 0
        for value in (prodgroup3, product_name):
            folded = _fold(value)
            if not folded:
                continue
            if re.search(
                rf"(?<![a-z0-9]){re.escape(folded)}(?![a-z0-9])", text
            ):
                best = max(best, len(folded))
        if best:
            matches.append((best, (prodgroup3, product_name)))
    matches.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in matches]


def module_terms(message: str) -> list[str]:
    """Module keys (or the HDMx group) named in the message."""
    text = _fold(message)
    keys = [
        _col(row, "module_key").strip()
        for row in _read_table(_MODULES)
        if _col(row, "module_key").strip()
    ]
    found = [key for key in keys if _fold(key) in text]
    if "hdmx" in text and not any(key.casefold().startswith("hdmx") for key in found):
        found.append("HDMx")
    return found


def _view3_page(
    module_group: str | None = None, prodgroup3: str | None = None
) -> dict[str, Any]:
    """View 3 matrix page with completion stats (reuses the View 3 service)."""
    from app.services.product_action_matrix_service import get_product_action_matrix_page

    return get_product_action_matrix_page(
        module_group=module_group, prodgroup3=prodgroup3, limit=200
    )


def _owner_index() -> dict[str, dict[str, set[str]]]:
    """submission_id -> module_key -> set of casefolded pdo_owner emails."""
    index: dict[str, dict[str, set[str]]] = {}
    for cell in _read_table(_CELLS):
        if _col(cell, "question_id").strip() != "pdo_owner":
            continue
        submission_id = _col(cell, "submission_id").strip()
        module_key = _col(cell, "module_key").strip()
        emails = {
            part.strip().casefold()
            for part in _EMAIL_SPLIT.split(_col(cell, "answer"))
            if part.strip()
        }
        if submission_id and module_key and emails:
            index.setdefault(submission_id, {}).setdefault(module_key, set()).update(
                emails
            )
    return index


def get_product_360(query: str) -> AnalyticsResult | None:
    """Everything the app knows about one product, joined deterministically."""
    matches = find_products(query)
    if not matches:
        return None
    prodgroup3, product_name = matches[0]
    rows = _read_table(_SUBMISSIONS)
    superseded = _superseded_ids(rows)
    product_rows = [
        row
        for row in rows
        if _fold(_col(row, "prodgroup3")) == _fold(prodgroup3)
        or (product_name and _fold(_col(row, "product_name")) == _fold(product_name))
    ]
    active = [
        row
        for row in product_rows
        if _col(row, "submission_id").strip() not in superseded
    ]
    superseded_rows = [
        row
        for row in product_rows
        if _col(row, "submission_id").strip() in superseded
    ]
    active.sort(key=_submission_sort_key, reverse=True)
    superseded_rows.sort(key=_submission_sort_key, reverse=True)
    ordered_rows = active + superseded_rows
    latest = active[0] if active else (superseded_rows[0] if superseded_rows else None)
    label = product_name or prodgroup3

    lines = [
        f"Product {prodgroup3 or label} ({label}): {len(product_rows)} submission(s), "
        f"{len(active)} active, {len(product_rows) - len(active)} superseded."
    ]
    citations: list[dict[str, str]] = [
        {
            "source": "PYPCS_Submissions",
            "id": _col(row, "submission_id").strip(),
            "label": f"{label} - {_col(row, 'status').strip() or 'submission'}",
            "route": f"/product-info?detail={_col(row, 'submission_id').strip()}",
        }
        for row in ordered_rows[:5]
        if _col(row, "submission_id").strip()
    ]
    owners: list[str] = []

    if latest is not None:
        submission_id = _col(latest, "submission_id").strip()
        lines.append(
            f"Latest active ticket: {submission_id} status={_col(latest, 'status').strip() or 'n/a'} "
            f"updated={_col(latest, 'updated_at').strip() or _col(latest, 'created_at').strip() or 'n/a'} "
            f"answers={_col(latest, 'answer_count').strip() or 'n/a'} "
            f"submitted_by={_col(latest, 'submitted_by').strip() or 'n/a'} "
            f"role={_col(latest, 'role').strip() or 'n/a'} "
            f"modules={', '.join(_split_pipe(_col(latest, 'selected_modules'))) or 'n/a'}."
        )
        if _col(latest, "previous_id").strip():
            lines.append(f"Revision of: {_col(latest, 'previous_id').strip()}.")
        selected = _split_pipe(_col(latest, "selected_modules"))
        reviewed = _split_pipe(_col(latest, "me_reviewed_modules"))
        pending = [m for m in selected if m.casefold() not in {r.casefold() for r in reviewed}]
        lines.append(
            f"ME review: reviewed={', '.join(reviewed) or 'none'}; "
            f"not yet reviewed={', '.join(pending) or 'none'}."
        )
        cells = [
            cell
            for cell in _read_table(_CELLS)
            if _col(cell, "submission_id").strip() == submission_id
        ]
        for question_id in ("implementation_stage", "expected_completion_date"):
            values = [
                _col(cell, "answer").strip()
                for cell in cells
                if _col(cell, "question_id").strip() == question_id
                and _col(cell, "answer").strip()
            ]
            if values:
                lines.append(f"{question_id}: {values[0]}.")
        owner_emails: set[str] = set()
        for cell in cells:
            if _col(cell, "question_id").strip() != "pdo_owner":
                continue
            owner_emails.update(
                part.strip()
                for part in _EMAIL_SPLIT.split(_col(cell, "answer"))
                if part.strip()
            )
        submitted_by = _col(latest, "submitted_by").strip()
        if submitted_by:
            owner_emails.add(submitted_by)
        owners = sorted(owner_emails)
        if owners:
            lines.append(f"Owners/contacts: {', '.join(owners)}.")

    # View 3 completion (reuses the View 3 service; degrades gracefully).
    try:
        page = _view3_page(prodgroup3=prodgroup3 or None)
    except Exception:
        logger.warning("chat analytics: view 3 lookup failed", exc_info=True)
        page = None
    if page and page.get("items"):
        overall = page.get("overall") or {}
        lines.append(
            f"View 3 (Quality Product Matrix): {page.get('total', len(page['items']))} row(s); "
            f"overall completion={_fmt_pct(overall.get('completion_pct'))}, "
            f"proliferation={_fmt_pct(overall.get('proliferation_pct'))}."
        )
        for item in page["items"][:4]:
            completion = item.get("completion") or {}
            lines.append(
                f"  - {item.get('product_name') or label} [{item.get('module_group')}] "
                f"review={item.get('review_status')} "
                f"completion={_fmt_pct(completion.get('pct'))} "
                f"(Yes={completion.get('yes', 0)}, decided={completion.get('decided', 0)}, "
                f"applicable={completion.get('applicable', 0)})."
            )
        citations.append(
            {
                "source": "View3",
                "id": prodgroup3,
                "label": "View 3 - Quality Product Matrix",
                "route": "/quality-product-matrix",
            }
        )

    if len(matches) > 1:
        others = ", ".join(f"{pg} ({name})" for pg, name in matches[1:5])
        lines.insert(0, f"Multiple products matched: {others}. Showing {prodgroup3 or label}.")

    followups = [
        f"What is the ME review status of {prodgroup3 or label}?",
        f"Show the View 3 decisions for {prodgroup3 or label}",
        "Which submissions are due soon?",
    ]
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=citations,
        followups=followups,
        owners=owners,
    )


def query_submissions(
    status: str | None = None,
    module: str | None = None,
    active_only: bool = True,
    limit: int = 12,
    prodgroup3: str | None = None,
) -> AnalyticsResult:
    rows = _read_table(_SUBMISSIONS)
    superseded = _superseded_ids(rows)
    if active_only:
        rows = [
            row
            for row in rows
            if _col(row, "submission_id").strip() not in superseded
        ]
    if status:
        rows = [
            row for row in rows if _col(row, "status").strip().casefold() == status.casefold()
        ]
    if module:
        term = module.casefold()
        rows = [
            row
            for row in rows
            if any(term in part.casefold() for part in _split_pipe(_col(row, "selected_modules")))
        ]
    if prodgroup3:
        target = _fold(prodgroup3)
        rows = [row for row in rows if _fold(_col(row, "prodgroup3")) == target]
    rows.sort(key=_submission_sort_key, reverse=True)
    count = len(rows)
    lines = [
        f"PYPCS submissions matched: {count} "
        f"(active_only={active_only}"
        + (f", status={status}" if status else "")
        + (f", module={module}" if module else "")
        + (f", prodgroup3={prodgroup3}" if prodgroup3 else "")
        + ")."
    ]
    for row in rows[:limit]:
        lines.append(
            f"  - {_col(row, 'submission_id').strip()} | {_col(row, 'product_name').strip()} | "
            f"prodgroup3={_col(row, 'prodgroup3').strip()} | status={_col(row, 'status').strip()} | "
            f"modules={_col(row, 'selected_modules').strip()} | "
            f"updated={_col(row, 'updated_at').strip() or _col(row, 'created_at').strip()}"
        )
    if count > limit:
        lines.append(f"  (showing {limit} of {count})")
    citations = [
        {
            "source": "PYPCS_Submissions",
            "id": _col(row, "submission_id").strip(),
            "label": _col(row, "product_name").strip() or _col(row, "submission_id").strip(),
            "route": f"/product-info?detail={_col(row, 'submission_id').strip()}",
        }
        for row in rows[:limit]
        if _col(row, "submission_id").strip()
    ]
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=citations,
        followups=[
            "How many submission are in final status?",
            "Which submissions are due soon?",
        ],
    )


def _product_module_groups(prodgroup3: str) -> set[str]:
    """Module groups (HDMx_Class -> HDMx) of one product's active submissions."""
    target = _fold(prodgroup3)
    rows = _read_table(_SUBMISSIONS)
    superseded = _superseded_ids(rows)
    groups: set[str] = set()
    for row in rows:
        if _fold(_col(row, "prodgroup3")) != target:
            continue
        if _col(row, "submission_id").strip() in superseded:
            continue
        for part in _split_pipe(_col(row, "selected_modules")):
            key = part.strip()
            if not key:
                continue
            groups.add((key.split("_")[0] if "_" in key else key).casefold())
    return groups


def query_action_items(
    module: str | None = None,
    update_by: str | None = None,
    nbr: str | None = None,
    text: str | None = None,
    limit: int = 12,
    prodgroup3: str | None = None,
) -> AnalyticsResult:
    rows = _read_table(_ACTION_ITEMS)
    if nbr:
        rows = [row for row in rows if _col(row, "nbr").strip() == str(nbr).strip()]
    if module:
        term = module.casefold()
        rows = [row for row in rows if term in _col(row, "module").casefold()]
    if prodgroup3:
        groups = _product_module_groups(prodgroup3)
        rows = [
            row
            for row in rows
            if any(
                _col(row, "module").casefold().startswith(group)
                for group in groups
            )
        ]
    if update_by:
        term = update_by.casefold()
        rows = [row for row in rows if term in _col(row, "update_by").casefold()]
    if text:
        term = _fold(text)
        rows = [
            row
            for row in rows
            if term in _fold(
                " ".join(
                    _col(row, name)
                    for name in ("actionable_item", "reference", "description", "update_by", "module")
                )
            )
        ]
    count = len(rows)
    lines = [
        f"View 2 action items matched: {count}"
        + (f" (module={module})" if module else "")
        + (f" (update_by={update_by})" if update_by else "")
        + (f" (nbr={nbr})" if nbr else "")
        + (f" (prodgroup3={prodgroup3})" if prodgroup3 else "")
        + "."
    ]
    for row in rows[:limit]:
        lines.append(
            f"  - #{_col(row, 'nbr').strip()} | module={_col(row, 'module').strip()} | "
            f"by={_col(row, 'update_by').strip() or 'n/a'} | "
            f"{_col(row, 'actionable_item').strip()} | ref={_col(row, 'reference').strip() or 'n/a'} | "
            f"updated={_col(row, 'updated_at').strip() or 'n/a'}"
        )
    if count > limit:
        lines.append(f"  (showing {limit} of {count})")
    citations = [
        {
            "source": "View2/PYPCS_ActionItems.csv",
            "id": _col(row, "nbr").strip(),
            "label": f"Action item #{_col(row, 'nbr').strip()}",
            "route": "/actionable-items",
        }
        for row in rows[:limit]
        if _col(row, "nbr").strip()
    ]
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=citations,
        followups=[
            "List all HDMx action items",
            "How many action items are there?",
        ],
    )


def query_solutions(module: str | None = None, text: str | None = None, limit: int = 8) -> AnalyticsResult:
    rows = _read_table(_SOLUTIONS)
    if module:
        term = module.casefold()
        rows = [row for row in rows if term in _fold(_col(row, "Module"))]
    if text:
        term = _fold(text)
        rows = [
            row
            for row in rows
            if term in _fold(
                " ".join(_col(row, name) for name in ("ID", "Module", "Solution", "Key Summary"))
            )
        ]
    count = len(rows)
    lines = [f"GL-MQR solutions matched: {count}" + (f" (module={module})" if module else "") + "."]
    for row in rows[:limit]:
        lines.append(
            f"  - ID={_col(row, 'ID').strip()} | module={_col(row, 'Module').strip()} | "
            f"{_col(row, 'Solution').strip()}"
        )
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=[
            {"source": "GL-MQR/Solution.csv", "id": _col(row, "ID").strip(), "label": f"Solution {_col(row, 'ID').strip()}", "route": ""}
            for row in rows[:limit]
        ],
        followups=["Which solutions are marked Excursion Related?"],
    )


def query_view3_matrix(
    module_group: str | None = None, prodgroup3: str | None = None
) -> AnalyticsResult:
    try:
        page = _view3_page(module_group=module_group, prodgroup3=prodgroup3)
    except Exception:
        logger.warning("chat analytics: view 3 matrix unavailable", exc_info=True)
        return AnalyticsResult(
            summary="View 3 matrix is unavailable right now.",
            followups=["How many submissions are there?"],
        )
    overall = page.get("overall") or {}
    items = page.get("items") or []
    lines = [
        f"View 3 (Quality Product Matrix): {page.get('total', len(items))} product rows; "
        f"overall completion={_fmt_pct(overall.get('completion_pct'))}, "
        f"proliferation={_fmt_pct(overall.get('proliferation_pct'))}, "
        f"applicable={overall.get('applicable', 0)}, decided={overall.get('decided', 0)}."
    ]
    ordered = sorted(
        items,
        key=lambda row: (
            (row.get("completion") or {}).get("pct") is None,
            (row.get("completion") or {}).get("pct") or 0,
        ),
    )
    for item in ordered[:8]:
        completion = item.get("completion") or {}
        lines.append(
            f"  - {item.get('product_name')} [{item.get('module_group')}] "
            f"review={item.get('review_status')} completion={_fmt_pct(completion.get('pct'))} "
            f"(Yes={completion.get('yes', 0)}, decided={completion.get('decided', 0)}, "
            f"applicable={completion.get('applicable', 0)})"
        )
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=[
            {
                "source": "View3",
                "id": "",
                "label": "View 3 - Quality Product Matrix",
                "route": "/quality-product-matrix",
            }
        ],
        followups=["Which View 3 rows still need review?", "What is the highest-risk product in View 3?"],
    )


def query_due_submissions(days: int = 7) -> AnalyticsResult:
    try:
        from app.services.due_reminder_service import find_due_submissions

        items = find_due_submissions(date.today(), window_days=days)
    except Exception:
        logger.warning("chat analytics: due submissions lookup failed", exc_info=True)
        items = []
    if not items:
        return AnalyticsResult(
            summary=f"No active submissions have an expected completion date within {days} days.",
            followups=["How many submissions are there?", "What is in my review queue?"],
        )
    lines = [f"Submissions due within {days} days: {len(items)}."]
    for item in items[:10]:
        lines.append(
            f"  - {item.get('product_name')} | {item.get('submission_id')} | "
            f"status={item.get('status')} | due={item.get('expected_completion_date')} "
            f"(in {item.get('days_remaining')} day(s)) | stage={item.get('implementation_stage') or 'n/a'}"
        )
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=[
            {
                "source": "PYPCS_Submissions",
                "id": str(item.get("submission_id") or ""),
                "label": str(item.get("product_name") or ""),
                "route": f"/product-info?detail={item.get('submission_id')}",
            }
            for item in items[:10]
        ],
        followups=["What is in my review queue?", "How many submissions are draft?"],
    )


def query_xrb(
    module: str | None = None,
    status: str | None = None,
    text: str | None = None,
    limit: int = 5,
) -> AnalyticsResult:
    path = Path(DATA_DIR) / _XRB
    if not path.exists():
        return AnalyticsResult(
            summary="XRB.csv is not present in the current data folder; XRB details are unavailable.",
            followups=["What action items exist for HDMx?"],
        )
    csv.field_size_limit(10 * 1024 * 1024)
    matched = 0
    rows: list[dict[str, str]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            for row in csv.DictReader(handle):
                if module and module.casefold() not in _fold(row.get("module_detected", "")):
                    continue
                if status and status.casefold() not in _fold(row.get("excursion_status", "")):
                    continue
                if text and _fold(text) not in _fold(
                    " ".join(
                        str(row.get(name) or "")
                        for name in ("excursion_title", "root_cause_fix_summary", "problem_desc")
                    )
                ):
                    continue
                matched += 1
                if len(rows) < limit:
                    rows.append(row)
    except Exception:
        logger.warning("chat analytics: XRB read failed", exc_info=True)
        return AnalyticsResult(summary="XRB.csv could not be read right now.")
    lines = [f"XRB cases matched: {matched}."]
    for row in rows:
        lines.append(
            f"  - {row.get('excursion_id', '')} | {row.get('excursion_title', '')} | "
            f"status={row.get('excursion_status', '')} | type={row.get('excursion_type', '')} | "
            f"module={row.get('module_detected', '')} | owner={row.get('problem_owner_name', '')} | "
            f"created={row.get('create_date', '')}"
        )
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=[],
        followups=["Show all XRB cases for HDMx", "Which XRB cases are open?"],
    )


def get_my_work_queue(user: dict[str, Any] | None) -> AnalyticsResult:
    email = str((user or {}).get("email") or "").strip().casefold()
    if not email:
        return AnalyticsResult(
            summary=(
                "Your account has no email address, so there is no personal review queue. "
                "Sign in with your Intel account (not guest) to see tickets awaiting your ME review."
            ),
            followups=["Show submissions waiting for ME review", "How many submissions are draft?"],
        )
    index = _owner_index()
    rows = _read_table(_SUBMISSIONS)
    superseded = _superseded_ids(rows)
    waiting = [
        row
        for row in rows
        if _col(row, "submission_id").strip() not in superseded
        and _col(row, "status").strip().casefold() == "waiting_me"
    ]
    items = []
    for row in waiting:
        submission_id = _col(row, "submission_id").strip()
        owned = {
            module
            for module, emails in index.get(submission_id, {}).items()
            if email in emails
        }
        if not owned:
            continue
        reviewed = {m.casefold() for m in _split_pipe(_col(row, "me_reviewed_modules"))}
        pending = sorted(m for m in owned if m.casefold() not in reviewed)
        if pending:
            items.append((row, pending))
    if not items:
        return AnalyticsResult(
            summary=f"No waiting_me tickets have modules owned by {email} pending ME review.",
            followups=["How many submissions are waiting for ME review?"],
        )
    lines = [f"Your ME review queue ({email}): {len(items)} ticket(s)."]
    for row, pending in items[:10]:
        lines.append(
            f"  - {_col(row, 'product_name').strip()} | {_col(row, 'submission_id').strip()} | "
            f"pending modules: {', '.join(pending)}"
        )
    return AnalyticsResult(
        summary="\n".join(lines),
        citations=[
            {
                "source": "PYPCS_Submissions",
                "id": _col(row, "submission_id").strip(),
                "label": _col(row, "product_name").strip(),
                "route": f"/product-info?detail={_col(row, 'submission_id').strip()}",
            }
            for row, _ in items[:10]
        ],
        owners=[email],
        followups=["Which submissions are due soon?"],
    )
