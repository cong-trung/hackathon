# Product Info Tab (`/product-info`)

## Abstract

The main PYPCS workspace. It has three view modes: `Matrix Submission`, `Review Submissions`,
and `Field options` (TI/admin only). Users fill a metadata header, then a per-module matrix of
TI and ME cells, save drafts, hand off to ME review, and final submit. Final tickets are
immutable and re-saving creates a revision.

## 1. Purpose & Scope

- In scope: the whole `/product-info` page, its metadata, matrix grid, submission list, ticket
  detail, field options, and role-specific editing.
- Out of scope: the lifecycle rules, documented in
  [../features/pypcs-workflow-and-revisions.md](10-pypcs-workflow-and-revisions.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/product-info` |
| Page shell | `hackathon-frontend/src/client/features/productInfo/components/PYPCSMatrixTab.jsx` |
| Submission form | `.../components/PYPCSMatrixSubmission.jsx` |
| Review list/detail | `.../components/PYPCSSubmissionsReview.jsx` (full-width detail at `?detail=<id>`) |
| Field options | `.../components/PYPCSFieldOptions.jsx`, `fieldOptionsColumns.jsx` |
| Validation | `.../utils/validatePYPCSForm.js` |
| Tabs config | `.../tabs.config.js` (All, Draft, Waiting for ME, Final) |
| Client slices | `src/client/app/api/pypcsSubmissionsApi.js`, `pypcsOptionReviewApi.js` |
| Proxy | `src/server/routes/api.js` (`/pypcs/*`), `services/pypcsService.js` |
| FastAPI | `app/routers/pypcs.py`, `option_review.py`; `services/pypcs_service.py`, `me_review.py`, `submission_history.py` |
| Data | `QualityMatrix/PYPCS_Submissions.csv`, `PYPCS_SubmissionCells.csv`, `History/`, `Settings/` |
| Tests | `hackathon-backend/tests/` |
| Screenshots | `docs/screenshots/05..14` |

## 3. Method & Data Flow

1. Select `Applicable modules`; this unlocks the metadata form and matrix grid.
2. Choose the `Role` view (`TI`, `ME`, `View All`) and optionally `Show columns`.
3. Fill the general info (Product Name, Product group email, `Implementation stage` (ES/QS/PRQ/HVM),
   `Expected completion date (mm/dd/yyyy)` (calendar date picker), NSB, MCP, etc.) and matrix cells. TP name accepts
   letters, digits, and `%` only; the 7-character minimum applies to `HDMx_Class` only.
4. `Save draft` posts to `POST /pypcs/matrix-submission`; `Submit TI part` moves to `waiting_me`.
5. ME owners fill their module cells and press `Mark my review done`
   (`POST /pypcs/submissions/{id}/me-review`).
6. TI/admin performs `Final submit`. Final tickets show in `Review Submissions` with status
   badges; editing a final ticket creates a revision (TI and admin use `Edit (revise)`).
7. `Field options <n>` opens the TI/admin option review view.
8. `Review Submissions` -> `View` opens the submission detail full-width inside the tab at
   `/product-info?detail=<id>` (`Back to submissions`, `Esc`, and browser Back return to the
   list; the table keeps its sticky header and frozen Question column; `Continue Editing`
   resumes the ticket in Matrix Submission and clears `detail`). The detail shows a `General info`
   section with every shared answer (from `general_info` in the detail payload, including
   `implementation_stage` and `expected_completion_date`), plus `Submitted by`, `Role`,
   `Created at`, and `Updated at`; the per-module matrix below skips general-info rows unless
   their answers differ between modules. `?submission=<id>` links still open the Matrix
   Submission editor.

Role rules: TI cells are read-only to ME; ME cells are editable only in modules whose
`pdo_owner` email matches the signed-in account; non-owners see `Read only`.

## 4. Procedure (Ordered Steps to Change This)

1. Change service rules in `pypcs_service.py`, `me_review.py`, or `submission_history.py`.
2. Update the router endpoint and keep permission dependencies.
3. Update the Express proxy in `routes/api.js` + `services/pypcsService.js`.
4. Update `pypcsSubmissionsApi.js` tags.
5. Update the component and `validatePYPCSForm.js`.
6. Verify role behaviour with TI, ME owner, ME non-owner, Quality Rep, and admin accounts.
7. Update this doc and the workflow doc.

## 5. Verification & Quality Gate

- Browser: draft -> waiting_me -> ME review -> final with a seeded ticket from `.ai/e2e/`.
- A final re-save returns `revised` and shows `Rev of <id>`; the old row shows `Superseded`.
- Backend pytest (14 baseline `previous_id` failures) and frontend gates.

## 6. Known Limitations & Failure Modes

- Before modules are selected, the status pill still reads `All required filled`.
- Final submit requires a valid Product group email (422 otherwise); drafts do not.
- Saving the same final ticket twice creates two revisions; there is no in-place edit.
- ME `Save` ignores TI cells and other owners' modules; do not expect a whole-ticket save.
- Only TI or admins can edit a final ticket (`Edit (revise)`); ME, Quality Rep, and viewer see it
  read-only.
- `expected_completion_date` must be a real `mm/dd/yyyy` date; a daily reminder is sent while the
  date is within 7 days (see [12-change-log-and-notifications.md](12-change-log-and-notifications.md)).
- The table can clip at 1280x720; use horizontal scroll.

## 7. References

- [PYPCS workflow and revisions](10-pypcs-workflow-and-revisions.md)
- [Option review and field options](11-option-review-and-field-options.md)
- [Auth and RBAC](08-auth-and-rbac.md)

