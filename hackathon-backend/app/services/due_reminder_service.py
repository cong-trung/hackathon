"""Daily expected-completion-date (QS timeline) reminders for PYPCS submissions.

For every active (non-superseded) submission whose ``expected_completion_date``
general-info answer is due within ``QUALITY_MATRIX_DUE_REMINDER_DAYS`` days (default 7),
one reminder email is sent per day. Daily de-duplication reads ``Auth/MailLog.csv``
(``event=timeline_due``) so repeated runs and restarts never mail the same ticket twice
on the same UTC date. Triggered by the API startup loop, the admin endpoint
``POST /admin/reminders/due/run`` and the CLI (``python -m app.services.due_reminder_service``).
"""

import argparse
import logging
import threading
from datetime import date, datetime, timezone
from typing import Any

from app.auth import find_user
from app.config import (
    QUALITY_MATRIX_DUE_REMINDER_DAYS,
    QUALITY_MATRIX_DUE_REMINDER_STATUSES,
)
from app.io.csv_excel import value_to_str
from app.io.generic_csv import read_optional_csv, split_pipe_value
from app.services.notification_service import (
    MAIL_LOG_FILE,
    TIMELINE_DUE_EVENT,
    notify_timeline_due,
)
from app.services.pypcs_service import (
    EXPECTED_COMPLETION_DATE_QUESTION_ID,
    IMPLEMENTATION_STAGE_QUESTION_ID,
    PYPCS_QUESTIONS_FILE,
    PYPCS_SUBMISSION_CELLS_FILE,
    PYPCS_SUBMISSIONS_FILE,
    build_submission_general_info,
    normalize_pypcs_question,
    parse_expected_completion_date,
)
from app.services.submission_history import normalize_status

logger = logging.getLogger(__name__)

_RUN_LOCK = threading.Lock()
_NOTIFIED_STATUSES = frozenset({"sent", "logged", "skipped"})


def _questions_by_id() -> dict[str, dict[str, Any]]:
    return {
        question["question_id"]: question
        for question in (
            normalize_pypcs_question(row)
            for row in read_optional_csv(PYPCS_QUESTIONS_FILE)
        )
        if question["question_id"]
    }


def _general_answers(
    questions_by_id: dict[str, dict[str, Any]],
    submission_cells: list[dict[str, str]],
    submission: dict[str, str],
    selected_modules: list[str],
) -> dict[str, str]:
    """General-info answers of one submission, resolved like the submission detail."""
    module_cells = [
        row for row in submission_cells
        if value_to_str(row.get("module_key", "")).strip()
    ]
    answer_cells = [
        row for row in submission_cells
        if not value_to_str(row.get("module_key", "")).strip()
    ]
    return {
        item["question_id"]: item["answer"]
        for item in build_submission_general_info(
            questions_by_id, module_cells, answer_cells, submission, selected_modules
        )
    }


