# Add an Endpoint End-to-End

## Abstract

A new API capability is complete only when it exists in FastAPI, in the Express proxy, in a
client API slice, and in the UI consumer, in that order. This ordered checklist prevents the
classic failure where the backend works in Swagger but the browser gets `404`.

## 1. Purpose & Scope

- In scope: adding or changing any `/api/*` capability used by the React app.
- Out of scope: creating a new page; see [add-tab-e2e.md](05-add-tab-e2e.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Storage helpers | `hackathon-backend/app/io/csv_excel.py`, `hackathon-backend/app/io/generic_csv.py` |
| Service logic | `hackathon-backend/app/services/` |
| Router | `hackathon-backend/app/routers/pypcs.py` (or the owning router) |
| Permissions | `hackathon-backend/app/auth.py`, `hackathon-backend/app/services/permissions.py` |
| Schema/config | `hackathon-backend/app/schema_config.py` (product-basis fields only) |
| Express route | `hackathon-frontend/src/server/routes/api.js`, `.../routes/api/*.js` |
| Express service | `hackathon-frontend/src/server/services/*.js` |
| Client slice | `hackathon-frontend/src/client/app/api/*.js` |
| UI consumer | `hackathon-frontend/src/client/features/*/` |

## 3. Method & Data Flow

Request path: UI hook -> client slice -> `/api/...` -> Express route -> Express service ->
`forwardRequest` -> FastAPI dependency -> router -> service -> `locked_files` -> CSV write.

Mutation rules: wrap every read-modify-write in `locked_files(...)`; write via atomic replace;
honour `expected_version` and return `409 {"code": "conflict"}` on stale writes; keep a single
uvicorn worker.

## 4. Procedure (Ordered Steps to Change This)

1. Define the data contract: CSV columns, key field, and defaults. If a product-basis field
   changes, update `fields`, `original_to_fe`, `fe_to_original`, and `FIELD_LABELS` together.
2. Implement service functions with validation and normalization.
3. Add the FastAPI router endpoint; GET stays open, mutations require an active account, and
   role checks go through `app/auth.py` dependencies or `services/permissions.py`.
4. Run `python -m py_compile` on changed backend files and the backend pytest gate.
5. Add the Express service function using `forwardRequest`, forwarding body and query params.
6. Add the Express route in `routes/api.js` or the domain route file, then mount it if new.
7. Add the client endpoint with `apiSlice.injectEndpoints()` and correct cache tags.
8. Wire the UI hook and handle loading, error, and 409 conflict states.
9. Run ESLint and `npx vite build`, then smoke-test in the browser.
10. Update the owning topic doc and this checklist if a new trap appeared.

## 5. Verification & Quality Gate

- Backend: `pytest -q -p no:warnings`; only the documented 14 baseline failures are acceptable.
- Browser: the request appears in the network tab as `/api/...` and returns the expected status.
- Frontend: ESLint on changed files plus `npx vite build`.
- See [quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- Forgetting step 6 yields a browser `404` even though FastAPI is correct.
- Forgetting `invalidatesTags` leaves stale tables after a save.
- `DELETE /chat/health`-style one-off endpoints are easy to leave unproxied; check the proxy table.
- Admin-only behaviour belongs in the FastAPI dependency, not only in the UI.
- Never write CSVs outside `locked_files`; revisions and concurrent saves depend on it.

## 7. References

- [Proxy contract](03-proxy-contract.md)
- [CSV storage and concurrency](09-csv-storage-and-concurrency.md)
- [Auth and RBAC](08-auth-and-rbac.md)

