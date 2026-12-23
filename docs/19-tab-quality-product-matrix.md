# Quality Product Matrix Tab (View 3, `/quality-product-matrix`)

## Abstract

A product-by-action decision matrix. One row per product/module-group, one column per action,
with completion and proliferation metrics. Decisions are `Yes`, `Pending (CP)`,
`No Go with approval`, `NA`; final `NoGo` requires evidence. Only decisions and identifying
labels are stored.

## 1. Purpose & Scope

- In scope: matrix table, module tabs, filters, cell editor, evidence upload, CSV export.
- Out of scope: the action definitions, which live in View 2.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/quality-product-matrix` |
| Page | `hackathon-frontend/src/client/features/qualityProductMatrix/pages/QualityProductMatrixPage.jsx` |
| Row editor | `.../components/RowEditor.jsx` |
| Tabs config | `.../tabs.config.js` |
| Client slice | `hackathon-frontend/src/client/app/api/productActionMatrixApi.js` |
| Proxy | `src/server/routes/api.js` (`/pypcs/product-action-matrix*`) |
| FastAPI | `app/routers/product_action_matrix.py`, `services/product_action_matrix_service.py` |
| Data | `View3/PYPCS_ProductActionDecisions.csv` plus submissions, cells, settings, View 2 |
| Screenshots | `docs/screenshots/20..23` |

## 3. Method & Data Flow

- `GET /pypcs/product-action-matrix` builds rows from the latest submission per product joined
  with all View 2 actions; `?view=page` enables server paging and `f__<column>` filters.
- `GET .../meta` returns tabs/counts; `GET .../row` returns one row; `PUT .../rows` saves.
- `PUT` body `mode` defaults to `final`; final statuses require comments, drafts allow optional
  comments, blank draft cells clear.
- `POST .../evidence` uploads files to `QUALITY_MATRIX_EVIDENCE_DIR`, one folder per product.
- `GET .../export` streams CSV of the current matrix.
- Completion `= (Yes + NoGo) / (applicable actions - NA)`; rows expose `completion`, tabs expose
  `overall`.
- Product key is `lower(trim(prodgroup3))||lower(trim(product_name))`; HDMx modules group under
  `HDMx`.

## 4. Procedure (Ordered Steps to Change This)

1. Change grouping, suggestion, or status rules in `product_action_matrix_service.py`.
2. Update the router and keep filters validated (unknown -> 422).
3. Update the proxy route, then the client slice.
4. Update `RowEditor.jsx` and page filters.
5. Test statuses plus evidence upload and export.
6. Update this doc.

## 5. Verification & Quality Gate

- Save a draft, then final; confirm final without comment is rejected.
- Final `NoGo` without evidence is rejected.
- Export CSV matches the on-screen filters.
- Backend pytest and frontend gates.

## 6. Known Limitations & Failure Modes

- Cells with no saved decision read and export as `Pending`, not blank.
- Legacy `Y`/`N`/`N-Reviewed` map on read; there is no not-reviewed option in the UI.
- Auto-NA decisions come from package compatibility; an override is allowed.
- Orphaned decisions are retained when products/actions disappear.
- Narrow action columns truncate labels; this is cosmetic.

## 7. References

- [Actionable Items](18-tab-actionable-items.md)
- [PYPCS workflow and revisions](10-pypcs-workflow-and-revisions.md)
- [CSV storage](09-csv-storage-and-concurrency.md)


