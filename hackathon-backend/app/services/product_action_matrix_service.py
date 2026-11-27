"""Build and persist the merged PYPCS product/action matrix."""

import csv
import copy
import io
import re
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from fastapi import HTTPException

from app.config import DATA_DIR, EVIDENCE_DIR
from app.io.csv_excel import value_to_str
from app.io.concurrency import locked_files, record_version
from app.io.generic_csv import read_generic_csv, write_rows_to_csv, safe_int, split_options
from app.io.table_filters import split_filter_terms
from app.services.pypcs_service import (
    PYPCS_ACTION_ITEMS_FILE,
    PYPCS_MODULES_FILE,
    PYPCS_QUESTIONS_FILE,
    PYPCS_SUBMISSION_CELLS_FILE,
    PYPCS_SUBMISSIONS_FILE,
    canonical_multiselect_answer,
    canonical_module_group,
    canonical_module_key,
    normalize_pypcs_module,
)

PRODUCT_ACTION_DECISIONS_FILE = "View3/PYPCS_ProductActionDecisions.csv"
PRODUCT_ATTRIBUTES = [
    "package",
    "bare_die_lid",
    "foveros",
    "segment",
    "fab_technology",
    "xvi_tool_type",
    "lts_ball",
    "hdmx_ap_pan",
]
ATTRIBUTE_QUESTION_IDS = PRODUCT_ATTRIBUTES + ["product_name", "prodgroup3"]

# Product-type dimensions (View 2 action applicability fields) the check layer uses to decide
# whether an action applies to a product at all. Kept to these two on purpose: their
# vocabularies are controlled (BGA/LGA..., Bare die/Lidded) whereas e.g. segment mixes
# "Mobile" with "Client mobile" and would produce false non-applicables.
PRODUCT_TYPE_FIELDS = ("package", "bare_die_lid")
PRODUCT_TYPE_LABELS = {"package": "package", "bare_die_lid": "bare die / lid"}
# Applicability values that leave an action open rather than restricting it.
OPEN_APPLICABILITY_VALUES = frozenset({"all", "multiple", "n/a"})
DECISION_FIELDS = ["status", "decision_state", "comment", "evidence", "updated_by", "updated_at"]
DECISION_STATUSES = ("Yes", "Pending", "NoGo", "NA")
# Decisions saved before the Yes/Pending/No Go rename (see the legacy status legend).
LEGACY_STATUS_MAP = {
    "Y": "Yes",
    "N": "Pending",
    "NA": "NA",
    "N-Reviewed": "NoGo",
    "N-reviewed": "NoGo",
}
PRODUCT_ACTION_DECISION_KEY_HEADERS = ["product_key", "module_group", "action_nbr"]
PRODUCT_ACTION_DECISION_LABEL_HEADERS = [
    "product_name",
    "prodgroup3",
    "event_id",
    "actionable_item",
]
PRODUCT_ACTION_DECISION_HEADERS = [
    *PRODUCT_ACTION_DECISION_KEY_HEADERS,
    *DECISION_FIELDS,
    *PRODUCT_ACTION_DECISION_LABEL_HEADERS,
]
PRODUCT_ACTION_MATRIX_HEADERS = [
    "product_key",
    "product_name",
    "prodgroup3",
    "module_group",
    "module_keys",
    "submission_id",
    "submission_status",
    "submission_updated_at",
    "operations",
    "package",
    "bare_die_lid",
    "foveros",
    "segment",
    "fab_technology",
    "xvi_tool_type",
    "lts_ball",
    "hdmx_ap_pan",
    "action_nbr",
    "event_id",
    "actionable_item",
    "reference",
    "action_package",
    "suggested_status",
    "suggested_comment",
    "status",
    "decision_state",
    "comment",
    "updated_by",
    "updated_at",
]
_MATRIX_INPUT_FILES = (
    PYPCS_MODULES_FILE,
    PYPCS_SUBMISSIONS_FILE,
    PYPCS_SUBMISSION_CELLS_FILE,
    PRODUCT_ACTION_DECISIONS_FILE,
    PYPCS_ACTION_ITEMS_FILE,
)
_CACHE_LOCK = threading.RLock()
_CACHE_FINGERPRINT: tuple[tuple[str, int | None, int | None], ...] | None = None
_CACHED_MATRIX: dict[str, Any] | None = None
_CACHED_AT: str | None = None


def _input_fingerprint() -> tuple[tuple[str, int | None, int | None], ...]:
    fingerprint = []
    for file_name in _MATRIX_INPUT_FILES:
        path = DATA_DIR / file_name
        try:
            stat = path.stat()
        except FileNotFoundError:
            fingerprint.append((str(path.resolve()), None, None))
        else:
            fingerprint.append((str(path.resolve()), stat.st_mtime_ns, stat.st_size))
    return tuple(fingerprint)


