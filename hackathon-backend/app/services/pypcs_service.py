"""PYPCS CSV filenames plus row normalization / visible-question resolution logic."""

import re
from datetime import date, datetime
from functools import lru_cache
from typing import Any

from fastapi import HTTPException

from app.io.csv_excel import value_to_str
from app.io.generic_csv import read_generic_csv, safe_int, split_options, yn_to_bool

# TP name rules: the 7-character minimum only applies to the Class module; every module
# only accepts letters, digits, and the '%' wildcard.
MIN_TP_NAME_LENGTH = 7
TP_NAME_MIN_LENGTH_MODULE = "HDMx_Class"
TP_NAME_ALLOWED_RE = re.compile(r"^[A-Za-z0-9%]+$")
IMPLEMENTATION_STAGE_QUESTION_ID = "implementation_stage"
EXPECTED_COMPLETION_DATE_QUESTION_ID = "expected_completion_date"
EXPECTED_COMPLETION_DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
# General info = the shared answers shown above the per-module matrix on the submission form.
GENERAL_INFO_QUESTION_IDS = frozenset({
    "product_name", "product_group_email", "product_remark", "implementation_stage",
    "expected_completion_date", "xvi_tool_type", "fab_technology", "segment",
    "lts_ball", "nsb", "nsb_comment", "foveros", "mcp",
})

PYPCS_MODULES_FILE = "QualityMatrix/Settings/PYPCS_Modules.csv"
PYPCS_QUESTIONS_FILE = "QualityMatrix/Settings/PYPCS_Questions.csv"
PYPCS_QUESTION_MODULE_MAP_FILE = "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv"
PYPCS_SUBMISSIONS_FILE = "QualityMatrix/PYPCS_Submissions.csv"
PYPCS_SUBMISSION_CELLS_FILE = "QualityMatrix/PYPCS_SubmissionCells.csv"
PYPCS_ACTION_ITEMS_FILE = "View2/PYPCS_ActionItems.csv"

ACTION_ITEM_APPLICABILITY_FIELDS = {
    "package": "package",
    "bare_die_lid": "bare_die_lid",
    "foveros": "foveros",
    "segment": "segment",
    "xvi_tool_type": "xvi_tool_type",
    "lts_ball": "lts_ball",
    "hdmx_ap_pan": "hdmx_ap_pan",
}
ACTION_ITEM_HEADERS = [
    "nbr",
    "event_id",
    "module",
    "ar_follow_up",
    "actionable_item",
    "reference",
    "description",
    "package",
    "bare_die_lid",
    "foveros",
    "segment",
    "xvi_tool_type",
    "xvi_tool_comment",
    "lts_ball",
    "hdmx_ap_pan",
    "update_by",
    "scenario",
    "updated_at",
]

# Derived from the ATRMS Operation_Process_Step tracker.
OPERATION_PROCESS_STEP_FILE = "QualityMatrix/Settings/Operation_Process_Step.csv"


def canonical_multiselect_answer(
    answer: Any,
    options: list[str],
    *,
    strict: bool = True,
    allow_bare_other: bool = False,
    field: str = "answer",
) -> str:
    values = [part.strip() for part in value_to_str(answer).split("|") if part.strip()]
    option_by_fold = {option.casefold(): option for option in options}
    has_other = "other" in option_by_fold
    selected_options: dict[str, str] = {}
    custom_values: list[str] = []
    invalid_values: list[str] = []
    seen: set[str] = set()
    bare_other = False

    for value in values:
        folded = value.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        option = option_by_fold.get(folded)
        if option is not None:
            if folded == "other" and not allow_bare_other:
                bare_other = True
            else:
                selected_options[folded] = option
            continue
        if (
            not strict
            or (
                has_other
                and len(value) <= 100
                and folded not in {"all", "na", "multiple", "other"}
            )
        ):
            custom_values.append(value)
        else:
            invalid_values.append(value)

    if bare_other:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "other_value_required",
                "field": field,
                "message": "Specify custom text instead of selecting Other.",
            },
        )
    if invalid_values:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_multiselect_value",
                "field": field,
                "message": f"Values must be selected from the available options: {', '.join(options)}.",
                "invalid_values": invalid_values,
            },
        )

    ordered_options = [
        option for option in options if option.casefold() in selected_options
    ]
    return "|".join([*ordered_options, *custom_values])


