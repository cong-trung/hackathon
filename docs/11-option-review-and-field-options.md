# Option Review and Field Options

## Abstract

Field options are the allowed answers for PYPCS questions. TI and admin users review proposed
option changes through the `Field options` view; decisions are stored separately from
submissions. Question descriptions and option lists live in
`hackathon-backend/data/QualityMatrix/Settings/`.

## 1. Purpose & Scope

- In scope: option review endpoints, the `Field options` tab, question metadata updates.
- Out of scope: answering questions inside a submission; see
  [pypcs-workflow-and-revisions.md](10-pypcs-workflow-and-revisions.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Router | `hackathon-backend/app/routers/option_review.py`, `pypcs.py` |
| Service | `hackathon-backend/app/services/option_review_service.py`, `pypcs_service.py` |
| Client slice | `hackathon-frontend/src/client/app/api/pypcsOptionReviewApi.js` |
| UI | `hackathon-frontend/src/client/features/productInfo/components/PYPCSFieldOptions.jsx` |
| Columns | `hackathon-frontend/src/client/features/productInfo/components/fieldOptionsColumns.jsx` |
| Data | `QualityMatrix/Settings/PYPCS_Questions.csv`, `PYPCS_QuestionModuleMap.csv`, `PYPCS_Modules.csv`, `Operation_Process_Step.csv` |
| Proxy | `hackathon-frontend/src/server/routes/api.js` |

## 3. Method & Data Flow

`GET /pypcs/option-review/meta` and `GET /pypcs/option-review` (TI or admin only) list pending
field options; `POST /pypcs/option-review/decision` records a decision.
`PATCH /pypcs/questions/{question_id}` updates a question description.
`GET /pypcs/questions?role=` returns questions, optionally filtered by role, and
`POST /pypcs/visible-questions` resolves the questions visible for selected modules and role.
Module keys are canonicalized to the exact spelling in `PYPCS_Modules.csv`; never uppercase
them for storage or output.

## 4. Procedure (Ordered Steps to Change This)

1. Change the question/option storage contract first.
2. Update `pypcs_service.build_pypcs_visible_questions()` and any normalization helpers.
3. Update `option_review_service` decision rules and validation.
4. Keep router permission dependencies (`require_ti_or_admin`) intact.
5. Update the Express route if a path is added; then the client slice.
6. Update the Field options UI and any `tabs.config.js` counts.
7. Update this doc.

## 5. Verification & Quality Gate

- Backend pytest; `tests/test_option_review.py` has baseline `previous_id` fixture failures.
- In the browser, the `Field options <n>` badge equals the pending count returned by meta.
- ME accounts must not see the Field options tab.

## 6. Known Limitations & Failure Modes

- Option review endpoints are TI/admin only; a viewer or ME direct call returns 403.
- The pending badge is computed from meta; stale cache makes it look wrong until refetch.
- Renaming a module in settings without running `scripts/normalize_module_keys.py` fragments data.
- Normalization script previews by default; `--apply` is required to write.

## 7. References

- [Product Info tab](17-tab-product-info-pypcs.md)
- [Data layout](09-csv-storage-and-concurrency.md)
- [Auth and RBAC](08-auth-and-rbac.md)