def invalidate_product_action_matrix_cache() -> None:
    global _CACHE_FINGERPRINT, _CACHED_MATRIX, _CACHED_AT
    with _CACHE_LOCK:
        _CACHE_FINGERPRINT = None
        _CACHED_MATRIX = None
        _CACHED_AT = None


def _split_values(value: Any) -> list[str]:
    text = value_to_str(value)
    return [part.strip() for part in re.split(r"[|,]", text) if part.strip()]


def _pipe_values(value: Any) -> list[str]:
    text = value_to_str(value)
    return [part.strip() for part in text.split("|") if part.strip()]


def _constraining_values(values: list[str]) -> list[str]:
    """Applicability values that actually restrict an action (All / NA / Multiple / blank do not)."""
    folded = [value.casefold() for value in values]
    if not folded or any(value in OPEN_APPLICABILITY_VALUES for value in folded):
        return []
    if all(value == "na" for value in folded):
        return []
    return values


def _value_matches(have: str, want: str) -> bool:
    """True when a product value satisfies an action value.

    Word matching (not just equality) keeps free-text product answers such as
    "LGA/ BGA" or "LGA (for AHMT, Class) and BGA (for fuse, EQA)" usable. It can only
    ever over-match, which leaves a cell Pending instead of wrongly forcing NA.
    """
    if have.casefold() == want.casefold():
        return True
    return re.search(rf"\b{re.escape(want)}\b", have, re.IGNORECASE) is not None


def product_type_verdict(
    attributes: Mapping[str, Any], action: Mapping[str, Any]
) -> tuple[str, str]:
    """Check layer: does this action apply to a product of this type?

    Returns (verdict, reason) with verdict "na" the moment a product-type field rules the
    action out, "applies" when at least one field matched and none contradicted, and
    "unknown" when the action is open on every field or the product does not state a value.
    """
    verdict = "unknown"
    reasons: list[str] = []
    for field in PRODUCT_TYPE_FIELDS:
        wanted = _constraining_values(_pipe_values(action.get(field, "")))
        if not wanted:
            continue
        have = [
            value
            for value in _pipe_values(attributes.get(field, ""))
            if value.casefold() not in OPEN_APPLICABILITY_VALUES | {"na"}
        ]
        if not have:
            continue
        label = PRODUCT_TYPE_LABELS[field]
        matched = next(
            (value for value in have if any(_value_matches(value, want) for want in wanted)), ""
        )
        if not matched:
            return "na", f"{label} {'|'.join(have)} not in {'|'.join(wanted)}"
        verdict = "applies"
        reasons.append(f"{label} {'|'.join(have)} in {'|'.join(wanted)}")
    return verdict, "; ".join(reasons)


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _product_key(prodgroup3: str, product_name: str) -> str:
    return f"{prodgroup3.strip().lower()}||{product_name.strip().lower()}"


def _action_modules(action: dict[str, str]) -> list[str]:
    return _dedupe(
        [canonical_module_group(module) for module in _pipe_values(action.get("module", ""))]
    )


def _decision_values(row: dict[str, str]) -> dict[str, str]:
    decision = {field: value_to_str(row.get(field, "")) for field in DECISION_FIELDS}
    decision["status"] = LEGACY_STATUS_MAP.get(decision["status"], decision["status"])
    if not decision["decision_state"] and any(
        decision[field] for field in DECISION_FIELDS if field != "decision_state"
    ):
        decision["decision_state"] = "final"
    return decision


def _module_catalog() -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    modules = [normalize_pypcs_module(row) for row in read_generic_csv(PYPCS_MODULES_FILE)]
    modules.sort(key=lambda item: item["sort_order"])
    by_key = {item["module_key"].casefold(): item for item in modules if item["module_key"]}
    group_order: dict[str, int] = {}
    for module in modules:
        key = canonical_module_key(module["module_key"])
        if not key:
            continue
        group = "HDMx" if key.casefold().startswith("hdmx_") else key
        group_order.setdefault(group, module["sort_order"])
    return by_key, group_order


def _group_for_module(module_key: str, modules_by_key: dict[str, dict[str, Any]]) -> str:
    module_key = canonical_module_key(module_key)
    if module_key.casefold().startswith("hdmx_"):
        return "HDMx"
    module = modules_by_key.get(module_key.casefold())
    return module["module_key"] if module else module_key


def _decision_index(rows: list[dict[str, str]]) -> dict[tuple[str, str, str], dict[str, str]]:
    result = {}
    for row in rows:
        key = (
            value_to_str(row.get("product_key", "")),
            canonical_module_group(row.get("module_group", "")),
            value_to_str(row.get("action_nbr", "")),
        )
        if all(key):
            result[key] = _decision_values(row)
    return result


def _action_rows() -> list[dict[str, str]]:
    actions = read_generic_csv(PYPCS_ACTION_ITEMS_FILE)
    actions.sort(key=lambda row: safe_int(row.get("nbr", "")))
    return actions