@lru_cache(maxsize=1)
def _canonical_module_keys() -> dict[str, str]:
    return {
        key.casefold(): key
        for row in read_generic_csv(PYPCS_MODULES_FILE)
        if (key := value_to_str(row.get("module_key", "")).strip())
    }


def canonical_module_key(value: Any) -> str:
    """Return the catalog spelling for a known module key, preserving unknown input."""
    module_key = value_to_str(value).strip()
    return _canonical_module_keys().get(module_key.casefold(), module_key)


def canonical_module_group(value: Any) -> str:
    group = value_to_str(value).strip()
    return "HDMx" if group.casefold() == "hdmx" else canonical_module_key(group)


def module_group_options() -> list[str]:
    modules = sorted(
        (normalize_pypcs_module(row) for row in read_generic_csv(PYPCS_MODULES_FILE)),
        key=lambda item: item["sort_order"],
    )
    groups = [
        "HDMx" if module["module_key"].casefold().startswith("hdmx_") else module["module_key"]
        for module in modules
        if module["module_key"]
    ]
    return list(dict.fromkeys(groups))


def build_action_item_options() -> dict[str, Any]:
    questions_by_id = {
        value_to_str(row.get("question_id", "")): row
        for row in read_generic_csv(PYPCS_QUESTIONS_FILE)
    }
    extra_options = {
        "segment": ["Mobile"],
        "xvi_tool_type": ["Multiple"],
    }
    fields = {}

    for field, question_id in ACTION_ITEM_APPLICABILITY_FIELDS.items():
        question = questions_by_id.get(question_id, {})
        candidates = [
            "All",
            *split_options(question.get("options", "")),
            *extra_options.get(field, []),
            "NA",
        ]
        fields[field] = list(dict.fromkeys(candidates))

    fields["module"] = module_group_options()

    return {"fields": fields}


def load_operation_options(selected_modules: set[str] | None = None) -> list[str]:
    rows = read_generic_csv(OPERATION_PROCESS_STEP_FILE)
    modules_folded = (
        {canonical_module_key(m).casefold() for m in selected_modules}
        if selected_modules
        else None
    )
    seen: set[str] = set()
    options: list[str] = []

    for row in rows:
        module_key = canonical_module_key(row.get("MODULE_KEY", ""))

        if modules_folded is not None and module_key.casefold() not in modules_folded:
            continue

        operation = value_to_str(row.get("OPERATION", ""))

        if operation and operation not in seen:
            seen.add(operation)
            options.append(operation)

    options.append("Other")
    return options


def load_operation_options_by_module(
    selected_modules: set[str] | None = None,
) -> dict[str, list[str]]:
    """Per-module operation options, so each module's own cell only shows its operations."""
    rows = read_generic_csv(OPERATION_PROCESS_STEP_FILE)
    modules_folded = (
        {canonical_module_key(m).casefold() for m in selected_modules}
        if selected_modules
        else None
    )
    seen_by_module: dict[str, set[str]] = {}
    options_by_module: dict[str, list[str]] = {}

    for row in rows:
        # Keep the CSV's original module_key casing (matches PYPCS_Modules.csv,
        # which is not all-uppercase, e.g. "HDMx_AHMT") so frontend lookups by
        # exact module_key succeed instead of silently falling back.
        module_key_original = canonical_module_key(row.get("MODULE_KEY", ""))
        if not module_key_original:
            continue

        if modules_folded is not None and module_key_original.casefold() not in modules_folded:
            continue

        operation = value_to_str(row.get("OPERATION", ""))

        if not operation:
            continue

        seen = seen_by_module.setdefault(module_key_original, set())

        if operation not in seen:
            seen.add(operation)
            options_by_module.setdefault(module_key_original, []).append(operation)

    for module_key, options in options_by_module.items():
        options.append("Other")

    return options_by_module


def normalize_pypcs_module(row: dict[str, str]) -> dict[str, Any]:
    return {
        "module_id": value_to_str(row.get("module_id", "")),
        "module_key": canonical_module_key(row.get("module_key", "")),
        "module_label": value_to_str(row.get("module_label", "")),
        "enabled_default": yn_to_bool(row.get("enabled_default", "")),
        "allowed_roles": split_options(row.get("allowed_roles", "")),
        "sort_order": safe_int(row.get("sort_order", "0")),
        "notes": value_to_str(row.get("notes", "")),
    }


