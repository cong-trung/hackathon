"""Endpoints for the merged PYPCS product/action matrix."""

import base64
import binascii
import re
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from app.auth import OWNER_SCOPED_ROLES, get_optional_user, require_product_info_editor
from app.io.csv_excel import value_to_str
from app.io.concurrency import locked_files, record_version
from app.io.generic_csv import safe_int, split_pipe_value
from app.io.table_filters import parse_column_filters
from app.services.change_log import matrix_decision_changes, new_request_id, record_changes
from app.services.permissions import (
    build_owner_index,
    can_edit_matrix_row,
    owned_modules,
    user_email,
    user_role,
)
from app.services.product_action_matrix_service import (
    DECISION_STATUSES,
    MATRIX_ACTION_FILTER_PATTERN,
    MATRIX_TEXT_FILTER_FIELDS,
    PRODUCT_ACTION_DECISIONS_FILE,
    _decision_values,
    build_product_action_matrix,
    canonical_module_group,
    export_product_action_matrix,
    get_product_action_matrix,
    get_product_action_matrix_meta,
    get_product_action_matrix_page,
    get_product_action_matrix_row,
    matrix_timestamp,
    rebuild_product_action_matrix,
    store_evidence_file,
    summarize_row,
)

router = APIRouter()


def _field_error(status_code: int, field: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"field": field, "message": message},
    )


@router.get("/pypcs/product-action-matrix/meta")
def get_pypcs_product_action_matrix_meta():
    return get_product_action_matrix_meta()


@router.get("/pypcs/product-action-matrix")
def get_pypcs_product_action_matrix(
    request: Request,
    module_group: str | None = Query(default=None),
    prodgroup3: str | None = Query(default=None),
    view: Literal["page"] | None = Query(default=None),
    fields: Literal["summary"] | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    needs_review: bool | None = Query(default=None),
    sort: Literal[
        "product_name", "review_status", "completion", "prodgroup3", "module_group"
    ]
    | None = Query(default=None),
    dir: Literal["asc", "desc"] = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: dict | None = Depends(get_optional_user),
):
    owner_index = build_owner_index() if user_role(user) in OWNER_SCOPED_ROLES else {}
    email = user_email(user)

    def apply_flags(rows):
        for row in rows:
            owned = owned_modules(owner_index, value_to_str(row.get("submission_id", "")), email)
            row["can_edit"] = can_edit_matrix_row(user, row.get("module_keys", []), owned)

    if view == "page":
        filters = parse_column_filters(
            request.query_params.multi_items(),
            MATRIX_TEXT_FILTER_FIELDS | {"module_group", "completion"},
            pattern=MATRIX_ACTION_FILTER_PATTERN,
        )
        page = get_product_action_matrix_page(
            module_group,
            prodgroup3=prodgroup3,
            q=q,
            needs_review=needs_review,
            filters=filters,
            sort=sort,
            direction=dir,
            limit=limit,
            offset=offset,
        )
        apply_flags(page["items"])
        if fields == "summary":
            page["items"] = [summarize_row(row) for row in page["items"]]
        return page

    result = get_product_action_matrix(module_group, prodgroup3=prodgroup3)
    apply_flags(result["rows"])
    return result


@router.get("/pypcs/product-action-matrix/row")
def get_pypcs_product_action_matrix_row(
    product_key: str = Query(min_length=1, max_length=500),
    module_group: str = Query(min_length=1, max_length=200),
    user: dict | None = Depends(get_optional_user),
):
    detail = get_product_action_matrix_row(product_key, module_group)
    if detail is None:
        raise _field_error(404, "product_key", "Product/module group not found.")
    row = detail["row"]
    owned = owned_modules(
        build_owner_index() if user_role(user) in OWNER_SCOPED_ROLES else {},
        value_to_str(row.get("submission_id", "")),
        user_email(user),
    )
    row["can_edit"] = can_edit_matrix_row(user, row.get("module_keys", []), owned)
    return detail