def _module_group_build(actions: list[dict[str, str]]) -> tuple[
    list[dict[str, Any]],
    list[dict[str, str]],
    set[tuple[str, str, str]],
]:
    modules_by_key, group_order = _module_catalog()
    prodgroup3_question = next(
        (
            row
            for row in read_generic_csv(PYPCS_QUESTIONS_FILE)
            if value_to_str(row.get("question_id", "")) == "prodgroup3"
        ),
        {},
    )
    prodgroup3_options = split_options(prodgroup3_question.get("options", ""))

    def canonical_prodgroup3(value: Any) -> str:
        return canonical_multiselect_answer(
            value,
            prodgroup3_options,
            strict=False,
            allow_bare_other=True,
        )

    submissions = read_generic_csv(PYPCS_SUBMISSIONS_FILE)
    cells = read_generic_csv(PYPCS_SUBMISSION_CELLS_FILE)
    cells_by_submission: dict[str, dict[tuple[str, str], list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    answers_by_submission: dict[str, dict[str, str]] = defaultdict(dict)
    for cell in cells:
        submission_id = value_to_str(cell.get("submission_id", ""))
        question_id = value_to_str(cell.get("question_id", ""))
        module_key = canonical_module_key(cell.get("module_key", "")).casefold()
        answer = value_to_str(cell.get("answer", ""))
        if answer:
            if module_key:
                cells_by_submission[submission_id][(question_id, module_key)].append(answer)
            else:
                answers_by_submission[submission_id][question_id] = answer

    latest_by_product: dict[str, dict[str, str]] = {}
    for submission in submissions:
        product_name = value_to_str(submission.get("product_name", ""))
        prodgroup3 = canonical_prodgroup3(submission.get("prodgroup3", ""))
        if not product_name and not prodgroup3:
            continue
        key = _product_key(prodgroup3, product_name)
        existing = latest_by_product.get(key)
        timestamp = value_to_str(submission.get("updated_at", "")) or value_to_str(
            submission.get("created_at", "")
        )
        previous_timestamp = (
            value_to_str(existing.get("updated_at", ""))
            or value_to_str(existing.get("created_at", ""))
            if existing
            else ""
        )
        if existing is None or timestamp >= previous_timestamp:
            latest_by_product[key] = submission

    products_by_group: dict[str, list[tuple[str, dict[str, str], list[str]]]] = defaultdict(list)
    for product_key, submission in latest_by_product.items():
        selected_keys = _dedupe(
            [
                canonical_module_key(module)
                for module in _split_values(submission.get("selected_modules", ""))
            ]
        )
        module_keys_by_group: dict[str, list[str]] = defaultdict(list)
        for module_key in selected_keys:
            module_group = _group_for_module(module_key, modules_by_key)
            module_keys_by_group[module_group].append(module_key)
            if module_group not in group_order:
                module_order = modules_by_key.get(module_key.casefold(), {}).get("sort_order", 9999)
                group_order[module_group] = module_order
        for module_group, module_keys in module_keys_by_group.items():
            module_keys.sort(
                key=lambda key: modules_by_key.get(key.casefold(), {}).get(
                    "sort_order", 9999
                )
            )
            products_by_group[module_group].append((product_key, submission, module_keys))

    ordered_groups = sorted(group_order, key=lambda group: (group_order[group], group.casefold()))
    flat_rows: list[dict[str, str]] = []
    group_counts: dict[str, int] = {}
    for module_group in ordered_groups:
        group_products = products_by_group.get(module_group, [])
        tagged_product_keys: set[str] = set()
        group_products.sort(
            key=lambda item: (
                value_to_str(item[1].get("product_name", "")).casefold(),
                item[0],
            )
        )
        for product_key, submission, module_keys in group_products:
            submission_id = value_to_str(submission.get("submission_id", ""))
            product_cells = cells_by_submission.get(submission_id, {})
            legacy_answers = answers_by_submission.get(submission_id, {})

            def cell_values(question_id: str) -> list[str]:
                values = []
                for module_key in module_keys:
                    values.extend(
                        product_cells.get((question_id, module_key.casefold()), [])
                    )
                return values

            def attribute_value(question_id: str) -> str:
                for answer in cell_values(question_id):
                    if answer.strip():
                        return answer.strip()
                legacy = value_to_str(legacy_answers.get(question_id, ""))
                if legacy:
                    return legacy
                return value_to_str(submission.get(question_id, ""))

            operations = []
            for operation_answer in cell_values("operation"):
                operations.extend(_pipe_values(operation_answer))
            if not operations:
                operations = _pipe_values(legacy_answers.get("operation", ""))
            if not operations:
                operations = _pipe_values(submission.get("operation", ""))
            operations = _dedupe(operations)

            attributes = {field: attribute_value(field) for field in PRODUCT_ATTRIBUTES}
            product_name = attribute_value("product_name")
            prodgroup3 = canonical_prodgroup3(attribute_value("prodgroup3"))
            for action in actions:
                if module_group not in _action_modules(action):
                    continue
                action_package_text = "|".join(_pipe_values(action.get("package", "")))
                # Check layer: the product type decides whether the action applies at all.
                verdict, verdict_reason = product_type_verdict(attributes, action)
                suggestion_status = {"na": "NA", "applies": "Y"}.get(verdict, "")
                suggestion_comment = f"Auto: {verdict_reason}" if verdict_reason else ""

                flat_row = {
                    "product_key": product_key,
                    "product_name": product_name,
                    "prodgroup3": prodgroup3,
                    "module_group": module_group,
                    "module_keys": "|".join(module_keys),
                    "submission_id": submission_id,
                    "submission_status": value_to_str(submission.get("status", "")) or "final",
                    "submission_updated_at": value_to_str(submission.get("updated_at", ""))
                    or value_to_str(submission.get("created_at", "")),
                    "operations": "|".join(operations),
                    **attributes,
                    "action_nbr": value_to_str(action.get("nbr", "")),
                    "event_id": value_to_str(action.get("event_id", "")),
                    "actionable_item": value_to_str(action.get("actionable_item", "")),
                    "reference": value_to_str(action.get("reference", "")),
                    "action_package": action_package_text,
                    "suggested_status": suggestion_status,
                    "suggested_comment": suggestion_comment,
                    **{field: "" for field in DECISION_FIELDS},
                }
                flat_rows.append(flat_row)
                tagged_product_keys.add(product_key)
        group_counts[module_group] = len(tagged_product_keys)

    previous_rows = read_generic_csv(PRODUCT_ACTION_DECISIONS_FILE)
    previous_decisions = _decision_index(previous_rows)
    current_keys = set()
    for row in flat_rows:
        key = (row["product_key"], row["module_group"], row["action_nbr"])
        current_keys.add(key)
        row.update(previous_decisions.get(key, {}))
    active_keys = set(current_keys)

    for row in previous_rows:
        key = (
            value_to_str(row.get("product_key", "")),
            canonical_module_group(row.get("module_group", "")),
            value_to_str(row.get("action_nbr", "")),
        )
        has_decision = any(value_to_str(row.get(field, "")) for field in DECISION_FIELDS)
        if all(key) and key not in current_keys and has_decision:
            preserved = {header: "" for header in PRODUCT_ACTION_MATRIX_HEADERS}
            preserved.update(
                {
                    header: value_to_str(row.get(header, ""))
                    for header in (
                        "product_key", "module_group", "action_nbr", "product_name",
                        "prodgroup3", "event_id", "actionable_item",
                    )
                }
            )
            preserved["module_group"] = canonical_module_group(
                preserved["module_group"]
            )
            preserved.update(_decision_values(row))
            flat_rows.append(preserved)

    groups = [
        {"key": group, "label": group, "product_count": group_counts.get(group, 0)}
        for group in ordered_groups
        if products_by_group.get(group)
    ]
    return groups, flat_rows, active_keys


def _build_product_action_matrix() -> dict[str, Any]:
    action_rows = _action_rows()
    module_groups, flat_rows, active_keys = _module_group_build(action_rows)
    active_rows = [
        row
        for row in flat_rows
        if (row["product_key"], row["module_group"], row["action_nbr"])
        in active_keys
    ]
    actions = []
    for action in action_rows:
        actions.append(
            {
                "nbr": safe_int(action.get("nbr", "")),
                "event_id": value_to_str(action.get("event_id", "")),
                "actionable_item": value_to_str(action.get("actionable_item", "")),
                "reference": value_to_str(action.get("reference", "")),
                "package": _pipe_values(action.get("package", "")),
                "modules": _action_modules(action),
            }
        )
    return {
        "module_groups": module_groups,
        "actions": actions,
        "rows": active_rows,
        "flat_rows": flat_rows,
    }


def build_product_action_matrix(readonly: bool = False) -> dict[str, Any]:
    """Return the built matrix; readonly=True returns the shared cached object (do not mutate)."""
    global _CACHE_FINGERPRINT, _CACHED_MATRIX, _CACHED_AT
    with _CACHE_LOCK:
        while True:
            fingerprint = _input_fingerprint()
            if fingerprint == _CACHE_FINGERPRINT and _CACHED_MATRIX is not None:
                return _CACHED_MATRIX if readonly else copy.deepcopy(_CACHED_MATRIX)
            built = _build_product_action_matrix()
            if fingerprint == _input_fingerprint():
                _CACHE_FINGERPRINT = fingerprint
                _CACHED_MATRIX = copy.deepcopy(built)
                _CACHED_AT = matrix_timestamp()
                return _CACHED_MATRIX if readonly else built


def _api_row(rows: list[dict[str, str]]) -> dict[str, Any]:
    first = rows[0]
    cells = {}
    for row in rows:
        decision = _decision_values(row)
        suggested_status = value_to_str(row.get("suggested_status", ""))
        not_applicable = suggested_status == "NA"
        # The check layer fills NA for anything the product type rules out, unless a human
        # already decided the cell (a saved decision always wins).
        status = decision["status"] or ("NA" if not_applicable else "")
        cells[value_to_str(row.get("action_nbr", ""))] = {
            "status": status,
            "comment": decision["comment"],
            "evidence": _pipe_values(decision["evidence"]),
            "decision_state": decision["decision_state"],
            "suggested_status": suggested_status,
            "suggested_comment": value_to_str(row.get("suggested_comment", "")),
            "not_applicable": not_applicable,
            "updated_by": value_to_str(row.get("updated_by", "")),
            "updated_at": value_to_str(row.get("updated_at", "")),
            "version": record_version(_decision_values(row)),
        }
    return {
        "product_key": value_to_str(first.get("product_key", "")),
        "product_name": value_to_str(first.get("product_name", "")),
        "prodgroup3": value_to_str(first.get("prodgroup3", "")),
        "module_group": canonical_module_group(first.get("module_group", "")),
        "module_keys": [
            canonical_module_key(module)
            for module in _pipe_values(first.get("module_keys", ""))
        ],
        "submission_id": value_to_str(first.get("submission_id", "")),
        "submission_status": value_to_str(first.get("submission_status", "")),
        "submission_updated_at": value_to_str(first.get("submission_updated_at", "")),
        "operations": _pipe_values(first.get("operations", "")),
        **{field: value_to_str(first.get(field, "")) for field in PRODUCT_ATTRIBUTES},
        "cells": cells,
    }


def get_product_action_matrix(
    module_group: str | None = None,
    built: dict[str, Any] | None = None,
    prodgroup3: str | None = None,
) -> dict[str, Any]:
    built = built if built is not None else build_product_action_matrix()
    canonical_group = canonical_module_group(module_group) if module_group is not None else None
    available_groups = {item["key"] for item in built["module_groups"]}
    if canonical_group is not None and canonical_group not in available_groups:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "module_group",
                "message": f"Unknown module_group: {module_group}.",
            },
        )
    selected = [
        row for row in built["rows"]
        if canonical_group is None or row["module_group"] == canonical_group
    ]
    if prodgroup3:
        targets = {value.casefold() for value in _pipe_values(prodgroup3)}
        selected = [
            row
            for row in selected
            if targets.intersection(
                value.casefold()
                for value in _pipe_values(row.get("prodgroup3", ""))
            )
        ]
    groups = [
        group for group in built["module_groups"]
        if canonical_group is None or group["key"] == canonical_group
    ]
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in selected:
        grouped[(row["product_key"], row["module_group"])].append(row)
    rows = []
    for _, product_rows in grouped.items():
        product_rows.sort(key=lambda row: safe_int(row.get("action_nbr", "")))
        rows.append(_api_row(product_rows))
    rows.sort(key=lambda row: (
        next((index for index, group in enumerate(built["module_groups"]) if group["key"] == row["module_group"]), 9999),
        row["product_name"].casefold(),
        row["product_key"],
    ))
    actions = [
        action for action in built["actions"]
        if canonical_group is None or canonical_group in action["modules"]
    ]
    return {"module_groups": groups, "actions": actions, "rows": rows}