def normalize_pypcs_question(
    row: dict[str, str], selected_modules: set[str] | None = None
) -> dict[str, Any]:
    question_id = value_to_str(row.get("question_id", ""))
    is_operation = question_id == "operation"
    options = (
        load_operation_options(selected_modules)
        if is_operation
        else split_options(row.get("options", ""))
    )
    options_by_module = (
        load_operation_options_by_module(selected_modules) if is_operation else {}
    )

    return {
        "question_id": question_id,
        "source_prefix": value_to_str(row.get("source_prefix", "")),
        "header": value_to_str(row.get("header", "")),
        "display_label": value_to_str(row.get("display_label", "")),
        "description": value_to_str(row.get("description", "")),
        "role": value_to_str(row.get("role", "")),
        "field_type": value_to_str(row.get("field_type", "text")),
        "required_default": yn_to_bool(row.get("required_default", "")),
        "sort_order": safe_int(row.get("sort_order", "0")),
        "options": options,
        "options_by_module": options_by_module,
        "dependency_rule": value_to_str(row.get("dependency_rule", "")),
        "notes": value_to_str(row.get("notes", "")),
        "is_general_info": question_id in GENERAL_INFO_QUESTION_IDS,
    }


def normalize_pypcs_map(row: dict[str, str]) -> dict[str, Any]:
    return {
        "question_id": value_to_str(row.get("question_id", "")),
        "module_id": value_to_str(row.get("module_id", "")),
        "module_key": canonical_module_key(row.get("module_key", "")),
        "required": yn_to_bool(row.get("required", "")),
        "visible_default": yn_to_bool(row.get("visible_default", "")),
        "source_rule": value_to_str(row.get("source_rule", "")),
        "notes": value_to_str(row.get("notes", "")),
    }


def build_pypcs_visible_questions(
    selected_modules_input: list[str],
    role: str | None = None,
) -> dict[str, Any]:
    selected_modules = {
        canonical_module_key(module)
        for module in selected_modules_input
        if value_to_str(module)
    }
    selected_modules_by_fold = {module.casefold() for module in selected_modules}

    if not selected_modules:
        return {
            "selected_modules": [],
            "role": role,
            "count": 0,
            "items": [],
        }

    role_filter = value_to_str(role).upper() if role else ""

    question_rows = read_generic_csv(PYPCS_QUESTIONS_FILE)
    map_rows = read_generic_csv(PYPCS_QUESTION_MODULE_MAP_FILE)

    questions_by_id = {}

    for row in question_rows:
        question = normalize_pypcs_question(row, selected_modules)

        if question["question_id"]:
            questions_by_id[question["question_id"]] = question

    matched_maps = []

    for row in map_rows:
        mapping = normalize_pypcs_map(row)

        if (
            mapping["module_key"].casefold() in selected_modules_by_fold
            and mapping["visible_default"]
        ):
            matched_maps.append(mapping)

    visible_by_question_id: dict[str, dict[str, Any]] = {}

    for mapping in matched_maps:
        question_id = mapping["question_id"]

        if question_id not in questions_by_id:
            continue

        question = dict(questions_by_id[question_id])

        if role_filter and question.get("role", "").upper() != role_filter:
            continue

        if question_id not in visible_by_question_id:
            question["required"] = (
                mapping["required"]
                or question.get("required_default", False)
            )
            question["applies_to"] = [mapping["module_key"]]
            question["module_ids"] = [mapping["module_id"]]
            question["source_rules"] = [mapping["source_rule"]]
            visible_by_question_id[question_id] = question
        else:
            existing = visible_by_question_id[question_id]
            existing["required"] = existing["required"] or mapping["required"]

            if mapping["module_key"] not in existing["applies_to"]:
                existing["applies_to"].append(mapping["module_key"])

            if mapping["module_id"] not in existing["module_ids"]:
                existing["module_ids"].append(mapping["module_id"])

            if (
                mapping["source_rule"]
                and mapping["source_rule"] not in existing["source_rules"]
            ):
                existing["source_rules"].append(mapping["source_rule"])

    visible_questions = list(visible_by_question_id.values())

    visible_questions = sorted(
        visible_questions,
        key=lambda item: item.get("sort_order", 0),
    )

    return {
        "selected_modules": sorted(selected_modules, key=str.casefold),
        "role": role,
        "count": len(visible_questions),
        "items": visible_questions,
    }