@router.put("/pypcs/product-action-matrix/rows")
def update_pypcs_product_action_matrix_row(
    payload: Any = Body(...), user: dict = Depends(require_product_info_editor)
):
    if not isinstance(payload, dict):
        raise _field_error(422, "body", "Request body must be an object.")
    product_key = value_to_str(payload.get("product_key", ""))
    module_group = canonical_module_group(payload.get("module_group", ""))
    mode = payload.get("mode", "final")
    if not isinstance(mode, str) or mode not in {"draft", "final"}:
        raise _field_error(422, "mode", "mode must be 'draft' or 'final'.")
    if not product_key:
        raise _field_error(422, "product_key", "product_key is required.")
    if not module_group:
        raise _field_error(422, "module_group", "module_group is required.")
    raw_cells = payload.get("cells", [])
    if not isinstance(raw_cells, list):
        raise _field_error(422, "cells", "cells must be a list.")

    cells = []
    for index, raw_cell in enumerate(raw_cells):
        field = f"cells[{index}]"
        if not isinstance(raw_cell, dict):
            raise _field_error(422, field, "cell must be an object.")
        raw_action_nbr = raw_cell.get("action_nbr")
        if isinstance(raw_action_nbr, bool) or not isinstance(raw_action_nbr, (int, str)):
            raise _field_error(422, f"{field}.action_nbr", "action_nbr must be an integer.")
        if isinstance(raw_action_nbr, str) and not re.fullmatch(r"\d+", raw_action_nbr.strip()):
            raise _field_error(422, f"{field}.action_nbr", "action_nbr must be an integer.")
        status = raw_cell.get("status", "")
        comment = raw_cell.get("comment", "")
        expected_version = raw_cell.get("expected_version")
        if "expected_version" in raw_cell and not isinstance(expected_version, str):
            raise _field_error(
                422, f"{field}.expected_version", "expected_version must be a string."
            )
        if not isinstance(status, str):
            raise _field_error(422, f"{field}.status", "status must be a string.")
        if not isinstance(comment, str):
            raise _field_error(422, f"{field}.comment", "comment must be a string.")
        raw_evidence = raw_cell.get("evidence", [])
        if raw_evidence is None:
            raw_evidence = []
        if not isinstance(raw_evidence, list) or any(
            not isinstance(item, str) for item in raw_evidence
        ):
            raise _field_error(
                422, f"{field}.evidence", "evidence must be a list of file names."
            )
        evidence = []
        for item in raw_evidence:
            name = item.strip()
            if not name:
                continue
            if len(name) > 200 or any(char in name for char in "/\\|"):
                raise _field_error(
                    422,
                    f"{field}.evidence",
                    "evidence entries must be file names without path characters.",
                )
            if name not in evidence:
                evidence.append(name)
        if len(evidence) > 20:
            raise _field_error(
                422, f"{field}.evidence", "at most 20 evidence files per decision."
            )
        cells.append(
            {
                "action_nbr": int(raw_action_nbr),
                "status": status.strip(),
                "comment": comment.strip(),
                "evidence": evidence,
                "expected_version": expected_version,
            }
        )

    return _update_matrix_row(
        product_key, module_group, user["username"], mode, cells, user=user
    )


def _update_matrix_row(product_key, module_group, updated_by, mode, cells, user=None):
    with locked_files(PRODUCT_ACTION_DECISIONS_FILE):
        built = build_product_action_matrix()
        target_rows = [
            row
            for row in built["rows"]
            if row["product_key"] == product_key
            and row["module_group"] == module_group
        ]
        if not target_rows:
            raise _field_error(404, "product_key", "Product/module group not found.")

        if user_role(user) in OWNER_SCOPED_ROLES:
            owned = owned_modules(
                build_owner_index(),
                value_to_str(target_rows[0].get("submission_id", "")),
                user_email(user),
            )
            if not all(
                can_edit_matrix_row(
                    user, split_pipe_value(value_to_str(row.get("module_keys", ""))), owned
                )
                for row in target_rows
            ):
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "forbidden_rows",
                        "message": "ME users may only edit matrix rows for modules they own.",
                    },
                )

        valid_actions = {safe_int(row["action_nbr"]) for row in target_rows}
        decision_updates = {}
        conflicts = []
        timestamp = matrix_timestamp()
        for index, cell in enumerate(cells):
            field = f"cells[{index}]"
            if cell["action_nbr"] not in valid_actions:
                raise _field_error(
                    422, f"{field}.action_nbr", "action_nbr is not tagged for this module_group."
                )
            status = cell["status"]
            comment = cell["comment"]
            evidence = cell["evidence"]
            if status not in {"", *DECISION_STATUSES}:
                raise _field_error(
                    422,
                    f"{field}.status",
                    "status must be Yes, Pending, NoGo, NA, or blank.",
                )
            if len(comment) > 2000:
                raise _field_error(
                    422, f"{field}.comment", "comment must be at most 2000 characters."
                )
            if mode == "final" and status and not comment:
                raise _field_error(
                    422, f"{field}.comment", "comment is required when status is not blank."
                )
            if mode == "final" and status == "NoGo" and not evidence:
                raise _field_error(
                    422,
                    f"{field}.evidence",
                    "Evidence is required for No Go with approval.",
                )

            current = next(
                row
                for row in target_rows
                if row["action_nbr"] == str(cell["action_nbr"])
            )
            decision = _decision_values(current)
            current_version = record_version(decision)
            if (
                cell["expected_version"] is not None
                and cell["expected_version"] != current_version
            ):
                conflicts.append(
                    {
                        "action_nbr": cell["action_nbr"],
                        "current": {
                            **decision,
                            "version": current_version,
                        },
                    }
                )
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "conflict",
                    "message": "Some actions were changed by someone else. Reload to see the latest values.",
                    "conflicts": conflicts,
                },
            )

        for cell in cells:
            current = next(
                row
                for row in target_rows
                if row["action_nbr"] == str(cell["action_nbr"])
            )
            status = cell["status"]
            comment = cell["comment"]
            if not status and (mode == "final" or not comment):
                if any(
                    value_to_str(current.get(key, ""))
                    for key in (
                        "status", "decision_state", "comment", "evidence",
                        "updated_by", "updated_at",
                    )
                ):
                    decision_updates[(product_key, module_group, str(cell["action_nbr"]))] = {
                        "status": "", "decision_state": "", "comment": "", "evidence": "",
                        "updated_by": "", "updated_at": "",
                    }
                continue
            decision_state = mode
            evidence_value = "|".join(evidence)
            if (
                status != current["status"]
                or comment != current["comment"]
                or evidence_value != value_to_str(current.get("evidence", ""))
                or decision_state != current.get("decision_state", "")
            ):
                decision_updates[(product_key, module_group, str(cell["action_nbr"]))] = {
                    "status": status,
                    "decision_state": decision_state,
                    "comment": comment,
                    "evidence": evidence_value,
                    "updated_by": updated_by,
                    "updated_at": timestamp,
                }

        before_by_action = {
            str(row["action_nbr"]): dict(_decision_values(row)) for row in target_rows
        }
        rebuild_product_action_matrix(decision_updates, built)
        request_id = new_request_id()
        current_by_action = {str(row["action_nbr"]): row for row in target_rows}
        for (row_product_key, row_module_group, row_action_nbr), new_decision in decision_updates.items():
            current = current_by_action[row_action_nbr]
            record_changes(
                username=updated_by,
                role=user_role(user) or "",
                entity_type="matrix_decision",
                entity_id=f"{row_product_key}|{row_module_group}|{row_action_nbr}",
                ticket_label=(
                    f"{value_to_str(current.get('product_name', ''))} / "
                    f"{row_module_group} / {value_to_str(current.get('event_id', ''))}"
                ),
                action="update",
                request_id=request_id,
                changes=matrix_decision_changes(before_by_action[row_action_nbr], new_decision),
            )
        updated = get_product_action_matrix(module_group, built)
        return next(row for row in updated["rows"] if row["product_key"] == product_key)