def find_due_submissions(
    today: date,
    *,
    window_days: int | None = None,
    statuses: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Active submissions whose expected completion date falls within the reminder window."""
    window = QUALITY_MATRIX_DUE_REMINDER_DAYS if window_days is None else window_days
    allowed_statuses = (
        QUALITY_MATRIX_DUE_REMINDER_STATUSES if statuses is None else statuses
    )

    submissions = read_optional_csv(PYPCS_SUBMISSIONS_FILE)
    cells = read_optional_csv(PYPCS_SUBMISSION_CELLS_FILE)

    superseded_ids = {
        value_to_str(row.get("previous_id", ""))
        for row in submissions
        if value_to_str(row.get("previous_id", ""))
    }
    cells_by_submission: dict[str, list[dict[str, str]]] = {}
    for row in cells:
        cells_by_submission.setdefault(
            value_to_str(row.get("submission_id", "")), []
        ).append(row)

    questions_by_id = _questions_by_id()
    due: list[dict[str, Any]] = []
    for submission in submissions:
        submission_id = value_to_str(submission.get("submission_id", ""))
        if not submission_id or submission_id in superseded_ids:
            continue
        status = normalize_status(submission.get("status", ""))
        if status not in allowed_statuses:
            continue
        submission_cells = cells_by_submission.get(submission_id, [])
        selected_modules = split_pipe_value(submission.get("selected_modules", ""))
        general = _general_answers(
            questions_by_id, submission_cells, submission, selected_modules
        )
        due_date = parse_expected_completion_date(
            general.get(EXPECTED_COMPLETION_DATE_QUESTION_ID, "")
        )
        if due_date is None:
            continue
        days_remaining = (due_date - today).days
        if not 0 <= days_remaining <= window:
            continue
        submitter = value_to_str(submission.get("submitted_by", ""))
        user = find_user(submitter) if submitter else None
        submitter_email = (
            value_to_str(user.get("email", ""))
            if user and value_to_str(user.get("status", "")).lower() == "active"
            else ""
        )
        due.append(
            {
                "submission_id": submission_id,
                "status": status,
                "product_name": value_to_str(submission.get("product_name", "")),
                "prodgroup3": value_to_str(submission.get("prodgroup3", "")),
                "selected_modules": selected_modules,
                "cells": submission_cells,
                "implementation_stage": general.get(
                    IMPLEMENTATION_STAGE_QUESTION_ID, ""
                ),
                "expected_completion_date": due_date.strftime("%m/%d/%Y"),
                "days_remaining": days_remaining,
                "submitter_email": submitter_email,
            }
        )
    due.sort(key=lambda item: (item["days_remaining"], item["submission_id"]))
    return due


def notified_submission_ids_for_date(today: date) -> set[str]:
    """Submissions already reminded on this UTC date (a failed attempt retries)."""
    day_prefix = today.isoformat()
    already: set[str] = set()
    for row in read_optional_csv(MAIL_LOG_FILE):
        if value_to_str(row.get("event", "")) != TIMELINE_DUE_EVENT:
            continue
        if value_to_str(row.get("status", "")) not in _NOTIFIED_STATUSES:
            continue
        if not value_to_str(row.get("logged_at", "")).startswith(day_prefix):
            continue
        submission_id = value_to_str(row.get("submission_id", ""))
        if submission_id:
            already.add(submission_id)
    return already


def run_daily_due_reminders(
    today: date | None = None,
    *,
    window_days: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send today's due reminders and return a small summary of what happened."""
    with _RUN_LOCK:
        target_date = today or datetime.now(timezone.utc).date()
        candidates = find_due_submissions(target_date, window_days=window_days)
        already = notified_submission_ids_for_date(target_date)
        pending = [
            item for item in candidates if item["submission_id"] not in already
        ]

        summary: dict[str, Any] = {
            "date": target_date.isoformat(),
            "checked": len(candidates),
            "already_notified": len(candidates) - len(pending),
            "sent": 0,
            "logged": 0,
            "skipped": 0,
            "failed": 0,
            "submission_ids": [],
        }
        if dry_run:
            summary["would_notify"] = [item["submission_id"] for item in pending]
            return summary

        # An explicit date (tests / CLI) stamps the MailLog row with that date so the
        # per-day dedupe stays deterministic.
        logged_at = (
            f"{target_date.isoformat()}T00:00:00+00:00" if today is not None else None
        )
        for item in pending:
            outcome = notify_timeline_due(
                submission_id=item["submission_id"],
                cells=item["cells"],
                selected_modules=item["selected_modules"],
                product_name=item["product_name"],
                prodgroup3=item["prodgroup3"],
                implementation_stage=item["implementation_stage"],
                expected_completion_date=item["expected_completion_date"],
                days_remaining=item["days_remaining"],
                status=item["status"],
                submitter_email=item["submitter_email"],
                logged_at=logged_at,
            )
            summary[outcome] = summary.get(outcome, 0) + 1
            summary["submission_ids"].append(item["submission_id"])
        return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Send the daily expected-completion-date reminders for PYPCS submissions."
    )
    parser.add_argument(
        "--date", help="Run for this UTC date (YYYY-MM-DD); default: today."
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    target = date.fromisoformat(args.date) if args.date else None
    summary = run_daily_due_reminders(target, dry_run=args.dry_run)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
