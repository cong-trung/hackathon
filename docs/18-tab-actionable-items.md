# Actionable Items Tab (View 2, `/actionable-items`)

## Abstract

A module-tabbed table of actionable items with applicability rules. Admin, TI, and Quality Rep
can add and edit; only admin can delete; ME and viewer are read-only. Filtering is server-side
through `f__<column>` query params.

## 1. Purpose & Scope

- In scope: the View 2 table, module tabs, add/edit dialogs, filters, pagination, delete.
- Out of scope: View 3, which consumes these actions; see
  [quality-product-matrix.md](19-tab-quality-product-matrix.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/actionable-items` |
| Page | `hackathon-frontend/src/client/features/actionableItems/pages/ActionableItemsPage.jsx` |
| Form | `.../components/ActionItemForm.jsx` |
| Client slice | `hackathon-frontend/src/client/app/api/pypcsActionItemsApi.js` |
| Proxy | `src/server/routes/api.js` (`/pypcs/action-items*`), `services/pypcsService.js` |
| FastAPI | `app/routers/pypcs.py`; `services/pypcs_service.py`, `permissions.py` |
| Data | `hackathon-backend/data/View2/PYPCS_ActionItems.csv` |
| Screenshots | `docs/screenshots/15..19`, `29`, `30` |

## 3. Method & Data Flow

- `GET /pypcs/action-items/options` and `/meta` feed tabs, counts, and applicability choices.
- `GET /pypcs/action-items` supports `q`, `sort`, `dir`, paging, and `f__<column>` filters;
  multi-values join with `|`.
- `POST /pypcs/action-items`, `PUT /pypcs/action-items/{nbr}`; delete is
  `DELETE /pypcs/action-items/{nbr}` (admin only).
- Row key is `nbr`; optional `event_id` is trimmed, max 50 chars, no `|`.
- There is no `owner` column; `update_by` is overwritten with the authenticated username.
- Applicability fields mirror PYPCS question ids with `All` / `NA` / `Multiple` semantics.

## 4. Procedure (Ordered Steps to Change This)

1. Change validation/normalization in `pypcs_service.py`.
2. Keep the router role checks (`require_action_item_editor`, admin for delete).
3. Update the proxy route if a filter or path changes.
4. Update the client slice and `useServerTable` filters.
5. Update `ActionItemForm.jsx` and columns.
6. Test as admin, TI, Quality Rep, ME.
7. Update this doc.

## 5. Verification & Quality Gate

- Add, edit, filter, and (as admin) delete an item on a local stack.
- ME account shows no `+`, no Edit, no Delete.
- Backend pytest and frontend gates.

## 6. Known Limitations & Failure Modes

- TI and Quality Rep can add/edit but not delete.
- Unknown filter columns or invalid values return 422; filters apply only with `view=page`.
- Blank `updated_at` filters and date presets (`preset:30d`, `A..B`, `from:`/`to:`) are
  server-side; do not reimplement in the client.
- No read-only banner is shown; absence of buttons is the only signal.

## 7. References

- [Quality Product Matrix](19-tab-quality-product-matrix.md)
- [Auth and RBAC](08-auth-and-rbac.md)
- [Proxy contract](03-proxy-contract.md)