def get_product_action_matrix_row(
    product_key: str,
    module_group: str,
    built: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Full row (all cells) plus the actions applicable to its group, or None if absent."""
    built = built if built is not None else build_product_action_matrix(readonly=True)
    group = canonical_module_group(module_group)
    target_rows = [
        row
        for row in built["rows"]
        if row["product_key"] == product_key and row["module_group"] == group
    ]
    if not target_rows:
        return None
    target_rows.sort(key=lambda row: safe_int(row.get("action_nbr", "")))
    row = _api_row(target_rows)
    row["review_status"] = review_status(row, built["actions"])
    actions = [action for action in built["actions"] if group in action["modules"]]
    return {"row": row, "actions": actions}


ALL_MODULE_GROUPS_KEY = "__all__"
REVIEW_STATUS_ORDER = ("needs_review", "draft", "reviewed")
SUMMARY_COMMENT_MAX = 120
SUMMARY_ROW_FIELDS = (
    "product_key",
    "product_name",
    "prodgroup3",
    "module_group",
    "module_keys",
    "operations",
    "submission_status",
    "package",
    "bare_die_lid",
    "segment",
    "fab_technology",
    "review_status",
    "completion",
    "can_edit",
)
SUMMARY_CELL_FIELDS = (
    "status", "decision_state", "comment", "evidence", "updated_by", "updated_at",
    "not_applicable",
)


def summarize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Table-only projection of a page row; comments are cut and flagged via comment_truncated."""
    summary = {field: row[field] for field in SUMMARY_ROW_FIELDS if field in row}
    cells = {}
    for nbr, cell in (row.get("cells") or {}).items():
        slim = {
            field: list(cell[field]) if isinstance(cell.get(field), list) else cell.get(field, "")
            for field in SUMMARY_CELL_FIELDS
        }
        if len(slim["comment"]) > SUMMARY_COMMENT_MAX:
            slim["comment"] = slim["comment"][:SUMMARY_COMMENT_MAX]
            slim["comment_truncated"] = True
        cells[nbr] = slim
    summary["cells"] = cells
    return summary


def review_status(row: dict[str, Any], actions: list[dict[str, Any]]) -> str:
    """Port of reviewStatus() in QualityProductMatrixPage.jsx."""
    group = str(row.get("module_group") or "").lower()
    applicable = [
        action
        for action in actions
        if any(str(module).lower() == group for module in action.get("modules") or [])
    ]
    cells = row.get("cells") or {}
    if any(not (cells.get(str(action["nbr"])) or {}).get("status") for action in applicable):
        return "needs_review"
    if any(
        (cells.get(str(action["nbr"])) or {}).get("decision_state") == "draft"
        for action in applicable
    ):
        return "draft"
    return "reviewed"


def completion_stats(row: dict[str, Any], actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-row progress: (Yes + No Go) / (applicable actions - NA)."""
    group = str(row.get("module_group") or "").lower()
    applicable = [
        action
        for action in actions
        if any(str(module).lower() == group for module in action.get("modules") or [])
    ]
    cells = row.get("cells") or {}
    statuses = [
        (cells.get(str(action["nbr"])) or {}).get("status", "") for action in applicable
    ]
    na = sum(1 for status in statuses if status == "NA")
    total = len(statuses) - na
    yes = sum(1 for status in statuses if status == "Yes")
    decided = yes + sum(1 for status in statuses if status == "NoGo")
    return {
        "pct": round(100 * decided / total) if total else None,
        "yes": yes,
        "decided": decided,
        "applicable": total,
        "na": na,
    }


def overall_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Tab-level rates from per-row completion stats."""
    total = yes = decided = 0
    for row in rows:
        stats = row.get("completion") or {}
        total += stats.get("applicable") or 0
        yes += stats.get("yes") or 0
        decided += stats.get("decided") or 0
    return {
        "completion_pct": round(100 * decided / total) if total else None,
        "proliferation_pct": round(100 * yes / total) if total else None,
        "decided": decided,
        "yes": yes,
        "applicable": total,
    }


def action_stats(rows: list[dict[str, Any]], actions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-action rates for the tab, keyed by action nbr.

    Proliferation = Yes / (products the action applies to - NA); completion also counts
    No Go as decided. Rows whose module group the action does not cover are skipped, and
    a cell with no saved decision counts as Pending (so it stays in the denominator).
    """
    stats: dict[str, dict[str, Any]] = {}
    for action in actions:
        nbr = str(action["nbr"])
        modules = {str(module).casefold() for module in action.get("modules") or []}
        yes = decided = na = checked = 0
        for row in rows:
            if str(row.get("module_group") or "").casefold() not in modules:
                continue
            checked += 1
            status = ((row.get("cells") or {}).get(nbr) or {}).get("status") or ""
            if status == "NA":
                na += 1
            elif status == "Yes":
                yes += 1
                decided += 1
            elif status == "NoGo":
                decided += 1
        applicable = checked - na
        stats[nbr] = {
            "yes": yes,
            "decided": decided,
            "na": na,
            "checked": checked,
            "applicable": applicable,
            "proliferation_pct": round(100 * yes / applicable) if applicable else None,
            "completion_pct": round(100 * decided / applicable) if applicable else None,
        }
    return stats


def _natural_key(value: Any) -> list[tuple[int, Any]]:
    parts = re.split(r"(\d+)", str(value if value is not None else "").casefold())
    return [(0, int(part)) if part.isdigit() else (1, part) for part in parts if part != ""]


MATRIX_TEXT_FILTER_FIELDS = frozenset(
    {
        "product_name",
        "prodgroup3",
        "package",
        "bare_die_lid",
        "foveros",
        "segment",
        "fab_technology",
        "xvi_tool_type",
        "lts_ball",
        "hdmx_ap_pan",
    }
)
MATRIX_ACTION_FILTER_PATTERN = re.compile(r"action-\d+")
ACTION_STATUS_FILTER_ALIASES = {
    "yes": "Yes",
    "pending": "Pending",
    "nogo": "NoGo",
    "no go": "NoGo",
    "no-go": "NoGo",
    "no go with approval": "NoGo",
    "na": "NA",
}


def _completion_compare(pct: float, term: str) -> bool:
    match = re.fullmatch(r"(<=|>=|<|>|=)?\s*(\d{1,3}(?:\.\d+)?)", term)
    if not match:
        raise HTTPException(
            status_code=422,
            detail={"field": "f__completion", "message": "Use a number such as <100 or =100."},
        )
    op = match.group(1) or "="
    bound = float(match.group(2))
    if op == "<":
        return pct < bound
    if op == "<=":
        return pct <= bound
    if op == ">":
        return pct > bound
    if op == ">=":
        return pct >= bound
    return pct == bound


def _action_status_terms(raw: str, column: str) -> set[str]:
    statuses: set[str] = set()
    for term in split_filter_terms(raw):
        normalized = ACTION_STATUS_FILTER_ALIASES.get(term.replace("_", " "))
        if normalized is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": f"f__{column}",
                    "message": "Use Yes, Pending, NoGo or NA.",
                },
            )
        statuses.add(normalized)
    return statuses


def _validate_matrix_filters(filters: dict[str, str], actions: list[dict[str, Any]]) -> None:
    action_nbrs = {str(action["nbr"]) for action in actions}
    for column, raw in filters.items():
        if column == "completion":
            for term in split_filter_terms(raw):
                if not re.fullmatch(r"(<=|>=|<|>|=)?\s*\d{1,3}(?:\.\d+)?", term):
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "field": "f__completion",
                            "message": "Use a number such as <100 or =100.",
                        },
                    )
        elif column.startswith("action-"):
            nbr = column[len("action-"):]
            if nbr not in action_nbrs:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "field": f"f__{column}",
                        "message": "Action is not part of the matrix.",
                    },
                )
            _action_status_terms(raw, column)


def _row_matches_filters(
    row: dict[str, Any], filters: dict[str, str], actions: list[dict[str, Any]]
) -> bool:
    for column, raw in filters.items():
        if column in MATRIX_TEXT_FILTER_FIELDS:
            value = value_to_str(row.get(column, "")).casefold()
            if not any(term in value for term in split_filter_terms(raw)):
                return False
        elif column == "module_group":
            value = value_to_str(row.get("module_group", "")).casefold()
            if value not in set(split_filter_terms(raw)):
                return False
        elif column == "completion":
            pct = (row.get("completion") or {}).get("pct")
            if pct is None:
                return False
            if not any(_completion_compare(pct, term) for term in split_filter_terms(raw)):
                return False
        elif column.startswith("action-"):
            nbr = column[len("action-"):]
            action = next((item for item in actions if str(item["nbr"]) == nbr), None)
            group = value_to_str(row.get("module_group", "")).casefold()
            if action is None or group not in {
                value_to_str(module).casefold() for module in action.get("modules") or []
            }:
                return False
            cell = (row.get("cells") or {}).get(nbr) or {}
            status = cell.get("status") or "Pending"
            if status not in _action_status_terms(raw, column):
                return False
    return True


def get_product_action_matrix_page(
    module_group: str | None = None,
    prodgroup3: str | None = None,
    q: str | None = None,
    needs_review: bool | None = None,
    filters: dict[str, str] | None = None,
    sort: str | None = None,
    direction: str = "asc",
    limit: int = 50,
    offset: int = 0,
    built: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Filtered/sorted/paged rows (without per-user flags) plus applicable actions."""
    built = built if built is not None else build_product_action_matrix(readonly=True)
    group_filter = None if module_group in (None, "", ALL_MODULE_GROUPS_KEY) else module_group
    result = get_product_action_matrix(group_filter, built=built, prodgroup3=prodgroup3)
    all_actions = built["actions"]
    rows = result["rows"]
    for row in rows:
        row["review_status"] = review_status(row, all_actions)
        row["completion"] = completion_stats(row, all_actions)
    overall = overall_stats(rows)
    per_action = action_stats(rows, all_actions)

    term = (q or "").strip().casefold()
    if term:
        def matches(row: dict[str, Any]) -> bool:
            prodgroup = value_to_str(row.get("prodgroup3", ""))
            haystack = [
                row.get("product_name", ""),
                prodgroup,
                ", ".join(_pipe_values(prodgroup)),
                row.get("module_group", ""),
                *(row.get("module_keys") or []),
            ]
            return any(term in str(value).casefold() for value in haystack if value)

        rows = [row for row in rows if matches(row)]
    if needs_review:
        rows = [row for row in rows if row["review_status"] != "reviewed"]
    if filters:
        _validate_matrix_filters(filters, all_actions)
        rows = [row for row in rows if _row_matches_filters(row, filters, all_actions)]

    reverse = direction == "desc"
    if sort == "review_status":
        rows = sorted(
            rows, key=lambda row: REVIEW_STATUS_ORDER.index(row["review_status"]), reverse=reverse
        )
    elif sort == "completion":
        ordered = [row for row in rows if row["completion"]["pct"] is not None]
        missing = [row for row in rows if row["completion"]["pct"] is None]
        ordered.sort(key=lambda row: row["completion"]["pct"], reverse=reverse)
        rows = ordered + missing
    elif sort in {"product_name", "prodgroup3", "module_group"}:
        rows = sorted(rows, key=lambda row: _natural_key(row.get(sort, "")), reverse=reverse)

    canonical_group = canonical_module_group(group_filter) if group_filter is not None else None
    return {
        "module_group": canonical_group or ALL_MODULE_GROUPS_KEY,
        "actions": result["actions"],
        "overall": overall,
        "action_stats": per_action,
        "items": rows[offset : offset + limit],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
    }


def get_product_action_matrix_meta(built: dict[str, Any] | None = None) -> dict[str, Any]:
    built = built if built is not None else build_product_action_matrix(readonly=True)
    row_pairs = {(row["product_key"], row["module_group"]) for row in built["rows"]}
    tabs = [{"key": ALL_MODULE_GROUPS_KEY, "label": "All", "count": len(row_pairs)}]
    for group in built["module_groups"]:
        tabs.append(
            {
                "key": group["key"],
                "label": group["label"],
                "count": group["product_count"],
                "action_count": sum(
                    1 for action in built["actions"] if group["key"] in action["modules"]
                ),
            }
        )
    return {
        "tabs": tabs,
        "total_products": len({product_key for product_key, _ in row_pairs}),
        "generated_at": _CACHED_AT or matrix_timestamp(),
    }


def rebuild_product_action_matrix(
    decision_updates: dict[tuple[str, str, str], dict[str, str]] | None = None,
    built: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Regenerate current rows and preserve decisions, including orphaned ones."""
    global _CACHE_FINGERPRINT, _CACHED_MATRIX, _CACHED_AT
    with locked_files(PRODUCT_ACTION_DECISIONS_FILE):
        with _CACHE_LOCK:
            built = built if built is not None else build_product_action_matrix()
            updates = decision_updates or {}
            for row in built["flat_rows"]:
                key = (row["product_key"], row["module_group"], row["action_nbr"])
                if key in updates:
                    row.update(updates[key])
            decision_rows = []
            for row in built["flat_rows"]:
                decision = _decision_values(row)
                if not any(value_to_str(row.get(field, "")) for field in DECISION_FIELDS):
                    continue
                decision_rows.append(
                    {
                        **{
                            header: value_to_str(row.get(header, ""))
                            for header in PRODUCT_ACTION_DECISION_KEY_HEADERS
                        },
                        **decision,
                        **{
                            header: value_to_str(row.get(header, ""))
                            for header in PRODUCT_ACTION_DECISION_LABEL_HEADERS
                        },
                    }
                )
            write_rows_to_csv(
                PRODUCT_ACTION_DECISIONS_FILE,
                decision_rows,
                PRODUCT_ACTION_DECISION_HEADERS,
            )
            invalidate_product_action_matrix_cache()
            _CACHE_FINGERPRINT = _input_fingerprint()
            _CACHED_MATRIX = copy.deepcopy(built)
            _CACHED_AT = matrix_timestamp()
            return built["flat_rows"]


def matrix_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


_EVIDENCE_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_EVIDENCE_FILES = 20


def _evidence_folder_name(product_name: str, product_key: str) -> str:
    base = value_to_str(product_name).strip() or value_to_str(product_key).strip()
    cleaned = _EVIDENCE_ILLEGAL.sub("_", base).strip(" .")
    return cleaned or "product"


def store_evidence_file(
    product_key: str,
    product_name: str,
    filename: str,
    content: bytes,
) -> dict[str, str]:
    """Save one evidence file under the per-product folder on the evidence share."""
    safe_name = _EVIDENCE_ILLEGAL.sub("_", Path(filename).name).strip(" .")
    if not safe_name:
        raise HTTPException(
            status_code=422,
            detail={"field": "filename", "message": "filename is required."},
        )
    folder = EVIDENCE_DIR / _evidence_folder_name(product_name, product_key)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe_name
    stem, suffix = target.stem, target.suffix
    counter = 2
    while target.exists():
        target = folder / f"{stem} ({counter}){suffix}"
        counter += 1
    target.write_bytes(content)
    return {
        "filename": target.name,
        "folder": str(folder),
        "path": str(target),
    }


def export_product_action_matrix(module_group: str | None = None) -> tuple[str, str]:
    built = build_product_action_matrix()
    canonical_group = canonical_module_group(module_group) if module_group is not None else None
    groups = {item["key"] for item in built["module_groups"]}
    if canonical_group is not None and canonical_group not in groups:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "module_group",
                "message": f"Unknown module_group: {module_group}.",
            },
        )
    rows = [
        row for row in built["flat_rows"]
        if canonical_group is None or row["module_group"] == canonical_group
    ]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=PRODUCT_ACTION_MATRIX_HEADERS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        guarded = {}
        for header in PRODUCT_ACTION_MATRIX_HEADERS:
            value = value_to_str(row.get(header, ""))
            if header == "status":
                value = LEGACY_STATUS_MAP.get(value, value) or (
                    "NA" if value_to_str(row.get("suggested_status", "")) == "NA" else "Pending"
                )
            guarded[header] = "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
        writer.writerow(guarded)
    suffix = f"_{canonical_group}" if canonical_group else ""
    return output.getvalue(), f"PYPCS_ProductActionMatrix{suffix}.csv"
