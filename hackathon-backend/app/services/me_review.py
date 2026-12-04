"""ME review hand-back for waiting_me PYPCS tickets.

Each module with a PdO owner is reviewed by its ME. The reviewed module keys are stored
pipe-joined in the submission's `me_reviewed_modules` column. When every owned module is
reviewed, the ticket is "ready for final" and the TI submitter is notified.
"""

from typing import Any

from app.io.csv_excel import value_to_str
from app.io.generic_csv import split_pipe_value
from app.services.permissions import OwnerIndex
from app.services.pypcs_service import canonical_module_key

ME_REVIEWED_FIELD = "me_reviewed_modules"
# UTC timestamp of the "ready for final submit" TI mail; blank until it is sent. Cleared together
# with the reviews, so each waiting_me cycle mails the TI once.
ME_NOTIFIED_FIELD = "me_review_notified_at"


def reviewed_modules(submission: dict[str, Any]) -> list[str]:
    seen: set[str] = set()
    modules = []
    for module in split_pipe_value(value_to_str(submission.get(ME_REVIEWED_FIELD, ""))):
        key = canonical_module_key(module)
        if key and key.casefold() not in seen:
            seen.add(key.casefold())
            modules.append(key)
    return modules


def selected_modules(submission: dict[str, Any]) -> list[str]:
    return [
        canonical_module_key(module)
        for module in split_pipe_value(value_to_str(submission.get("selected_modules", "")))
        if canonical_module_key(module)
    ]


def _owners_by_module(index: OwnerIndex, submission_id: str) -> dict[str, dict[str, str]]:
    return {
        module.casefold(): owners
        for module, owners in index.get(submission_id, {}).items()
        if owners
    }


def review_modules(submission: dict[str, Any], index: OwnerIndex) -> list[str]:
    """Selected modules that have a PdO owner, i.e. the ones an ME must review."""
    owners = _owners_by_module(index, value_to_str(submission.get("submission_id", "")))
    return [module for module in selected_modules(submission) if module.casefold() in owners]


def me_review_summary(
    submission: dict[str, Any], index: OwnerIndex, status: str
) -> dict[str, Any]:
    owners = _owners_by_module(index, value_to_str(submission.get("submission_id", "")))
    reviewed = {module.casefold() for module in reviewed_modules(submission)}
    modules = []
    for module in selected_modules(submission):
        module_owners = owners.get(module.casefold(), {})
        modules.append(
            {
                "module_key": module,
                "owners": list(module_owners.values()),
                "reviewed": bool(module_owners) and module.casefold() in reviewed,
            }
        )
    tracked = [module for module in modules if module["owners"]]
    reviewed_count = sum(module["reviewed"] for module in tracked)
    return {
        "modules": modules,
        "total": len(tracked),
        "reviewed_count": reviewed_count,
        "pending": [module["module_key"] for module in tracked if not module["reviewed"]],
        "complete": status == "waiting_me" and bool(tracked) and reviewed_count == len(tracked),
    }


def carried_reviewed_modules(
    existing_submission: dict[str, Any],
    new_selected: list[str],
    old_index: OwnerIndex,
    new_index: OwnerIndex,
    submission_id: str,
) -> str:
    """Reviews that survive a save: the module is still selected and its owners are unchanged."""
    selected = {module.casefold() for module in new_selected}
    old_owners = _owners_by_module(old_index, submission_id)
    new_owners = _owners_by_module(new_index, submission_id)
    kept = [
        module
        for module in reviewed_modules(existing_submission)
        if module.casefold() in selected
        and new_owners.get(module.casefold())
        and set(new_owners[module.casefold()]) == set(old_owners.get(module.casefold(), {}))
    ]
    return "|".join(kept)
