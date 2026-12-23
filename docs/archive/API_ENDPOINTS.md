> **ARCHIVED.** This file is a frozen legacy dump kept for historical reference.
> The active agent docs start at [docs/README.md](../README.md).

---

# API Endpoints

Reference for every FastAPI endpoint of the Quality Matrix backend and the Express proxy path the browser uses to reach it. For the system overview, request flows and role matrix see [ARCHITECTURE.md](ARCHITECTURE.md); for the CSV files behind these endpoints see [DATA_MODEL.md](DATA_MODEL.md).

Sources: routers in [`hackathon-backend/app/routers/`](../hackathon-backend/app/routers/), wiring in [`app/main.py`](../hackathon-backend/app/main.py), auth dependencies in [`app/auth.py`](../hackathon-backend/app/auth.py), Express proxies in [`hackathon-frontend/src/server/routes/`](../hackathon-frontend/src/server/routes/) and [`services/`](../hackathon-frontend/src/server/services/).

## Contents

- [Base URLs](#base-urls)
- [Authentication](#authentication)
- [Common conventions](#common-conventions)
- [Endpoint summary](#endpoint-summary)
- [Endpoint details](#endpoint-details) — [Health](#health) · [Auth](#auth) · [Admin](#admin-change-log) · [Product basis](#product-basis) · [Solutions](#solutions) · [PdSolutions](#pdsolutions) · [PYPCS questionnaire](#pypcs-modules-and-questions) · [Submissions](#pypcs-submissions-product-info) · [Option review](#pypcs-option-review) · [Action items (View 2)](#pypcs-action-items-view-2) · [Product action matrix (View 3)](#pypcs-product-action-matrix-view-3) · [Chat](#chat)
- [Express-only and legacy proxy routes](#express-only-and-legacy-proxy-routes)
- [Gaps and mismatches](#gaps-and-mismatches)

## Base URLs

| Caller | Base URL | Notes |
|--------|----------|-------|
| Browser | `/api/...` on the frontend (Express) server | Express mounts all proxies under `/api` (`app.use('/api', apiRoutes)` in [`server.js`](../hackathon-frontend/src/server/server.js)). JSON bodies up to **35 MB** (`express.json({ limit: '35mb' })`). |
| Express → FastAPI | `${DJANGO_BASE_URL}<fastapi-path>[?<query>]` | `DJANGO_BASE_URL` is the env var read into `config.djangoBaseUrl` ([`config/env.js`](../hackathon-frontend/src/server/config/env.js)). The path is the FastAPI path **without** the `/api` prefix; the original query string is re-encoded with `URLSearchParams(req.query)`. `pypcsService.js` falls back to `http://127.0.0.1:8000` when the variable is unset; `forwardRequest.js` does not. |
| Direct to FastAPI | `http://<host>:<port>` of the uvicorn process | FastAPI title "Quality Matrix Multi-Module API" v1.0.0. Interactive Swagger UI at `/docs`, OpenAPI JSON at `/openapi.json` (FastAPI defaults; no override in `main.py`). CORS allows the origins in `ALLOWED_ORIGINS` (default `http://localhost:5173,http://localhost:3000`). |

Two Express proxy styles exist (they differ in error handling, see [Error format](#error-format)):

- **`forwardRequest` (axios)** — used by auth, admin, health, chat, pdsolutions, solutions and the legacy `ti`/`pdo`/`gl-mqr` routes. Forwards method, query, JSON body and `Authorization`.
- **`pypcsService` (fetch)** — used by all `/pypcs/*` routes. Rebuilds the request per route; the product-action-matrix routes pass the backend response through raw (status, body, `content-type`, `content-disposition`).

## Authentication

- **Scheme**: `Authorization: Bearer <token>`. Tokens are HMAC-SHA256 signed (`{sub, iat, exp}`), issued by `POST /auth/login` or `POST /auth/guest`, default TTL **12 h** (`QUALITY_MATRIX_TOKEN_TTL_HOURS`, minimum 1). Each request re-reads the user row; the user must exist and be `active`, otherwise `401 {"detail":{"code":"unauthenticated"}}`.
- **How the browser sends it**: the browser never holds the token. Through Express, login/guest responses are rewritten: the token goes into an **httpOnly `qm_token` cookie** (`SameSite=Strict`, `Secure` per `COOKIE_SECURE`/production, `Path=/`, max-age until `expires_at`) and the JSON body becomes `{ "user", "expires_at" }`. On each later `/api` call Express turns the cookie into `Authorization: Bearer <token>` (an explicit `Authorization` header wins). See [`forwardRequest.js`](../hackathon-frontend/src/server/utils/forwardRequest.js). `POST /api/auth/logout` clears the cookie; `GET /api/auth/me` returning 401 also clears it.
- **Express mutation guard** (`protectApiMutations` in `server.js`), applied to every `POST/PUT/PATCH/DELETE` under `/api`: body must be `application/json` (else `415 {"code":"unsupported_media_type"}`; only a body-less `DELETE` is exempt — so body-less POSTs such as `approve`/`duplicate` must still send a JSON content type), and an `Origin`/`Sec-Fetch-Site` check (`403 {"code":"bad_origin"}`).

### Access levels used in the tables

| Label | FastAPI dependency | Who passes | Failure |
|-------|--------------------|-----------|---------|
| **Public** | none | anyone, no token | — |
| **Optional** | `get_optional_user` | anyone; a valid token only adds per-user fields/flags (`can_edit`, `pdo_owner_emails`, `assigned_to_me_count`, …) | — |
| **User** | `get_current_user` | any active account, including `viewer`/guest | 401 `unauthenticated` |
| **Admin** | `require_admin` | `admin` | 403 `admin_required` |
| **TI/Admin** | `require_ti_or_admin` | `admin`, `ti` | 403 `role_forbidden` |
| **Action-item editor** | `require_action_item_editor` | `admin`, `ti`, `quality_rep` | 403 `role_forbidden` |
| **Product-info editor** | `require_product_info_editor` | `admin`, `ti`, `me`, `quality_rep` (ME/Quality Rep further limited by ownership, below) | 403 `role_forbidden` |

Roles are `admin`, `ti`, `me`, `quality_rep`, `viewer` (legacy `editor` → `ti`, `guest` → `viewer`; unknown → `viewer`). The shared `guest` account is always forced to `viewer` (read-only).

**Owner-scoped (ME / Quality Rep)**: `me` and `quality_rep` are limited to modules/rows where their account **email** appears in the PdO owner list of the submission (`OWNER_SCOPED_ROLES`, [`services/permissions.py`](../hackathon-backend/app/services/permissions.py)). Approving or re-roling an account to `me`/`quality_rep` requires an email on the account (`422 email_required_for_me`).

**GET endpoints are mostly open**: product data, questions, submissions, action items, the matrix, solutions and chat need no token. The exceptions are `/auth/me`, `/auth/users*`, `/admin/*` and `/pypcs/option-review*`. Every non-GET endpoint requires a role from the table above except `POST /auth/login`, `/auth/guest`, `/auth/request-account` and `POST /chat`.

**Audit**: a middleware in `main.py` appends `{timestamp, username, method, path, status_code}` to `Auth/AuditLog.csv` for every authenticated `POST/PUT/PATCH/DELETE` except login, request-account and change-password (change-password writes its own audit row). Field-level data changes go to the change log (`record_changes`), readable via [`/admin/changes`](#admin-change-log).

## Common conventions

### Error format

FastAPI errors are `{"detail": <string | object>}`:

| Shape | Example | Where |
|-------|---------|-------|
| Plain string | `{"detail":"Product not found"}` | product basis, solutions, submissions, action items (404), chat (500) |
| Code object | `{"detail":{"code":"unauthenticated"}}` | auth, role guards, most business rules |
| Code + message | `{"detail":{"code":"not_waiting_me","message":"…"}}` | ME review, option review, mail review |
| Field error | `{"detail":{"field":"cells[0].status","message":"…"}}` | action items, product action matrix, mail recipients, filters |
| Missing fields | `{"detail":{"message":"Missing required PYPCS matrix cells.","missing_required":[{"question_id":…,"module_key":…,"display_label":…,"role":…}]}}` (400) | matrix submission, ME review |
| Pydantic validation | `{"detail":[{"loc":[…],"msg":"…","type":"…"}]}` (422) | any request model / `Query` bound violation |

- **409 optimistic-concurrency conflict**: `{"detail":{"code":"conflict","message":"…", …}}` plus the current state — `current` (action item), `current_versions` (matrix submission, keyed by role scope), `conflicts: [{action_nbr, current}]` (matrix decisions). Callers send `expected_version` (opaque string from an earlier read) to opt in; omitting it skips the check.
- **Express-generated errors** (not from FastAPI): `415 {"code":"unsupported_media_type"}`, `403 {"code":"bad_origin"}`, `400 {"detail":{"code":"invalid_username"}}` (auth username path param must match `^[a-z0-9._-]{3,32}$`), and **`502 {"code":"proxy_error","message":"Backend unavailable"}`**. The 502 replaces *any* backend status ≥ 500 (and network failures) on every route; the one exception is `POST /api/chat`, which maps a ≥ 500 with a string `detail` to `{"code":"chat_error","message":<detail>}` with the original status. All other 4xx are passed through unchanged.

### Paging, sorting, search

| Param | Meaning |
|-------|---------|
| `limit`, `offset` | Page window. Bounds and defaults differ per endpoint (listed in each section). |
| `q` | Case-insensitive substring search (max 200 chars on endpoints that declare it). |
| `sort`, `dir` | Column and `asc`/`desc`. Allowed `sort` values are endpoint-specific; unknown values are a 422. |
| `view=page` | Opt-in to the server-paged response on **action items**, **option review**, **product action matrix** and **`/auth/users`**. Without it those endpoints return the full, un-paged list in a different shape (documented per endpoint). |
| `f__<column>=<value>` | Column filters for the shared data-table, see below. |

### Column filters (`f__<column>`)

Parsed by [`app/io/table_filters.py`](../hackathon-backend/app/io/table_filters.py) and honoured only with `view=page`. An unknown column is `422 {"detail":{"field":"f__<column>","message":"Unknown filter column."}}`; blank values are ignored. Values are trimmed, and multi-term values use `|` as OR (`a|b|c`), case-folded.

| Endpoint family | Allowed columns | Matching rule |
|-----------------|-----------------|---------------|
| Action items | text: `nbr`, `event_id`, `actionable_item`, `reference`, `description`, `update_by`, `scenario` | any term is a substring of the value |
| | list: `module` plus the applicability fields (`package`, `bare_die_lid`, `foveros`, `segment`, `xvi_tool_type`, `lts_ball`, `hdmx_ap_pan`) | any term equals one of the row's list values |
| | `updated_at` | terms: `YYYY-MM-DD` (that day), `from:`/`after:<date>`, `to:`/`before:<date>`, `<date>..<date>` range, `preset:<N>d` (last N days); formats `YYYY-MM-DD`, `YYYY/MM/DD`, `MM/DD/YYYY`, optional `HH:MM:SS`, ISO-8601. Bad term → 422 `f__updated_at`. |
| Product action matrix | text: `product_name`, `prodgroup3`, `package`, `bare_die_lid`, `foveros`, `segment`, `fab_technology`, `xvi_tool_type`, `lts_ball`, `hdmx_ap_pan` | substring |
| | `module_group` | exact (case-insensitive) match against one of the terms |
| | `completion` | numeric comparisons `<`, `<=`, `>`, `>=`, `=` (default `=`), e.g. `<100`; invalid → 422 `f__completion` |
| | `action-<nbr>` (pattern `action-\d+`) | status term `Yes`, `Pending`, `NoGo`, `NA` (aliases `no go`, `no-go`, `no go with approval`); the action must exist, else 422 |

Other list endpoints (`/pypcs/submissions`, `/solutions`, `/product-basis/{module}`, `/admin/changes`) use their own plain query parameters, not `f__`.

### Optimistic versions, CSV and files

- Versions are opaque strings; treat them as tokens (see [DATA_MODEL.md](DATA_MODEL.md) for how they are derived).
- CSV downloads (`/pypcs/product-action-matrix/export`, `/admin/changes/export.csv`) are UTF-8 with BOM and `Content-Disposition: attachment`; cells starting with `= + - @` (or tab/CR) are prefixed with `'` to defuse spreadsheet formulas.
- Write endpoints take file locks (`locked_files`) and write atomically; data lives in CSV files under `DATA_DIR` (see [ARCHITECTURE.md](ARCHITECTURE.md#concurrency-and-write-safety)).

## Endpoint summary

`Proxied`: ✔ = Express exposes the same path under `/api` (path identical unless a note says otherwise); ✖ = no Express route (reachable only by calling FastAPI directly). See [Access levels](#access-levels-used-in-the-tables).

| Method | Path | Auth | Proxied | Purpose |
|--------|------|------|---------|---------|
| GET | `/health` | Public | ✔ | Service status and per-module row/column counts |
| GET | `/modules` | Public | ✖ | List product-basis module keys |
| POST | `/auth/request-account` | Public | ✔ | Create a pending account request (emails admins) |
| POST | `/auth/login` | Public | ✔ | Username/password → token |
| POST | `/auth/change-password` | User (not guest) | ✔ | Change own password |
| POST | `/auth/guest` | Public | ✔ | One-click read-only guest token |
| GET | `/auth/me` | User | ✔ | Current user and permission flags |
| GET | `/auth/users/meta` | Admin | ✔ | Account counts per status tab |
| GET | `/auth/users` | Admin | ✔ | List/search accounts |
| POST | `/auth/users/{username}/approve` | Admin | ✔ | Approve a pending/rejected account with a role |
| PATCH | `/auth/users/{username}/role` | Admin | ✔ | Change an active account's role |
| POST | `/auth/users/{username}/reject` | Admin | ✔ | Reject an account |
| POST | `/auth/users/{username}/disable` | Admin | ✔ | Disable an account |
| GET | `/admin/changes` | Admin | ✔ | Field-level change log (filtered, paged) |
| GET | `/admin/changes/stats` | Admin | ✔ | Change-log aggregates for the dashboard |
| GET | `/admin/changes/export.csv` | Admin | ✔ | Change log as CSV (streamed) |
| GET | `/schema/product-basis/{module}` | Public | ✖ | Field schema of a product-basis module |
| GET | `/product-basis/{module}` | Public | ✔ ¹ | List product-basis rows |
| GET | `/product-basis/{module}/{prodgroup3}` | Public | ✖ | One product-basis row |
| POST | `/product-basis/{module}` | TI/Admin | ✖ | Create product-basis row |
| PUT | `/product-basis/{module}/{prodgroup3}` | TI/Admin | ✖ | Replace/merge row |
| PATCH | `/product-basis/{module}/{prodgroup3}` | TI/Admin | ✖ | Partial update row |
| DELETE | `/product-basis/{module}/{prodgroup3}` | TI/Admin | ✖ | Delete row |
| GET | `/schema/solution` | Public | ✖ | Field schema of the Solution list |
| GET | `/solutions` | Public | ✔ | List solutions |
| POST | `/solutions` | TI/Admin | ✖ | Create solution |
| PATCH | `/solutions/{solution_id}` | TI/Admin | ✖ | Partial update solution |
| DELETE | `/solutions/{solution_id}` | TI/Admin | ✖ | Delete solution |
| GET | `/pdsolutions/{module}` | Public | ✔ | Product ↔ solution matrix, grouped by product |
| POST | `/pdsolutions/{module}` | TI/Admin | ✔ | Upsert product ↔ solution status/note |
| GET | `/pypcs/modules` | Public | ✔ | PYPCS module list |
| GET | `/pypcs/questions` | Public | ✔ | PYPCS question list |
| PATCH | `/pypcs/questions/{question_id}` | TI/Admin | ✔ | Edit a question description |
| POST | `/pypcs/visible-questions` | Public | ✔ | Questions visible for selected modules |
| GET | `/pypcs/submissions` | Optional | ✔ | List Product Info tickets |
| GET | `/pypcs/submissions/meta` | Optional | ✔ | Ticket counts per status tab |
| GET | `/pypcs/submissions/{submission_id}` | Optional | ✔ | Ticket detail (cells, answers, permissions) |
| GET | `/pypcs/submissions/{submission_id}/history` | Public | ✔ | Ticket edit/delete history |
| POST | `/pypcs/submissions/{submission_id}/me-review` | Product-info editor (ME/QR/admin) | ✔ | Mark/reopen ME review of owned modules |
| DELETE | `/pypcs/submissions/{submission_id}` | TI/Admin (final: Admin) | ✔ | Delete a ticket |
| POST | `/pypcs/submissions/{submission_id}/duplicate` | TI/Admin | ✔ | Copy a draft into a new draft |
| POST | `/pypcs/matrix-submission/mail-preview` | Product-info editor | ✔ | Compose the final-submit mail without saving |
| POST | `/pypcs/matrix-submission` | Product-info editor | ✔ | Create/update/finalize a ticket |
| GET | `/pypcs/option-review/meta` | TI/Admin | ✔ | Option review tab counts |
| GET | `/pypcs/option-review` | TI/Admin | ✔ | Custom "Other" values awaiting review |
| POST | `/pypcs/option-review/decision` | TI/Admin | ✔ | Approve / reject / map a custom value |
| GET | `/pypcs/action-items/meta` | Public | ✔ | Action-item counts per module group |
| GET | `/pypcs/action-items` | Public | ✔ | List/page action items |
| GET | `/pypcs/action-items/options` | Public | ✔ | Dropdown options for the action-item form |
| POST | `/pypcs/action-items` | Action-item editor | ✔ | Create action item |
| PUT | `/pypcs/action-items/{nbr}` | Action-item editor | ✔ | Update action item |
| DELETE | `/pypcs/action-items/{nbr}` | Admin | ✔ | Delete action item |
| GET | `/pypcs/product-action-matrix/meta` | Public | ✔ | Matrix tabs and totals |
| GET | `/pypcs/product-action-matrix` | Optional | ✔ | Matrix rows (full or paged) |
| GET | `/pypcs/product-action-matrix/row` | Optional | ✔ | One product/module-group row with actions |
| PUT | `/pypcs/product-action-matrix/rows` | Product-info editor | ✔ | Save decisions for one row |
| POST | `/pypcs/product-action-matrix/evidence` | Product-info editor | ✔ | Upload an evidence file |
| GET | `/pypcs/product-action-matrix/export` | Public | ✔ | Matrix as CSV |
| GET | `/chat/health` | Public | ✖ | Chat gateway configuration status |
| POST | `/chat` | Public | ✔ | AI chat with data context |

¹ Not exposed as `/api/product-basis/{module}`; reached through the legacy `/api/ti/*` and `/api/pdo/*` routes, see [below](#express-only-and-legacy-proxy-routes).

## Endpoint details

### Health

Router: [`health.py`](../hackathon-backend/app/routers/health.py).

#### `GET /health`
- **Express**: `GET /api/health`
- **Auth**: Public
- **Response**: `{ "status": "ok", "modules": { "<MODULE>": { "file", "file_is_excel_format", "row_count", "column_count" } }, "solutions": { "file", "row_count", "column_count" } }` — modules are the keys of `MODULE_CONFIG` (`STHI`, `LCBI`).
- **Note**: includes server-side file paths. <!-- TODO: confirm exposing file paths on an unauthenticated endpoint is intended -->

#### `GET /modules`
- **Express**: not proxied
- **Auth**: Public
- **Response**: `{ "items": ["STHI", "LCBI"] }`

### Auth

Router: [`auth.py`](../hackathon-backend/app/routers/auth.py). Account storage: `Auth/Users.csv` ([`app/auth.py`](../hackathon-backend/app/auth.py)). Models: `AccountRequest`, `LoginRequest`, `ApproveRequest`, `RoleChangeRequest`, `ChangePasswordRequest` (defined at the top of `auth.py`).

#### `POST /auth/request-account`
- **Express**: `POST /api/auth/request-account` (returns 201)
- **Auth**: Public
- **Body** (`AccountRequest`): `{ username (3–32), display_name (1–80), email? (≤254), password (8–128) }`. Username is lower-cased; allowed chars `a-z 0-9 . _ -`.
- **Response**: `201 { "user": PublicUser }` — new row has `role: "viewer"`, `status: "pending"`. `PublicUser` = `{ username, display_name, email, role, status, created_at, decided_by, decided_at }` (never the password hash).
- **Errors**: 409 `username_taken` / `email_in_use`; 422 `invalid_username` / `invalid_display_name` / `invalid_email`.
- **Side effects**: row appended to `Users.csv`; background email to every active admin (`notify_account_request`).

#### `POST /auth/login`
- **Express**: `POST /api/auth/login` — sets the `qm_token` cookie and returns only `{ user, expires_at }`.
- **Auth**: Public
- **Body** (`LoginRequest`): `{ username, password }`
- **Response** (FastAPI direct): `{ "token", "expires_at", "user": PublicUser }`
- **Errors**: 401 `invalid_credentials` (same response for unknown user and wrong password); 403 `account_pending` / `account_disabled`; 429 `too_many_attempts` (5 failures per username+IP or 20 per IP within 300 s; in-memory, per process; client IP from `X-Forwarded-For` only for peers in `QUALITY_MATRIX_TRUSTED_PROXIES`, default `127.0.0.1,::1`).

#### `POST /auth/change-password`
- **Express**: `POST /api/auth/change-password`
- **Auth**: User; `viewer`/guest → 403 `guest_not_allowed`
- **Body** (`ChangePasswordRequest`, extra fields forbidden): `{ current_password, new_password (8–128) }`
- **Response**: `{ "ok": true }`
- **Errors**: 400 `invalid_current_password` (counts toward the login throttle → 429); 422 `password_unchanged` (`field: new_password`).
- **Side effects**: change-log row (`entity_type: user`, `action: password_change`, field name only — no values) and an explicit audit row.

#### `POST /auth/guest`
- **Express**: `POST /api/auth/guest` — sets the `qm_token` cookie, returns `{ user, expires_at }`.
- **Auth**: Public
- **Response**: `{ "token", "expires_at", "user" }` for the shared `guest` account (created/refreshed on demand: no password, role `viewer`, status `active`).

#### `GET /auth/me`
- **Express**: `GET /api/auth/me` (clears the cookie on 401)
- **Auth**: User
- **Response**: `{ "user": PublicUser, "permissions": { "can_create_product": admin|ti, "can_edit_action_items": admin|ti|quality_rep, "is_admin": bool } }`

#### `GET /auth/users/meta`
- **Express**: `GET /api/auth/users/meta`
- **Auth**: Admin
- **Response**: `{ "tabs": [ { "key": "pending|active|rejected|disabled", "count": n } ] }`

#### `GET /auth/users`
- **Express**: `GET /api/auth/users`
- **Auth**: Admin
- **Params**: `status` (`pending|active|rejected|disabled`), `q` (≤200; matches username, display name, email), `view=page`, `limit` (1–200, default 50 when paged), `offset` (≥0).
- **Response**: un-paged `{ "users": PublicUser[] }`; **paged** (when `view=page`, `limit` or `q` is present) `{ "items", "total", "limit", "offset" }`.
- **Errors**: 422 `invalid_status`.

#### `POST /auth/users/{username}/approve`
- **Express**: `POST /api/auth/users/:username/approve` (username pre-validated)
- **Auth**: Admin
- **Body** (`ApproveRequest`): `{ "role": "admin|ti|me|quality_rep|viewer|editor" }` (`editor` is stored as `ti`)
- **Response**: `{ "user": PublicUser }` (status → `active`, `decided_by`/`decided_at` set)
- **Errors**: 404 `user_not_found`; 409 `guest_account_locked`, `cannot_change_own_role`, `not_approvable` (only `pending`/`rejected` can be approved), `last_admin`; 422 `invalid_role`, `email_required_for_me`.
- **Side effects**: change-log row (`entity_type: user`, `action: approve`; fields `status`, `role`).

#### `PATCH /auth/users/{username}/role`
- **Express**: `PATCH /api/auth/users/:username/role`
- **Auth**: Admin
- **Body** (`RoleChangeRequest`, extra fields forbidden): `{ "role": "admin|ti|me|quality_rep|viewer" }`
- **Response**: `{ "user": PublicUser }`
- **Errors**: 404 `user_not_found`; 409 `cannot_change_own_role`, `guest_account_locked`, `account_pending`, `user_not_active`, `last_admin`; 422 `invalid_role`, `email_required_for_me`.
- **Side effects**: change-log row (`action: role_change`).

#### `POST /auth/users/{username}/reject`
#### `POST /auth/users/{username}/disable`
- **Express**: `POST /api/auth/users/:username/reject` and `/disable`
- **Auth**: Admin (re-checked against the stored row inside the lock)
- **Body**: none
- **Response**: `{ "user": PublicUser }` with `status` `rejected` / `disabled`
- **Errors**: 403 `admin_required`, `cannot_change_self`; 404 `user_not_found`; 409 `guest_account_locked`, `last_admin` (cannot demote the only active admin).
- **Side effects**: change-log row (`action: reject` / `disable`).

### Admin change log

Router: [`admin.py`](../hackathon-backend/app/routers/admin.py). All three require **Admin** and share the filter params below; the log itself is written by `record_changes` ([`services/change_log.py`](../hackathon-backend/app/services/change_log.py)) from the other routers.

| Param | Notes |
|-------|-------|
| `entity_type` | one of `product_info`, `action_item`, `matrix_decision`, `user`, `option` → else 422 `invalid_entity_type` |
| `entity_id` (≤200), `username` (≤128), `q` (≤200) | exact/substring filters |
| `from`, `to` | `YYYY-MM-DD` → else 422 `invalid_date` |

#### `GET /admin/changes`
- **Express**: `GET /api/admin/changes`
- **Extra params**: `limit` (1–1000, default 200), `offset`
- **Response**: `{ "items": ChangeRow[], "total": n }`

#### `GET /admin/changes/stats`
- **Express**: `GET /api/admin/changes/stats`
- **Extra params**: `days` (1–365, default 30)
- **Response**: aggregate object from `summarize_changes` (top users, per-day buckets, …). <!-- TODO: document exact stats keys from services/change_log.py::summarize_changes -->

#### `GET /admin/changes/export.csv`
- **Express**: `GET /api/admin/changes/export.csv` — streamed through with `Cache-Control: no-store`; a proxy failure is `502 proxy_error`.
- **Response**: `text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="change-log-<YYYYMMDD>.csv"`; no paging (all matching rows).

### Product basis

Router: [`product_basis.py`](../hackathon-backend/app/routers/product_basis.py). `{module}` is case-insensitive `STHI` | `LCBI`; anything else → 404 `Unsupported module '<x>'`. Files: `TI/ProductBasisInfo_<MODULE>.csv` (see [DATA_MODEL.md](DATA_MODEL.md)). Models ([`models/common.py`](../hackathon-backend/app/models/common.py)): `ProductBasisPayload` (`product`, `prodgroup3`, `module` required, extra fields allowed), `FlexiblePayload` (any fields). None of the write endpoints writes the change log. <!-- TODO: confirm product-basis/solution/pdsolution edits are intentionally absent from the change log -->

#### `GET /schema/product-basis/{module}`
- **Express**: not proxied · **Auth**: Public · **Response**: field schema from `field_schema(config)`.

#### `GET /product-basis/{module}`
- **Express**: not exposed under this path; `GET /api/ti/sthi|lcbi` and `GET /api/pdo/sthi|lcbi` forward to `/product-basis/sthi|lcbi` (query string passed through).
- **Auth**: Public
- **Params**: `q` (substring over all values), `limit` (1–5000, default 200), `offset`
- **Response**: `{ "module": "STHI", "count", "total", "items": Row[] }`, sorted by `prodgroup3`.

#### `GET /product-basis/{module}/{prodgroup3}`
- **Express**: not proxied · **Auth**: Public · **Response**: the row · **Errors**: 404 `Product not found`.

#### `POST /product-basis/{module}`
- **Express**: not proxied · **Auth**: TI/Admin
- **Body**: `ProductBasisPayload`
- **Response**: `{ "message": "created", "item": Row }` · **Errors**: 409 `ProdGroup3 already exists`.

#### `PUT /product-basis/{module}/{prodgroup3}`
- **Express**: not proxied · **Auth**: TI/Admin · **Body**: `ProductBasisPayload` (merged over the existing row)
- **Response**: `{ "message": "updated", "item": Row }` · **Errors**: 404.

#### `PATCH /product-basis/{module}/{prodgroup3}`
- **Express**: not proxied · **Auth**: TI/Admin · **Body**: `FlexiblePayload` (`null` values ignored)
- **Response**: `{ "message": "patched", "item": Row }` · **Errors**: 404.

#### `DELETE /product-basis/{module}/{prodgroup3}`
- **Express**: not proxied · **Auth**: TI/Admin
- **Response**: `{ "message": "deleted", "item": Row }` · **Errors**: 404.

<!-- TODO: product-basis writes have no Express proxy; confirm the frontend never edits product basis through /api (or add proxies) -->

### Solutions

Router: [`solutions.py`](../hackathon-backend/app/routers/solutions.py). File: the global Solution CSV. Model `SolutionPayload` (`module`, `solution` required; `key_summary`, `excursion_related` optional; extra allowed).

#### `GET /schema/solution`
- **Express**: not proxied · **Auth**: Public · **Response**: field schema.

#### `GET /solutions`
- **Express**: `GET /api/solutions` (also reached by the legacy `/api/gl-mqr/*`, see [gaps](#gaps-and-mismatches))
- **Auth**: Public
- **Params**: `module` (case-insensitive filter), `q`, `limit` (1–5000, default 500), `offset`
- **Response**: `{ "count", "total", "items": Solution[] }`

#### `POST /solutions`
- **Express**: not proxied · **Auth**: TI/Admin · **Body**: `SolutionPayload`
- **Response**: `{ "message": "created", "item" }`; `id` is `max(existing numeric id) + 1`.

#### `PATCH /solutions/{solution_id}`
- **Express**: not proxied · **Auth**: TI/Admin · **Body**: `FlexiblePayload`
- **Response**: `{ "message": "patched", "item" }` · **Errors**: 404 `Solution not found`.

#### `DELETE /solutions/{solution_id}`
- **Express**: not proxied · **Auth**: TI/Admin
- **Response**: `{ "message": "deleted", "item" }` · **Errors**: 404.

### PdSolutions

Router: [`pdsolutions.py`](../hackathon-backend/app/routers/pdsolutions.py). `{module}` is `STHI` | `LCBI` (404 otherwise). Files: `PdO/ProductSolutionMatrix_<MODULE>.csv`.

#### `GET /pdsolutions/{module}`
- **Express**: `GET /api/pdsolutions/:module`
- **Auth**: Public
- **Params**: `q` (substring over row values)
- **Response**: `{ "module": "STHI", "total": <product count>, "items": { "<pdid>": [ { "solutionid", "solution", "status", "note" } ] } }` — solution names are joined from the Solution list; each product's list is sorted by solution id.

#### `POST /pdsolutions/{module}`
- **Express**: `POST /api/pdsolutions/:module`
- **Auth**: TI/Admin
- **Body**: `PdSolutionItem[]` — `[ { "pdid", "solutionid", "status"?, "note"? } ]` (`pdid`, `solutionid` non-empty). Matching `(pdid, solutionid)` rows (case-insensitive) are updated, others appended.
- **Response**: `{ "message": "updated", "module", "count": <items received> }`

### PYPCS modules and questions

Router: [`pypcs.py`](../hackathon-backend/app/routers/pypcs.py); models in [`models/pypcs.py`](../hackathon-backend/app/models/pypcs.py). The Express proxies for `/pypcs/*` are in [`pypcsService.js`](../hackathon-frontend/src/server/services/pypcsService.js).

#### `GET /pypcs/modules`
- **Express**: `GET /api/pypcs/modules` (no auth header forwarded; endpoint is public)
- **Response**: `{ "count", "items": Module[] }` sorted by `sort_order`.

#### `GET /pypcs/questions`
- **Express**: `GET /api/pypcs/questions` (query passed through)
- **Params**: `role` (case-insensitive filter, e.g. `TI`, `ME`)
- **Response**: `{ "count", "items": Question[] }` sorted by `sort_order`.

#### `PATCH /pypcs/questions/{question_id}`
- **Express**: `PATCH /api/pypcs/questions/:questionId`
- **Auth**: TI/Admin
- **Body** (`PYPCSQuestionDescriptionUpdate`): `{ "description": string }`
- **Response**: `{ "message": "updated", "question_id", "description" }` · **Errors**: 404 `PYPCS question not found.`
- **Side effects**: rewrites `PYPCS_Questions.csv`; no change-log row.

#### `POST /pypcs/visible-questions`
- **Express**: `POST /api/pypcs/visible-questions` (no auth header forwarded)
- **Auth**: Public
- **Body** (`PYPCSVisibleQuestionsRequest`): `{ "selected_modules": string[], "role"?: string }`
- **Response**: questions and per-module visibility computed by `build_pypcs_visible_questions` ([`services/pypcs_service.py`](../hackathon-backend/app/services/pypcs_service.py)). <!-- TODO: document the exact response keys -->

### PYPCS submissions (Product Info)

A *submission* is one Product Info ticket with status `draft` → `waiting_me` → `final`. A saved `final` ticket is immutable: saving it again (admin only) creates a **new** ticket linked through `previous_id` (`message: "revised"`). Lifecycle and mail flow: [ARCHITECTURE.md § Product Info submission lifecycle](ARCHITECTURE.md#3-product-info-submission-lifecycle).

#### `GET /pypcs/submissions`
- **Express**: `GET /api/pypcs/submissions` (auth forwarded, query passed through)
- **Auth**: Optional (anonymous sees the list without `pdo_owner_emails`)
- **Params**: `role` (e.g. `TI`/`ME`), `module`, `prodgroup3` (pipe-separated values supported), `submitted_by`, `status` (`draft|waiting_me|final`), `q` (≤200), `assigned_to_me` (bool; needs a signed-in owner), `sort` (`created_at|updated_at|product_name|prodgroup3|status`), `dir`, `limit` (1–5000, default 200), `offset`. No `view=page` / `f__` support here.
- **Response**: `{ "count", "total", "limit", "offset", "items": [ { submission_id, created_at, updated_at, submitted_by, role, selected_modules[], product_name, prodgroup3, operation, answer_count, status, previous_id, superseded_by, can_edit, can_final, can_submit_ti, can_delete, can_me_review, me_review: {total, reviewed_count, pending, complete}, pdo_owner_emails? } ] }` — default order is newest `created_at` first.

#### `GET /pypcs/submissions/meta`
- **Express**: `GET /api/pypcs/submissions/meta`
- **Auth**: Optional
- **Response**: `{ "tabs": [ {"key":"all|draft|waiting_me|final","count"} ], "total", "assigned_to_me_count"? }` (the last only for a signed-in user with an email).

#### `GET /pypcs/submissions/{submission_id}`
- **Express**: `GET /api/pypcs/submissions/:submissionId`
- **Auth**: Optional
- **Response**: `{ "submission": { …list fields, "versions" }, "answer_count", "answers": [], "cell_count", "cells": [], "superseded_by", "permissions", "me_review" }`; `versions` is a map of role scope (`ALL`, `TI`, `ME`, …) → version string to echo back as `expected_version`.
- **Errors**: 404 `PYPCS submission not found.`

#### `GET /pypcs/submissions/{submission_id}/history`
- **Express**: `GET /api/pypcs/submissions/:submissionId/history` (no auth header forwarded)
- **Auth**: Public
- **Response**: a bare **array** (not an object), newest first: `[ { "history_id", "action", "changed_at", "changed_by", "reason" } ]`. An unknown id yields `[]`, not 404.

#### `POST /pypcs/submissions/{submission_id}/me-review`
- **Express**: `POST /api/pypcs/submissions/:submissionId/me-review`
- **Auth**: Product-info editor, then in code: only `admin`, `me`, `quality_rep` (403 `role_forbidden` for `ti`). Owner-scoped roles may only act on modules whose PdO owner email is theirs; admin may act for any owned module.
- **Body** (`PYPCSMeReviewRequest`): `{ "reviewed": true, "modules"?: string[] }` — `modules` defaults to every module the caller may review; `reviewed: false` reopens.
- **Response**: `{ "submission_id", "me_review": { total, reviewed_count, pending, complete, … } }`
- **Errors**: 403 `me_no_owned_modules`, `forbidden_modules` (+`fields`); 404; 409 `not_waiting_me`, `no_review_modules`; 400 with `missing_required` (required ME fields empty while marking reviewed).
- **Side effects**: change-log rows; when the last owned module is marked reviewed, an email to the TI submitter (`notify_me_review_complete`, background).

#### `DELETE /pypcs/submissions/{submission_id}`
- **Express**: `DELETE /api/pypcs/submissions/:submissionId` (query passed through)
- **Auth**: TI/Admin; deleting a `final` ticket needs `admin` (403 `admin_required`)
- **Params**: `edit_reason` (stored in history for final tickets)
- **Response**: `{ "message": "deleted", "submission_id" }` · **Errors**: 404.
- **Side effects**: removes the rows from `PYPCS_Submissions.csv` and `PYPCS_SubmissionCells.csv`; history row for final tickets; change-log row (`product_info`, `delete`); matrix cache invalidated.

#### `POST /pypcs/submissions/{submission_id}/duplicate`
- **Express**: `POST /api/pypcs/submissions/:submissionId/duplicate` (no body; send a JSON content type)
- **Auth**: TI/Admin
- **Response**: `201 { "message": "duplicated", "submission_id" (new), "duplicated_from", "created_at", "updated_at": "", "status": "draft", "selected_modules", "role", "cell_count", "versions" }`
- **Errors**: 404; 409 `not_draft` (only drafts can be duplicated).
- **Side effects**: new draft owned by the caller, history + change-log rows.

#### `POST /pypcs/matrix-submission/mail-preview`
- **Express**: `POST /api/pypcs/matrix-submission/mail-preview`
- **Auth**: Product-info editor
- **Body** (`PYPCSMatrixMailPreviewRequest`): `{ selected_modules[], cells[ {question_id, module_key, answer} ], submission_id?, product_name?, prodgroup3? }`
- **Response**: from `build_final_submission_preview`: derived To/Cc (editable), fixed admin Bcc, rendered subject and bodies. Nothing is saved or sent.
- **Errors**: 400 `selected_modules is required.` / `cells is required.`

#### `POST /pypcs/matrix-submission`
- **Express**: `POST /api/pypcs/matrix-submission` (body up to 35 MB)
- **Auth**: Product-info editor. `me`/`quality_rep`: must use `role: "ME"`, can only update an existing ticket without changing its status, and only cells of owned modules.
- **Body** (`PYPCSMatrixSubmissionRequest`): `{ selected_modules[], cells[ {question_id, module_key, answer} ], role?, submitted_by?, product_name?, prodgroup3?, operation?, submission_id? (update in place), status: "draft"|"waiting_me"|"final" (default draft), expected_version?, edit_reason?, mail_reviewed: bool, mail_to?: string[], mail_cc?: string[] }`
- **Response**: `{ "message": "created|updated|revised", "submission_id", "previous_id", "created_at", "updated_at", "status", "selected_modules", "role", "cell_count", "submission_file", "cell_file", "versions" }` <!-- TODO: submission_file/cell_file expose server paths in the response -->
- **Errors**:
  - 400 `selected_modules is required.` / `cells is required.`; 400 `{message, missing_required[]}` for required cells empty at the chosen status.
  - 403 `me_cannot_change_status`, `me_cannot_create`, `me_no_owned_modules`, `forbidden_fields` (+`fields`), `admin_required` (editing a `final` ticket needs admin).
  - 409 `conflict` (`current_versions`, or "deleted by someone else").
  - 422 `mail_review_required` (final save without `mail_reviewed: true`), invalid/empty `mail_to`/`mail_cc`, `product_group_email` required, invalid email lists (≤10 addresses per owner/group cell, ≤50 reviewed recipients).
- **Side effects**: rewrites submissions/cells CSVs (+history); change-log rows; matrix cache invalidated; background mail on transition to `final` (`notify_final_submission`, honours reviewed To/Cc; admins on Bcc) and the first transition to `waiting_me` (`notify_waiting_me_submission`, sent once per ticket). Mail is only logged when `QUALITY_MATRIX_MAIL_TRANSPORT=log` or SMTP host is unset.

### PYPCS option review

Router: [`option_review.py`](../hackathon-backend/app/routers/option_review.py); logic in [`services/option_review_service.py`](../hackathon-backend/app/services/option_review_service.py). Review of custom "Other" values typed into option questions. All three: **TI/Admin**.

#### `GET /pypcs/option-review/meta`
- **Express**: `GET /api/pypcs/option-review/meta`
- **Response**: `{ "tabs": [ {"key":"pending|approved|mapped|rejected|all","count"} ] }`

#### `GET /pypcs/option-review`
- **Express**: `GET /api/pypcs/option-review` (query passed through)
- **Params**: `status` (`pending` default, `approved|mapped|rejected|all`; else 422 `invalid_status`), `view=page`, `q` (≤200), `question_id` (≤100), `limit` (1–200, default 50), `offset`
- **Response**: without `view=page`: `{ "items", "counts" }`; with `view=page`: paged items (each with `submissions[ {submission_id, product_name, module_key, status} ]`) plus paging fields. <!-- TODO: confirm exact paged envelope keys (list_option_reviews_page return) -->

#### `POST /pypcs/option-review/decision`
- **Express**: `POST /api/pypcs/option-review/decision`
- **Body** (`OptionReviewDecisionRequest`): `{ question_id, value, action: "approve"|"reject"|"map", module_key?, mapped_to?, operation_description?, note? }`
- **Response**: `{ "status", "changed", "option_added", "updated_cells", "updated_submissions" }`
- **Errors** (all `{code, message}`): 404 `not_found`; 403 `admin_required` (changing values in final tickets); 422 `invalid_action`, `value_required`, `value_too_long`, `invalid_value`, `formula_prefix`, `note_too_long`, `note_required` (map in final tickets), `not_option_question`, `unknown_module`, `invalid_operation`, `description_required`, `invalid_description`, `already_option`, `map_not_supported`, `invalid_map_target`; 500 `malformed_csv`.
- **Side effects**: updates `PYPCS_Questions.csv` options and affected submission cells; change-log rows (`entity_type: option`).

### PYPCS action items (View 2)

Actionable items checklist (`PYPCS_ActionItems.csv`). Model `PYPCSActionItemRequest` (extra fields forbidden): `expected_version?`, `event_id`, `module[]`, `ar_follow_up`, `actionable_item`, `reference`, `description`, `package[]`, `bare_die_lid[]`, `foveros[]`, `segment[]`, `xvi_tool_type[]`, `xvi_tool_comment`, `lts_ball[]`, `hdmx_ap_pan[]`, `update_by` (overwritten server-side with the caller's username), `scenario`. Text ≤ 5000 chars, lists ≤ 100 items. Item shape returned: those fields plus `nbr`, `updated_at`, `version`.

#### `GET /pypcs/action-items/meta`
- **Express**: `GET /api/pypcs/action-items/meta` · **Auth**: Public
- **Response**: `{ "tabs": [ {"key","label","count"} ], "total" }` — one tab per module group.

#### `GET /pypcs/action-items`
- **Express**: `GET /api/pypcs/action-items` (query passed through) · **Auth**: Public
- **Params**: `view=page`, `module` (module group; unknown → 422 `module`), `q` (≤200), `sort` (`nbr|event_id|actionable_item|reference|description|update_by|scenario|updated_at`), `dir` (default `asc`), `limit` (1–200, default 50), `offset`, plus [`f__<column>`](#column-filters-f__column).
- **Response**: without `view=page`: `{ "count", "items": ActionItem[] }` (everything, ignoring all other params). With `view=page`: `{ "module", "items", "total", "limit", "offset" }`.

#### `GET /pypcs/action-items/options`
- **Express**: `GET /api/pypcs/action-items/options` (no auth header forwarded) · **Auth**: Public
- **Response**: option lists for the form (`build_action_item_options`). <!-- TODO: document exact keys -->

#### `POST /pypcs/action-items`
- **Express**: `POST /api/pypcs/action-items` · **Auth**: Action-item editor
- **Body**: `PYPCSActionItemRequest`
- **Response**: `201 ActionItem` (`nbr` = max existing + 1)
- **Errors**: 422 field errors from `validate_action_item`.
- **Side effects**: appends to the CSV, change-log row (`action_item`, `create`), matrix cache invalidated.

#### `PUT /pypcs/action-items/{nbr}`
- **Express**: `PUT /api/pypcs/action-items/:nbr` · **Auth**: Action-item editor
- **Body**: `PYPCSActionItemRequest` (full replace; send `expected_version` from the last read)
- **Response**: `ActionItem`
- **Errors**: 404 `PYPCS action item not found.`; 409 `conflict` (+`current`); 422.
- **Side effects**: as create (`update`).

#### `DELETE /pypcs/action-items/{nbr}`
- **Express**: `DELETE /api/pypcs/action-items/:nbr` (query passed through) · **Auth**: Admin
- **Params**: `expected_version?`
- **Response**: `{ "deleted": true, "nbr" }` · **Errors**: 404; 409 `conflict` (+`current`).
- **Side effects**: change-log row (`delete`), matrix cache invalidated.

### PYPCS product action matrix (View 3)

Router: [`product_action_matrix.py`](../hackathon-backend/app/routers/product_action_matrix.py); logic in [`services/product_action_matrix_service.py`](../hackathon-backend/app/services/product_action_matrix_service.py). The matrix is generated from submissions × action items; reviewer **decisions** are stored in `View3/PYPCS_ProductActionDecisions.csv` (see [DATA_MODEL.md](DATA_MODEL.md)). A row is identified by `(product_key, module_group)`. Decision `status` ∈ `Yes`, `Pending`, `NoGo`, `NA` or blank. Express forwards these routes with the raw-response proxy (status/body/`content-type`/`content-disposition` unchanged).

#### `GET /pypcs/product-action-matrix/meta`
- **Express**: `GET /api/pypcs/product-action-matrix/meta` · **Auth**: Public
- **Response**: `{ "tabs": [ {"key","label","count","action_count"?} ], "total_products", "generated_at" }` — first tab is `All`, then one per module group.

#### `GET /pypcs/product-action-matrix`
- **Express**: `GET /api/pypcs/product-action-matrix` (auth + query forwarded) · **Auth**: Optional (adds `can_edit` per row; owner-scoped roles get `true` only for owned rows)
- **Params**: `module_group`, `prodgroup3`, `view=page`, `fields=summary` (page mode only: slim rows), `q` (≤200), `needs_review` (bool), `sort` (`product_name|review_status|completion|prodgroup3|module_group`), `dir`, `limit` (1–200, default 50), `offset`, plus [`f__<column>`](#column-filters-f__column) (page mode only).
- **Response**: without `view=page`: `{ "rows": [], "actions": [], … }` (all rows for the group). With `view=page`: `{ "module_group", "actions", "overall", "action_stats", "items", "total", "limit", "offset" }`; each item carries `review_status`, `completion {pct,…}`, `cells` keyed by action number, `can_edit`.

#### `GET /pypcs/product-action-matrix/row`
- **Express**: `GET /api/pypcs/product-action-matrix/row`
- **Auth**: Optional
- **Params**: `product_key` (1–500, required), `module_group` (1–200, required)
- **Response**: `{ "row": {…, "can_edit"}, "actions": [ {"nbr", …} ], … }` · **Errors**: 404 `{field: product_key}`.

#### `PUT /pypcs/product-action-matrix/rows`
- **Express**: `PUT /api/pypcs/product-action-matrix/rows`
- **Auth**: Product-info editor; `me`/`quality_rep` only for rows of modules they own (403 `forbidden_rows`).
- **Body** (free-form object validated in code; the unused model `ProductActionMatrixRowUpdate` in `models/pypcs.py` is not applied):
  ```json
  { "product_key": "…", "module_group": "…", "mode": "draft|final",
    "cells": [ { "action_nbr": 12, "status": "Yes", "comment": "…",
                 "evidence": ["file.png"], "expected_version": "…" } ] }
  ```
  `mode` defaults to `final`. `evidence`: ≤ 20 plain file names (no `/ \ |`, ≤ 200 chars) previously uploaded via the evidence endpoint.
- **Response**: the updated row (same shape as one `rows[]` entry).
- **Rules** (422 `{field, message}`): `action_nbr` must be tagged for the module group; `comment` ≤ 2000; in `final` mode a non-blank status needs a comment and `NoGo` needs at least one evidence file. A blank status clears the decision.
- **Errors**: 404 `product_key`; 409 `conflict` with `conflicts[]` (per-action `current` incl. `version`).
- **Side effects**: rewrites the decisions file, rebuilds the matrix cache, one change-log row per changed cell (`matrix_decision`, shared `request_id`).

#### `POST /pypcs/product-action-matrix/evidence`
- **Express**: `POST /api/pypcs/product-action-matrix/evidence` — JSON/base64 through the normal 35 MB body limit (not multipart).
- **Auth**: Product-info editor (owner-scoped as above)
- **Body** (`EvidenceUploadRequest`): `{ product_key, module_group, action_nbr, filename, content_base64 }` (`data:` URL prefix tolerated)
- **Response**: `{ "filename", "folder", "path" }` — `filename` is the stored (sanitised, de-duplicated `name (2).ext`) name to put into a decision's `evidence`.
- **Errors**: 422 (empty filename, invalid base64, empty file, **> 25 MB** decoded, `action_nbr` not tagged); 404 `product_key`; 403 `forbidden_rows`; 502 `evidence_store_failed` (share not writable).
- **Side effects**: writes the file under `EVIDENCE_DIR/<product folder>/` (env `QUALITY_MATRIX_EVIDENCE_DIR`).

#### `GET /pypcs/product-action-matrix/export`
- **Express**: `GET /api/pypcs/product-action-matrix/export` (query passed through; **no auth header forwarded**)
- **Auth**: Public
- **Params**: `module_group` (unknown → 422 `module_group`)
- **Response**: `text/csv; charset=utf-8` with BOM, `Content-Disposition: attachment; filename="PYPCS_ProductActionMatrix[_<group>].csv"`.

### Chat

Router: [`chat.py`](../hackathon-backend/app/routers/chat.py); model `AIChatRequest`/`AIChatResponse` in [`models/chat.py`](../hackathon-backend/app/models/chat.py). Backed by the NYRA gateway; flow in [ARCHITECTURE.md § Chat request](ARCHITECTURE.md#5-chat-request-with-context-and-retrieval).

#### `GET /chat/health`
- **Express**: not proxied · **Auth**: Public
- **Response**: `{ "status": "ok", "nyra_api_key_configured": bool, "nyra_services_installed": bool, "model" }`

#### `POST /chat`
- **Express**: `POST /api/chat`
- **Auth**: Public <!-- TODO: chat is unauthenticated and spends gateway quota; confirm this is intended -->
- **Body** (`AIChatRequest`): `{ "message": string (min 1), "history": [ {"role":"user|assistant","content":"…"} ] }` — only the last 10 history items are used.
- **Response** (`AIChatResponse`): `{ "answer", "model" }`
- **Errors**: 500 with a string `detail` when the gateway client is not configured/installed or the call fails (Express returns it as `{"code":"chat_error","message":…}`).

## Express-only and legacy proxy routes

| Express route | Forwards to | Notes |
|---------------|-------------|-------|
| `POST /api/auth/logout` | — (no backend call) | Clears the `qm_token` cookie, returns 204. Tokens stay valid until expiry (stateless). |
| `GET /api/ti/sthi`, `GET /api/ti/lcbi` | `GET /product-basis/sthi`, `/product-basis/lcbi` | [`tiService.js`](../hackathon-frontend/src/server/services/tiService.js) |
| `GET /api/pdo/sthi`, `GET /api/pdo/lcbi` | `GET /product-basis/sthi`, `/product-basis/lcbi` | [`pdoService.js`](../hackathon-frontend/src/server/services/pdoService.js); identical target to `ti` |
| `GET /api/gl-mqr/sthi`, `GET /api/gl-mqr/lcbi` | `GET /solutions/sthi`, `/solutions/lcbi` | [`glMqrService.js`](../hackathon-frontend/src/server/services/glMqrService.js) — **target does not exist**, see below |

## Gaps and mismatches

Found while cross-checking `routers/` against `routes/api.js` and `routes/api/*.js`:

1. **GL-MQR proxy targets a non-existent route.** `/api/gl-mqr/sthi|lcbi` forward to `/solutions/sthi|lcbi`. FastAPI only has `GET /solutions` (module via `?module=`), and `/solutions/{solution_id}` exists only for `PATCH`/`DELETE`, so the forwarded `GET` returns 405 (→ passed through as a 4xx). <!-- TODO: point glMqrService at `/solutions?module=sthi|lcbi` or remove the routes; check whether the frontend still calls them -->
2. **FastAPI routes with no Express proxy** (callable only against FastAPI directly): `GET /modules`, `GET /schema/product-basis/{module}`, `GET /schema/solution`, all of `GET|POST|PUT|PATCH|DELETE /product-basis/{module}[/{prodgroup3}]` (reads only via the `ti`/`pdo` aliases), `POST|PATCH|DELETE /solutions[/{solution_id}]`, `GET /chat/health`. <!-- TODO: confirm these are intentionally unreachable from the browser -->
3. **Proxy with no FastAPI route**: `POST /api/auth/logout` is handled entirely in Express (by design; listed above). No other Express route lacks a FastAPI target besides item 1.
4. **Duplicate aliases**: `/api/ti/*` and `/api/pdo/*` hit the same backend routes.
5. **Inconsistent auth forwarding in `pypcsService.js`**: `modules`, `questions` (GET), `visible-questions`, `submissions/{id}/history`, `action-items/options` and `product-action-matrix/export` do not forward the caller's credentials. All of them are public on the backend today, so there is no functional effect, but adding a guard on the backend later would break them. <!-- TODO: forward auth consistently if any of these become protected -->
6. **Public endpoints worth reviewing**: `GET /health` (file paths), `POST /chat` (gateway quota), `GET /pypcs/product-action-matrix/export` (full matrix CSV), `GET /pypcs/submissions/{id}/history`. Left unchanged here; listed for the maintainers.
7. **`ProductActionMatrixRowUpdate` / `ProductActionMatrixCellUpdate`** in `models/pypcs.py` are not used by `PUT /pypcs/product-action-matrix/rows`, which validates a raw dict instead. <!-- TODO: remove or adopt the models -->
8. **Error envelope drift**: some routes use plain-string `detail`, others `{code,message}` or `{field,message}` (see [Error format](#error-format)); Express adds its own un-nested `{code}` bodies (415/403/502).

