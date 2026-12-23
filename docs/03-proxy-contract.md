# The Three-Hop API Contract

## Abstract

Every browser data call in this project crosses three layers: a React client API slice, an
Express proxy route backed by a service, and a FastAPI router backed by CSV storage. Skipping
the Express hop produces a browser `404` even when FastAPI works, because the browser only
talks to the Express origin.

## 1. Purpose & Scope

- In scope: any request the React UI makes to `/api/*`, and the rules for adding or changing one.
- Out of scope: direct FastAPI consumers such as Swagger at `/docs`; see
  [build-and-run.md](01-build-and-run.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Client slice registration | `hackathon-frontend/src/client/app/api/apiSlice.js` |
| Feature slices | `hackathon-frontend/src/client/app/api/*.js` |
| Express mount | `hackathon-frontend/src/server/server.js` (`app.use('/api', apiRoutes)`) |
| Express route table | `hackathon-frontend/src/server/routes/api.js` and `.../routes/api/*.js` |
| Forwarding helper | `hackathon-frontend/src/server/utils/forwardRequest.js` |
| FastAPI wiring | `hackathon-backend/app/main.py` (`include_router`) |
| FastAPI routers | `hackathon-backend/app/routers/*.py` |

## 3. Method & Data Flow

1. Browser calls `/api/<path>` on the Vite/Express origin (default `:5173`).
2. `server.js` mounts `apiRoutes` under `/api` and applies mutation protection middleware.
3. The matching Express route calls a service function.
4. The service calls `forwardRequest('/<path>', req)`.
5. `forwardRequest` builds `${config.djangoBaseUrl}${path}` plus the original query string,
   forwards method, JSON body, `Authorization: Bearer <qm_token>`, and `X-Forwarded-For`.
6. FastAPI validates the token through `app/auth.py` dependencies, then the router calls a
   service that reads or rewrites CSV files under `$QUALITY_MATRIX_DATA_DIR`.

Verified detail: `forwardRequest` appends the supplied path directly to the base URL; it does
not insert an extra `/api`. The `hackathon-frontend/AGENTS.md` sentence claiming
`${DJANGO_BASE_URL}/api${path}` is stale. Match the existing routes instead of that sentence.

## 4. Procedure (Ordered Steps to Change This)

1. Confirm the FastAPI path in `hackathon-backend/app/routers/*.py`.
2. Add or update the Express route in `routes/api.js` (PYPCS) or `routes/api/<domain>.js`.
3. Add the service function using `forwardRequest`; forward all query params and the body.
4. Add or update the client endpoint in `src/client/app/api/<domain>Api.js` with
   `providesTags` / `invalidatesTags`.
5. Call the hook from the page component.
6. Smoke-test from the browser, not only with `curl` against FastAPI.

## 5. Verification & Quality Gate

- Browser network tab shows the `/api/...` request returning 2xx.
- `npx eslint <changed .js files>` and `npx vite build` from `hackathon-frontend`.
- Backend router still passes `python -m py_compile`.
- See [quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- `GET /chat/health` exists in FastAPI but has no Express route; the browser cannot reach it.
- `GET /pypcs/product-action-matrix/row` is proxied, but the backend also exposes the same
  handler at `/rows`; keep client and proxy paths in sync.
- `DELETE /pypcs/action-items/{nbr}` is admin-only even though the proxy route is open; the
  backend dependency performs the role check.
- Routes listed as `/ti/*`, `/pdo/*`, `/gl-mqr/*` are proxied while their UI tabs are hidden;
  see [../tabs/legacy-hidden-tabs.md](21-tab-legacy-hidden-tabs.md).

## 7. References

- [Add endpoint end-to-end](04-add-endpoint-e2e.md)
- [Quality gates](02-quality-gates.md)
- [Docs index](00-master.md)