class EvidenceUploadRequest(BaseModel):
    product_key: str
    module_group: str
    action_nbr: int
    filename: str
    content_base64: str


MAX_EVIDENCE_BYTES = 25 * 1024 * 1024


@router.post("/pypcs/product-action-matrix/evidence")
def upload_pypcs_product_action_matrix_evidence(
    payload: EvidenceUploadRequest,
    user: dict = Depends(require_product_info_editor),
):
    filename = payload.filename.strip()
    if not filename:
        raise _field_error(422, "filename", "filename is required.")
    content_text = payload.content_base64.strip()
    if content_text.startswith("data:"):
        _, _, content_text = content_text.partition(",")
    try:
        content = base64.b64decode(content_text, validate=True)
    except (binascii.Error, ValueError):
        raise _field_error(422, "content_base64", "content_base64 must be valid base64.")
    if not content:
        raise _field_error(422, "content_base64", "file content is empty.")
    if len(content) > MAX_EVIDENCE_BYTES:
        raise _field_error(422, "content_base64", "file is larger than 25 MB.")

    product_key = payload.product_key.strip()
    module_group = canonical_module_group(payload.module_group)
    detail = get_product_action_matrix_row(product_key, module_group)
    if detail is None:
        raise _field_error(404, "product_key", "Product/module group not found.")
    if not any(action["nbr"] == payload.action_nbr for action in detail["actions"]):
        raise _field_error(
            422, "action_nbr", "action_nbr is not tagged for this module_group."
        )
    if user_role(user) in OWNER_SCOPED_ROLES:
        owned = owned_modules(
            build_owner_index(),
            value_to_str(detail["row"].get("submission_id", "")),
            user_email(user),
        )
        if not can_edit_matrix_row(user, detail["row"].get("module_keys", []), owned):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "forbidden_rows",
                    "message": "ME users may only edit matrix rows for modules they own.",
                },
            )
    try:
        return store_evidence_file(
            product_key, detail["row"].get("product_name", ""), filename, content
        )
    except OSError as err:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "evidence_store_failed",
                "message": f"Could not save the evidence file to the share: {err}",
            },
        )


@router.get("/pypcs/product-action-matrix/export")
def export_pypcs_product_action_matrix(
    module_group: str | None = Query(default=None),
):
    csv_text, filename = export_product_action_matrix(module_group)
    response_body = ("\ufeff" + csv_text).encode("utf-8")
    return Response(
        content=response_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