def tp_name_validation_error(answer: Any, module_key: str) -> str | None:
    """Return an error message when a TP name breaks the rules, else None."""
    value = value_to_str(answer).strip()
    if not value:
        return None
    invalid_chars = not TP_NAME_ALLOWED_RE.fullmatch(value)
    too_short = (
        canonical_module_key(module_key).casefold()
        == TP_NAME_MIN_LENGTH_MODULE.casefold()
        and len(value) < MIN_TP_NAME_LENGTH
    )
    if invalid_chars and too_short:
        return (
            f"TP name for {TP_NAME_MIN_LENGTH_MODULE} must be at least "
            f"{MIN_TP_NAME_LENGTH} characters and may only contain letters, "
            "numbers, and '%'."
        )
    if invalid_chars:
        return "TP name may only contain letters, numbers, and '%' (no special characters)."
    if too_short:
        return (
            f"TP name for {TP_NAME_MIN_LENGTH_MODULE} must be at least "
            f"{MIN_TP_NAME_LENGTH} characters long."
        )
    return None


def parse_expected_completion_date(value: Any) -> date | None:
    """Parse an mm/dd/yyyy date; return None when missing or not a real calendar date."""
    text = value_to_str(value).strip()
    if not EXPECTED_COMPLETION_DATE_RE.fullmatch(text):
        return None
    try:
        return datetime.strptime(text, "%m/%d/%Y").date()
    except ValueError:
        return None


def build_submission_general_info(
    questions_by_id: dict[str, dict[str, Any]],
    module_cells: list[dict[str, str]],
    answer_cells: list[dict[str, str]],
    submission: dict[str, str],
    selected_modules: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Resolve the general-info answers of one submission (first non-empty value wins)."""
    module_rank = {
        canonical_module_key(module).casefold(): index
        for index, module in enumerate(selected_modules or [])
    }
    module_answers: dict[str, list[tuple[int, str]]] = {}
    legacy_answers: dict[str, list[str]] = {}

    for row in module_cells:
        question_id = value_to_str(row.get("question_id", ""))
        answer = value_to_str(row.get("answer", "")).strip()
        if not question_id or not answer:
            continue
        module_key = canonical_module_key(row.get("module_key", "")).casefold()
        module_answers.setdefault(question_id, []).append(
            (module_rank.get(module_key, len(module_rank)), answer)
        )

    for row in answer_cells:
        question_id = value_to_str(row.get("question_id", ""))
        answer = value_to_str(row.get("answer", "")).strip()
        if question_id and answer:
            legacy_answers.setdefault(question_id, []).append(answer)

    def resolved_values(question_id: str) -> list[str]:
        pairs = sorted(module_answers.get(question_id, []), key=lambda item: item[0])
        if pairs:
            # Module answers win; a legacy blank-module answer is only a fallback, otherwise
            # an old value would flag has_module_variance on an already-migrated ticket.
            return list(dict.fromkeys(answer for _, answer in pairs))
        return list(dict.fromkeys(legacy_answers.get(question_id, [])))

    nsb_is_yes = any(value.casefold() == "y" for value in resolved_values("nsb"))

    ordered_questions = sorted(
        (question for question in questions_by_id.values() if question.get("is_general_info")),
        key=lambda item: item.get("sort_order", 0),
    )

    items: list[dict[str, Any]] = []
    for question in ordered_questions:
        question_id = question["question_id"]
        values = resolved_values(question_id)
        if question_id == "product_name" and not values:
            fallback = value_to_str(submission.get("product_name", "")).strip()
            if fallback:
                values = [fallback]
        if question_id == "nsb_comment" and not values and not nsb_is_yes:
            continue
        items.append(
            {
                "question_id": question_id,
                "display_label": question.get("display_label")
                or question.get("header")
                or question_id,
                "description": question.get("description", ""),
                "field_type": question.get("field_type", ""),
                "role": question.get("role", ""),
                "sort_order": question.get("sort_order", 0),
                "answer": values[0] if values else "",
                "has_module_variance": len(values) > 1,
            }
        )
    return items
