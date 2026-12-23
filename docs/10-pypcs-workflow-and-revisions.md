# PYPCS Workflow and Revisions

## Abstract

PYPCS submissions move through `draft` -> `waiting_me` -> `final`. Final tickets are immutable;
saving one again creates a linked revision with a new id and `previous_id` pointing at the old
ticket. The `previous_id` chain is the only supported way to follow a revision.

## 1. Purpose & Scope

- In scope: submission lifecycle, ME review, final immutability, revisions, duplicate, history.
- Out of scope: the matrix UI layout, covered in
  [../tabs/product-info-pypcs.md](17-tab-product-info-pypcs.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Router | `hackathon-backend/app/routers/pypcs.py` |
| Service | `hackathon-backend/app/services/pypcs_service.py` |
| ME review | `hackathon-backend/app/services/me_review.py` |
| History | `hackathon-backend/app/services/submission_history.py` |
| Change log | `hackathon-backend/app/services/change_log.py` |
| Notifications | `hackathon-backend/app/services/notification_service.py` |
| Data | `hackathon-backend/data/QualityMatrix/PYPCS_Submissions.csv`, `PYPCS_SubmissionCells.csv`, `History/`, `Settings/` |
| Client slice | `hackathon-frontend/src/client/app/api/pypcsSubmissionsApi.js` |
| Page | `hackathon-frontend/src/client/features/productInfo/components/` |
| Tests | `hackathon-backend/tests/` |

## 3. Method & Data Flow

1. TI selects modules, fills TI cells, and saves a draft (`POST /pypcs/matrix-submission`).
2. Submitting the TI part sets `waiting_me`, mail notifies each PdO owner once (Cc'ing the TI
   submitter, Bcc'ing the admin list), and the submission `submitted_by` stays the TI account.
3. An owning ME (or admin) marks modules reviewed via
   `POST /pypcs/submissions/{id}/me-review` with `{"reviewed": true, "modules": [...]}`.
   Required ME cells of those modules must be filled. Only valid while `waiting_me`.
4. When every module with a PdO owner is reviewed, the TI submitter is mailed
   "ready for final submit" (admins if TI has no email).
5. TI or admin performs final submit. Pending reviews do not block final; the UI only warns.
6. Saving a `final` ticket creates a revision: new `submission_id`, cells carried over,
   `previous_id` = old id; TI and admin may revise (deleting a final ticket stays admin-only).
   The old row stays `final` and gets a history entry (`action=revise`, reason
   `Superseded by <new-id>`).
7. The save response is `{"message": "revised", "submission_id": <new>, "previous_id": <old>}`.
   List and detail payloads expose `previous_id` plus derived `superseded_by`.

Validation rules on save: `tp_name` accepts letters, digits, and `%` only in every module, and
the 7-character minimum applies to `HDMx_Class` only. `implementation_stage` is a select
(`ES|QS|PRQ|HVM`) and `expected_completion_date` is a `date` field (calendar picker in the UI,
stored as `mm/dd/yyyy`), both general info
(shared across the selected modules, mapped to all 10 modules). Any non-empty
`expected_completion_date` must be a real `mm/dd/yyyy` date on every save; a non-matching
`implementation_stage` is rejected only on `waiting_me`/`final` saves. Owner-scoped (ME /
Quality Rep) saves validate only the modules they own, so stored legacy values in other modules
never block them. Errors come back as HTTP 400 with `invalid_cells`
(`question_id`, `module_key`, `message`).

The daily due reminder (`app/services/due_reminder_service.py`) mails PdO owners, the product
group email, and the TI submitter once per UTC day per active ticket while
`expected_completion_date` is within 7 days (`QUALITY_MATRIX_DUE_REMINDER_DAYS`); details in
[12-change-log-and-notifications.md](12-change-log-and-notifications.md).

Storage details: cells have exactly
`submission_id, question_id, module_key, role, answer, updated_at, updated_by`; blank
`module_key` marks a legacy submission-wide answer. Reviewed modules are pipe-joined in
`me_reviewed_modules`. Reviews and `me_review_notified_at` survive only between `waiting_me`
saves; leaving `waiting_me` or creating a revision resets both, so each cycle mails once.

## 4. Procedure (Ordered Steps to Change This)

1. Change service rules in `pypcs_service.py` / `me_review.py`, not only the router.
2. Keep status transitions explicit; reject edits outside the allowed status.
3. Preserve `previous_id` on in-place saves and set it only when revising a final ticket.
4. Update history and change-log entries in the same transaction.
5. Update the Express proxy and client slice if the payload shape changes.
6. Update this doc and the Product Info tab doc.

## 5. Verification & Quality Gate

- Backend pytest gate; the 14 `previous_id` fixture failures are baseline.
- Exercise draft -> waiting_me -> ME review -> final in the browser with a seeded ticket from
  `.ai/e2e/`.
- Confirm a re-save of a final ticket returns `revised` and the new ticket shows `Rev of <id>`.

## 6. Known Limitations & Failure Modes

- Editing a final ticket in place is impossible by design; the UI must follow `submission_id`.
- Resaving a final ticket sends no mail; only a later draft->final notifies.
- `me_review` completion is informational for final submit, not a hard block.
- Old CSV fixtures without `previous_id` cause the documented test failures.
- ME edit scope is by account email matching the module `pdo_owner` cell, not by ticket status.

## 7. References

- [Product Info tab](17-tab-product-info-pypcs.md)
- [Auth and RBAC](08-auth-and-rbac.md)
- [CSV storage](09-csv-storage-and-concurrency.md)


