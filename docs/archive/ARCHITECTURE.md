> **ARCHIVED.** This file is a frozen legacy dump kept for historical reference.
> The active agent docs start at [docs/README.md](../README.md).

---

# Architecture

Developer-facing overview of Quality Matrix. For end-user instructions see [USER_GUIDE.md](USER_GUIDE.md);
for setup and run steps see the root [README.md](../README.md). Related docs: [API_ENDPOINTS.md](API_ENDPOINTS.md)
(routes) and [DATA_MODEL.md](DATA_MODEL.md) (CSV files and columns).

## Overview

Quality Matrix is a React single-page app plus a FastAPI API for product information, PYPCS quality
submissions ("Product Info"), actionable items (View 2), the Quality Product Matrix (View 3), user
accounts, and an AI chat assistant. There is **no database**: the API reads and rewrites CSV files under a
data directory (`DATA_DIR`, locally `hackathon-backend/data`, in production a mounted network share). The
browser never calls FastAPI directly; it talks to an Express server (which also hosts the Vite client) that
proxies `/api/*` to FastAPI.

Two modules are supported: **STHI** and **LCBI** (`MODULE_CONFIG` in
[`app/schema_config.py`](../hackathon-backend/app/schema_config.py)).

## Stack

Versions come from the manifests; `^` ranges are npm ranges from `package.json`, not lockfile-resolved versions.

| Layer | Technology | Version | Source |
|-------|-----------|---------|--------|
| Backend language | Python | 3.12 (Docker base image) | [`Dockerfile`](../hackathon-backend/Dockerfile) |
| Backend framework | FastAPI | 0.115.6 | [`requirements.txt`](../hackathon-backend/requirements.txt) |
| ASGI server | uvicorn[standard] (1 worker) | 0.32.1 | `requirements.txt`, Dockerfile `CMD` |
| XLSX support | openpyxl | 3.1.5 | `requirements.txt`; used by `app/io/csv_excel.py` |
| Other Python deps | polars (unpinned), pywin32 >=306 (Windows only) | — | `requirements.txt`; <!-- TODO: no import of polars/pywin32 found in app/ or scripts/; confirm if still needed --> |
| AI chat client | `nyra-services` (internal package) | installed at Docker build | [`docker-compose.yaml`](../docker-compose.yaml), [`chat_service.py`](../hackathon-backend/app/services/chat_service.py) |
| Frontend runtime | Node.js | 20 (Docker base image) | [`Dockerfile`](../hackathon-frontend/Dockerfile) |
| UI library | React / react-dom | ^18.3.1 | [`package.json`](../hackathon-frontend/package.json) |
| Build tool | Vite (+ `@vitejs/plugin-react`) | ^6.0.1 | `package.json` |
| API proxy / server | Express | ^5.1.0 | `package.json` |
| Dev bridge | vite-express | ^0.21.1 | `package.json` |
| Server HTTP client | axios | ^1.15.2 | `package.json` |
| State / data fetching | Redux Toolkit (RTK Query), react-redux | ^2.11.2, ^9.2.0 | `package.json` |
| Routing | react-router-dom | ^6.30.3 | `package.json` |
| Tables | @tanstack/react-table | ^8.21.3 | `package.json` |
| Styling | Tailwind CSS | ^3.4.17 | `package.json` |
| Component kit | shadcn/ui (New York style) on Radix UI; `shadcn` CLI | ^4.1.2 (CLI) | `package.json`, [`components.json`](../hackathon-frontend/components.json) |
| Chat UI | Ant Design X (`@ant-design/x`) + `antd` | ^2.10.0, ^6.6.8 | `package.json` |
| Forms / validation | react-hook-form + zod | ^7.72.0, ^4.3.6 | `package.json` |
| Other UI libs | recharts ^2.15.4, @xyflow/react ^12.10.2, framer-motion ^12.38.0, sonner ^2.0.7, lucide-react ^1.16.0, xlsx ^0.18.5 | — | `package.json` |
| Dependencies present but unused? | ioredis ^5.10.1, multer ^2.1.1 | — | `package.json`; `ioredis` is flagged as possibly unused in [`hackathon-frontend/AGENTS.md`](../hackathon-frontend/AGENTS.md) <!-- TODO: confirm multer usage --> |
| Lint | ESLint (flat config) | ^9.39.4 | `package.json`, [`eslint.config.js`](../hackathon-frontend/eslint.config.js) |

## System Diagram

```text
 Browser (React SPA, RTK Query, baseUrl "/api")
    |  HTTPS/HTTP: static assets + /api/*   (cookie qm_token, httpOnly)
    v
 Express + vite-express   :5173 dev (PORT) / :8005 Docker
    |  /api middleware: JSON-only mutations, Origin check, 35 MB body limit
    |  forwardRequest(): ${DJANGO_BASE_URL}${path}  (+ Authorization: Bearer <qm_token>)
    |  (DJANGO_BASE_URL is a legacy name: it points at FastAPI)
    v
 FastAPI (uvicorn, 1 worker)   :8004 (README local run) / :8004 Docker
    |-- reads/rewrites CSV (and optional XLSX) under DATA_DIR  --> local ./data or mounted share (/app/data)
    |-- SMTP relay (notification mail; or log-only transport)
    |-- NYRA LLM gateway (chat; needs NYRA_API_KEY + nyra-services)
    `-- evidence files  --> QUALITY_MATRIX_EVIDENCE_DIR (one folder per product)
```

`/health` and `/docs` (FastAPI Swagger) are served by FastAPI directly on :8004 (see README "Verify").

## Directory Structure

```text
TheMatrix/
|-- docker-compose.yaml            # frontend (:8005) + backend (:8004) services
|-- README.md                      # setup, run, config, troubleshooting
|-- AGENT_GUIDE_race-condition-review.md  # review guide for concurrency work
|-- docs/                          # this documentation (+ USER_GUIDE.md, screenshots/, mail setup notes)
|-- hackathon-backend/             # FastAPI app (see hackathon-backend/AGENTS.md)
|   |-- main.py                    # shim: `from app.main import app`
|   |-- app/
|   |   |-- main.py                # app factory: logging, legacy-data check, CORS, audit middleware, routers
|   |   |-- config.py              # env loading (.env.production), DATA_DIR, auth/mail/SMTP settings
|   |   |-- auth.py                # scrypt hashes, signed bearer tokens, roles, dependencies, audit log
|   |   |-- schema_config.py       # MODULE_CONFIG (STHI/LCBI), field maps, FIELD_LABELS
|   |   |-- routers/               # one APIRouter per feature area (10 files)
|   |   |-- services/              # feature logic: pypcs, product-action matrix, notifications, chat, permissions, ...
|   |   |-- io/                    # csv_excel, generic_csv, concurrency (locks/atomic write), table_filters
|   |   `-- models/                # Pydantic request/response models (chat, common, pypcs)
|   |-- scripts/                   # migrate_data_layout.py, normalize_module_keys.py, import_quality_matrix_xlsx.py
|   |-- tests/                     # pytest suite (copies data/ to a temp dir)
|   |-- data/                      # CSV data: Auth/, QualityMatrix/(Settings/), View2/, View3/, TI/, PdO/, GL-MQR/, backups/
|   |-- alembic/                   # contains only __pycache__ <!-- TODO: leftover; no migrations -->
|   |-- Dockerfile, .env.example   # image build; env template
|   `-- requirements.txt
|-- hackathon-frontend/            # React client + Express proxy (see hackathon-frontend/AGENTS.md)
|   |-- src/server/                # Express: server.js, config/env.js, routes/api.js + routes/api/*, services/*, utils/
|   |-- src/client/                # React: main.jsx, app/ (store + RTK Query), features/, routes/, shared/
|   |-- vite.config.js             # aliases: @/ -> src/client, ~/ -> src/server
|   |-- Dockerfile                 # multi-stage Node 20 build; serves dist/ via Express
|   `-- package.json, eslint.config.js, tailwind.config.js, components.json
`-- hackathon-frontend-template/   # only a .env.development stub; not referenced by compose or docs <!-- TODO: confirm purpose / remove -->
```

## Frontend Architecture

### Two code trees, two aliases

| Alias | Resolves to | Used for |
|-------|-------------|----------|
| `@/` | `hackathon-frontend/src/client/` | UI, features, shared lib, hooks, routes |
| `~/` | `hackathon-frontend/src/server/` | Express config, services, utils, routes |

### Features (`src/client/features/`)

| Feature | Purpose | Route (title) |
|---------|---------|---------------|
| `home` | Landing page, workspace cards, `NotFound` | Home (`/`) |
| `productInfo` | PYPCS Product Info: submission form (`PYPCSMatrixSubmission`), review list (`PYPCSSubmissionsReview`), field-option review (`PYPCSFieldOptions`), `pypcsApi.js` | Product Info |
| `actionableItems` | View 2 action items table and `ActionItemForm` | Actionable Items |
| `qualityProductMatrix` | View 3 product/action decision matrix, `RowEditor` | Quality Product Matrix |
| `chatbot` | AI chat page (Ant Design X) | Chat |
| `auth` | `LoginPage`, `RequestAccountPage`, admin `UsersPage` (Users, Activity, Dashboard tabs) | Users (admin only) |
| `ti`, `pdo`, `gl-mqr` | Product-basis / solution tables for STHI and LCBI | **No active route** (commented out in `routes.js`) |

Routes are declared in [`src/client/routes/routes.js`](../hackathon-frontend/src/client/routes/routes.js) with
`React.lazy()` and mounted by [`App.jsx`](../hackathon-frontend/src/client/routes/App.jsx). Legacy paths
`/pypcs/*`, `/view-2/*`, `/view-3/*` redirect to the current Product Info, Actionable Items and Quality
Product Matrix paths. All app routes sit under `RequireAuth` and `AppLayout` (sidebar); `adminOnly` routes
are hidden from non-admins in the sidebar and home page.

### Data fetching (RTK Query)

- [`src/client/app/store.js`](../hackathon-frontend/src/client/app/store.js) holds only the `apiSlice` reducer and middleware.
- [`apiSlice.js`](../hackathon-frontend/src/client/app/api/apiSlice.js): `fetchBaseQuery({ baseUrl: '/api' })`;
  a 401 on any mutation invalidates the `Auth` tag so the session is re-checked.
- Feature APIs use `apiSlice.injectEndpoints()` in `src/client/app/api/` (`authApi`, `adminApi`, `chatApi`,
  `pypcsSubmissionsApi`, `pypcsActionItemsApi`, `pypcsOptionReviewApi`, `productActionMatrixApi`, `tiApi`,
  `pdoApi`, `solutionApi`, `pdSolutionApi`, `glMqrApi`, `healthApi`).
- Cache tags: `PdSolution`, `PYPCSActionItem`, `ProductActionMatrix`, `PYPCSSubmissions`, `Auth`, `Users`,
  `Changes`, `PYPCSQuestions`, `PYPCSOptionReview`. Endpoints declare `providesTags`/`invalidatesTags`.

### Auth state

- The login response sets an **httpOnly, SameSite=strict** cookie `qm_token` on the Express response
  ([`authService.js`](../hackathon-frontend/src/server/services/authService.js)); `Secure` follows
  `COOKIE_SECURE`. The browser JavaScript never reads the token.
- The client learns who is signed in via `GET /api/auth/me` (`useGetMeQuery`, wrapped by
  [`useAuth.js`](../hackathon-frontend/src/client/shared/hooks/useAuth.js)).
- Express's [`forwardRequest`](../hackathon-frontend/src/server/utils/forwardRequest.js) forwards an incoming
  `Authorization` header, or builds `Bearer <qm_token>` from the cookie, and sets `X-Forwarded-For`.
- `localStorage` is used only for UI preferences (theme, font scale, table density, home page state).

### Shared data-table kit (`src/client/shared/components/data-table/`)

| File | Role |
|------|------|
| `data-table.jsx` | TanStack Table wrapper used by feature tables |
| `ServerPagination.jsx`, `ClientPagination.jsx`, `pagination.jsx` | Server-side vs client-side paging |
| `column-header-menu.jsx` | Per-column sort + filter menu (used by Actionable Items and View 3) |
| `active-filters.jsx` | Filter chips |
| `toolbar.jsx`, `column-header.jsx` | Toolbar and header primitives |

[`useServerTable.js`](../hackathon-frontend/src/client/shared/hooks/useServerTable.js) sends debounced `q`, `sort`, `dir`, paging and
`f__<column>` filter params (per [`hackathon-frontend/AGENTS.md`](../hackathon-frontend/AGENTS.md)).

### Express server (`src/server/`)

| Piece | Behavior |
|-------|----------|
| [`server.js`](../hackathon-frontend/src/server/server.js) | `cors`, `cookie-parser`, `express.json({limit:'35mb'})`; binds `0.0.0.0:$PORT`; `ViteExpress.bind` (dev middleware or static `dist/` in production) |
| `protectApiMutations` (for `/api`) | POST/PUT/PATCH/DELETE must be `application/json` (bodiless DELETE allowed) else 415 `unsupported_media_type`; cross-origin requests not in `ALLOWED_ORIGINS` get 403 `bad_origin` |
| [`routes/api.js`](../hackathon-frontend/src/server/routes/api.js) | Mounts `routes/api/*` (health, ti, pdo, solutions, pdSolutions, glMqr, chat, auth, admin) and declares all `/pypcs/*` routes inline |
| `services/*.js` | One function per proxied endpoint, calling `forwardRequest(path, req)`; [`pypcsService.js`](../hackathon-frontend/src/server/services/pypcsService.js) also has `proxyRawRequest` for binary/CSV responses and evidence upload |
| [`config/env.js`](../hackathon-frontend/src/server/config/env.js) | Loads `.env.<NODE_ENV>` from the frontend root with `dotenv` |

`forwardRequest` builds `${DJANGO_BASE_URL}${path}`: Express mounts under `/api` and the FastAPI routes have
**no** `/api` prefix. (The frontend `AGENTS.md` says the opposite; the code and root README are correct.)
A new FastAPI endpoint needs a matching Express route and service function, otherwise the browser gets 404.

## Backend Architecture

### Layers

| Layer | Location | Responsibility |
|-------|----------|----------------|
| App factory | [`app/main.py`](../hackathon-backend/app/main.py) | Logging setup, mail-transport warning, refuses to start if legacy root-level data files exist in `DATA_DIR`, CORS (`ALLOWED_ORIGINS`), startup `bootstrap_admin()`, audit middleware, router wiring |
| Routers | `app/routers/` | `health`, `auth`, `product_basis`, `solutions`, `pdsolutions`, `pypcs`, `option_review`, `product_action_matrix`, `chat`, `admin`; no router prefixes |
| Services | `app/services/` | `pypcs_service`, `product_action_matrix_service`, `permissions`, `me_review`, `notification_service`, `change_log`, `submission_history`, `option_review_service`, `chat_service`, `chat_context`, `chat_retrieval` |
| IO | `app/io/` | `csv_excel` (`read_data`/`write_data`, auto-detects real xlsx vs CSV), `generic_csv` (schema-less CSV for PYPCS), `concurrency`, `table_filters` (`f__<column>` filters) |
| Models | `app/models/` | Pydantic request/response models (`chat`, `common`, `pypcs`) |
| Schema config | [`app/schema_config.py`](../hackathon-backend/app/schema_config.py) | Per-module file, `fields`, `original_to_fe`, `fe_to_original`, `FIELD_LABELS` (all four must stay in sync) |

### Concurrency and write safety

All in [`app/io/concurrency.py`](../hackathon-backend/app/io/concurrency.py):

| Mechanism | Behavior |
|-----------|----------|
| `locked_files(*targets)` | In-process `RLock` per absolute path, acquired in sorted order; 30 s timeout then 503 `{"code":"busy"}`. Every read-modify-write wraps all touched files |
| `atomic_write_bytes` | Write temp file in the same directory, `fsync`, `os.replace` |
| `retry_file_in_use` | Retries up to 10 times at 0.3 s on `PermissionError` (e.g. file open in Excel), then 503 `busy` |
| `record_version` | SHA-256 of normalized fields, first 16 hex chars; used as the row `version` |
| `expected_version` | Editable endpoints accept it; a mismatch returns 409 `{"code":"conflict"}` |
| Single worker | Locks are in-process, so run **one** uvicorn worker (Dockerfile uses `--workers 1`) and one backend per data share |

### Other conventions

- **Module key canonicalization**: module keys use the exact spelling in `QualityMatrix/Settings/PYPCS_Modules.csv`
  (`canonical_module_key` in `pypcs_service.py`); never uppercase them. Maintenance script:
  `scripts/normalize_module_keys.py` (see [`hackathon-backend/AGENTS.md`](../hackathon-backend/AGENTS.md)).
- **Row identity**: product-basis rows by `prodgroup3`, solutions by `id`, action items by `nbr`,
  submissions by `submission_id`.
- **Matrix cache**: the product/action matrix is cached and rebuilt on demand
  (`invalidate_product_action_matrix_cache()` is called after relevant writes).
- **Audit and change logs**: the HTTP middleware appends every authenticated POST/PUT/PATCH/DELETE (except
  login, request-account, change-password) to `Auth/AuditLog.csv`; field-level changes go to
  `Auth/ChangeLog.csv`; mail attempts to `Auth/MailLog.csv`.
- **Data migration**: `scripts/migrate_data_layout.py` moves legacy root-level files into the subfolder layout.

## Key Flows

### 1. Login and bearer token

1. SPA `POST /api/auth/login` → Express `authService` → FastAPI `POST /auth/login`.
2. FastAPI verifies the scrypt hash (rejects `pending` accounts with 403 `account_pending`), returns a signed
   token with `expires_at` (HMAC-SHA256 over `{sub, iat, exp}`, TTL `QUALITY_MATRIX_TOKEN_TTL_HOURS`).
3. Express stores it in the `qm_token` cookie (httpOnly, SameSite=strict, `maxAge` from expiry); the token is
   not exposed to client JS.
4. Later requests: cookie → `forwardRequest` → `Authorization: Bearer` → `get_current_user` (re-reads the
   user row; the account must be `active`). The shared `guest` account is always forced to `viewer`.
5. `POST /api/auth/guest` signs in as guest; `POST /api/auth/logout` clears the cookie (Express route).

### 2. Account request → admin approval

1. `POST /auth/request-account` creates a `pending` row in `Auth/Users.csv` and mails every active admin
   (`notify_account_request`).
2. An admin approves (`POST /auth/users/{username}/approve`), rejects, disables, or changes role
   (`PATCH /auth/users/{username}/role`) from the Users page. ME and Quality Rep accounts need an email before
   approval or assignment.
3. Statuses: `pending`, `active`, `rejected`, `disabled`.

### 3. Product Info submission lifecycle

```text
 TI saves draft ──> draft ──(save with status waiting_me)──> waiting_me ──(final submit)──> final
                                   |                              ^                           |
                          PdO owners mailed once        MEs mark modules reviewed          save again
                                                        (POST .../me-review)                  v
                                               all reviewed -> TI mailed        new linked revision (previous_id)
```

1. `POST /pypcs/matrix-submission` with `status` `draft` | `waiting_me` | `final` (unknown values read as `final`).
2. Draft → `waiting_me`: each PdO owner is mailed once (background task `notify_waiting_me_submission`).
3. ME review: owning ME (matched by account email vs the module `pdo_owner` cell) or an admin calls
   `POST /pypcs/submissions/{id}/me-review`; when every module with an owner is reviewed, the TI submitter is
   mailed "ready for final submit" (admins if the TI has no email).
4. Final submit sends one group email to PdO owners and product-group addresses (`notify_final_submission`).
   Final is not blocked by pending reviews; the UI only warns.
5. Final tickets are immutable: saving again creates a revision with a new `submission_id` and
   `previous_id` = the old id (admin only). Response: `{"message":"revised","submission_id":…,"previous_id":…}`.
6. `POST /pypcs/matrix-submission/mail-preview` previews the final mail without sending.

### 4. View 3 decision save with evidence upload

1. The Quality Product Matrix page loads `GET /pypcs/product-action-matrix` (paged, `f__<column>` filters,
   `view=page`) and `.../meta`; the matrix is built from submissions + View 2 action items + decisions.
2. For a final `NoGo` decision the UI first uploads evidence: `POST /pypcs/product-action-matrix/evidence`
   with JSON `{filename, content_base64, product_key, module_group, action_nbr}` (max 25 MB decoded; Express
   JSON limit 35 MB). `store_evidence_file` writes it under `QUALITY_MATRIX_EVIDENCE_DIR`, one folder per product.
3. `PUT /pypcs/product-action-matrix/rows` saves decisions in `data/View3/PYPCS_ProductActionDecisions.csv`.
   `mode` defaults to `final`; final statuses need comments (final `NoGo` also needs evidence), draft allows
   optional comments. Statuses: `Yes`, `Pending`, `NoGo`, `NA`.
4. Owner-scoped roles (ME, Quality Rep) may only edit rows for modules they own (403 `forbidden_rows`).

### 5. Chat request with context and retrieval

1. `POST /api/chat` → `POST /chat` with `message` and `history` (last 10 user/assistant turns are used).
2. The backend builds the system prompt: `CHAT_SYSTEM_PROMPT` + `LIVE DATA SNAPSHOT` (`get_data_snapshot`,
   cached; XRB summarized on a background thread) + `RELEVANT DATA` (`get_relevant_data`, keyword retrieval
   over data files cached by file mtime).
3. The call goes to the NYRA gateway via `nyra_services` with `NYRA_CHAT_MODEL`. `GET /chat/health` reports
   whether the key and package are present. Without `NYRA_API_KEY` / `nyra-services` the endpoint errors.

### 6. Notification mail

[`notification_service.py`](../hackathon-backend/app/services/notification_service.py) sends mail for: new
account request (to admins), draft → waiting_me (to PdO owners), ME review complete (to TI), and final
submission (to PdO owners and product groups, with configured CC/BCC). Mail runs in FastAPI background tasks.
Transport is `smtp` or `log` only; with no SMTP host the message is logged, not sent. Recipients must be in
`QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS`. CLI test: `python -m app.services.notification_service --test-to <addr>`.

## Auth and Roles

| Role | Capabilities (from `AGENTS.md` and `app/auth.py`) |
|------|---------------------------------------------------|
| `admin` | Everything; user management; edit/delete final submissions; create revisions; delete action items |
| `ti` | Data edits (product basis, solutions, PdSolutions, action items, questions); creates Product Info submissions |
| `me` | Owner-scoped: edits ME-role cells, View 3 rows and ME review only for modules whose `pdo_owner` cell holds the account email; read-only otherwise |
| `quality_rep` (label "Quality Rep") | Same owner scope as `me`; may also add/edit View 2 action items |
| `viewer` | Read-only; the shared `guest` account is always `viewer` |

- GET endpoints stay open (anonymous allowed via `get_optional_user`); every data mutation requires an active
  account. Dependencies: `require_admin`, `require_ti_or_admin`, `require_action_item_editor`,
  `require_product_info_editor`, `require_roles(...)`.
- Owner scope is by account email matching the module `pdo_owner` cell (`OWNER_SCOPED_ROLES` =
  `me`, `quality_rep`), not by ticket status (`app/services/permissions.py`).
- Passwords: scrypt; `password_hash` is never returned (`public_user`). Tokens signed with
  `QUALITY_MATRIX_AUTH_SECRET` (random per process if unset, so tokens reset on restart).
- Errors use `{"detail": {"code": "...", ...}}`, e.g. `unauthenticated` (401), `admin_required`,
  `role_forbidden`, `account_pending` (403), `conflict` (409), `busy` (503).

## Configuration

Names only; never commit values. Backend variables are read in
[`app/config.py`](../hackathon-backend/app/config.py) (which also loads `hackathon-backend/.env.production`
with `setdefault`, so real environment variables win) unless noted. Template:
[`hackathon-backend/.env.example`](../hackathon-backend/.env.example).

### Backend

| Variable | Read in | Default | Purpose |
|----------|---------|---------|---------|
| `QUALITY_MATRIX_DATA_DIR` | `config.py` | `data` (compose: `/app/data`) | Data directory |
| `QUALITY_MATRIX_EVIDENCE_DIR` | `config.py` | TE Quality share path (see `config.py`) | Where View 3 evidence files are stored |
| `ALLOWED_ORIGINS` | `config.py` | `http://localhost:5173,http://localhost:3000` | Backend CORS origins |
| `QUALITY_MATRIX_AUTH_SECRET` | `config.py` | random per process | Token signing; if set must be ≥ 32 chars (secret) |
| `QUALITY_MATRIX_TOKEN_TTL_HOURS` | `config.py` | `12` (min 1) | Token lifetime |
| `QUALITY_MATRIX_ADMIN_USERNAME`, `QUALITY_MATRIX_ADMIN_PASSWORD` | `config.py` | empty | Bootstrap an active admin when none exists (password is secret) |
| `QUALITY_MATRIX_TRUSTED_PROXIES` | `config.py` | `127.0.0.1,::1` | Trusted proxy IPs |
| `QUALITY_MATRIX_LOG_LEVEL` | `app/main.py` | `INFO` | Log level of the `app` logger |
| `QUALITY_MATRIX_PUBLIC_URL` | `config.py` | `http://localhost:5173` | Base URL for links in mail |
| `QUALITY_MATRIX_MAIL_ENABLED` | `config.py` | `true` | `false` forces `log` transport |
| `QUALITY_MATRIX_MAIL_TRANSPORT` | `config.py` | `smtp` if host set, else `log` | `smtp` or `log` (`outlook` no longer supported) |
| `QUALITY_MATRIX_MAIL_FROM`, `_MAIL_CC`, `_MAIL_BCC`, `_MAIL_ADMIN_BCC` | `config.py` | see `config.py` | Sender and always-copied recipients |
| `QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS` | `config.py` | `intel.com` | Allowed recipient domains |
| `QUALITY_MATRIX_SMTP_HOST`, `_PORT`, `_STARTTLS`, `_USERNAME`, `_PASSWORD` | `config.py` | host empty, port `25`, STARTTLS `false` | SMTP relay (password is secret) |
| `NYRA_API_KEY` | `chat_service.py`, `routers/chat.py` | unset | Enables chat (secret) |
| `NYRA_CHAT_MODEL` | `chat_service.py` | `deepseek-v4.1-flash` | Chat model name |
| `HTTP_PROXY`, `HTTPS_PROXY`, `FTP_PROXY`, `NO_PROXY` | docker-compose | empty | Build/runtime proxies |

### Frontend (Express)

| Variable | Read in | Default | Purpose |
|----------|---------|---------|---------|
| `NODE_ENV` | `config/env.js` | `development` for file choice | Selects `.env.<NODE_ENV>` and dev vs static serving |
| `PORT` | `config/env.js` | none (set in env file; 5173 dev, 8005 Docker) | Express listen port |
| `DJANGO_BASE_URL` | `config/env.js`, `forwardRequest.js` | none | FastAPI base URL (legacy name) |
| `ALLOWED_ORIGINS` | `config/env.js` | `http://localhost:5173,http://localhost:3000` | Origins accepted by the mutation guard |
| `COOKIE_SECURE` | `config/env.js` | `true` in production, else `false` | `Secure` flag on `qm_token` |
| `VITE_ENCRYPTION_KEY` | `config/env.js` | none | Loaded into server config (secret) <!-- TODO: no consumer of config.encryptionKey checked --> |

Compose-only: `FRONTEND_ALLOWED_ORIGINS` (feeds frontend `ALLOWED_ORIGINS`), `NYRA_LOCAL_CONTEXT` (build
context for `nyra-services`), `QUALITY_SHARE_*` (see Known Gaps). The README configuration table lists these
in more detail.

## Deployment

| Item | Value |
|------|-------|
| Orchestration | [`docker-compose.yaml`](../docker-compose.yaml): services `hackathon-frontend` (image `hackathon-frontend:latest`) and `hackathon-backend` (`hackathon-backend:latest`), both `restart: always` |
| Ports | Frontend `8005:8005` (`PORT=8005`, `NODE_ENV=production`); backend `8004:8004` |
| Wiring | Frontend `DJANGO_BASE_URL=http://hackathon-backend:8004`; frontend `depends_on` backend |
| Data volume | Backend `/app/data` ← host `/mnt/x/Quality` (`volumes:` bind mount); `QUALITY_MATRIX_DATA_DIR=/app/data` |
| Env files | Root `.env.production` via `--env-file` (for `${...}` substitution) and `env_file` (optional) |
| Backend image | Python 3.12 (uv base), installs requirements and `nyra-services` from a local checkout via build context `nyra`; `CMD uvicorn main:app --port 8004 --host 0.0.0.0 --workers 1` |
| Frontend image | Node 20, `npm ci` + `npm run build` in a build stage; final stage serves `dist/` through `node src/server/server.js` |
| Constraint | Run only one backend per data share (in-process locks) |

Commands and share-mount troubleshooting live in the root [README.md](../README.md#docker-compose); they are
not repeated here.

## Testing

| Area | Command (from the app directory) | Notes |
|------|----------------------------------|-------|
| Backend tests | `.\.venv\Scripts\python.exe -m pytest -q -p no:warnings` (in `hackathon-backend`) | Tests in `tests/` copy `data/` to a temp dir and never write real data |
| Backend baseline | — | Per `AGENTS.md` (2026-12-04): 14 tests in `test_option_review.py` and `test_lazy_tabs_api.py` fail with `dict contains fields not in fieldnames: 'previous_id'` (fixtures predate the column); treat as pre-existing |
| Backend syntax | `python -m py_compile <files>` | No lint config |
| Frontend lint | `npx eslint <changed files>` (in `hackathon-frontend`) | ESLint 9 flat config |
| Frontend build | `npx vite build` | A passing build does not prove correct rendering; check in a browser |
| Frontend baseline | — | Per `AGENTS.md` (2026-12-04): `src/server/services/pypcsService.js` line 51 `'Buffer' is not defined (no-undef)` in `proxyRawRequest` |
| Frontend tests | — | No `npm test`, lint or typecheck script and no test files |

## Known Gaps and Inconsistencies

| # | Item | Detail |
|---|------|--------|
| 1 | Stale README claim: "The API has no authentication by design" (README line ~228) | Not true: mutations require an active local account with roles; only GET endpoints are open (see [`hackathon-backend/AGENTS.md`](../hackathon-backend/AGENTS.md)) |
| 2 | Stale README claim: View 2 "does not currently provide delete behavior" (README line ~222) | `DELETE /pypcs/action-items/{nbr}` exists and is admin-only |
| 3 | GL-MQR proxy mismatch | Express `GET /api/gl-mqr/sthi` and `/lcbi` forward to `/solutions/sthi` and `/solutions/lcbi`, but FastAPI defines only `GET /solutions` and `/solutions/{solution_id}` (PATCH/DELETE). The client routes for GL-MQR/TI/PdO are commented out, so this is dormant |
| 4 | TI/PdO proxies | Forward to `/product-basis/sthi` and `/lcbi` (backend route is `/product-basis/{module}`); UI tabs are hidden but the APIs stay enabled |
| 5 | Unused data files | `hackathon-backend/AGENTS.md` says `data/Role.csv`, `data/User.csv`, `data/XRB.csv` are not read by `app/`. In the current local `data/`, none of the three exist; `XRB.csv` **is** read for chat context from `<DATA_DIR>/XRB.csv` (`chat_context.py`), so the AGENTS.md note is stale for XRB. `Role.csv`/`User.csv` are unused (accounts live in `Auth/Users.csv`) |
| 6 | Frontend `AGENTS.md` | Says the target is "Django" and that `forwardRequest` adds `/api`; both outdated. Its Routing section contains a malformed pasted command |
| 7 | Compose volume vs README | `docker-compose.yaml` mounts a host path (`/mnt/x/Quality:/app/data`) while its header comment and the README describe a `quality_data` CIFS volume with `QUALITY_SHARE_*` variables <!-- TODO: confirm which is current --> |
| 8 | Dead / unclear dependencies | `polars`, `pywin32` (backend); `ioredis`, `multer` (frontend); `backend/alembic/` has no migrations |
| 9 | `hackathon-frontend-template/` | Contains only `.env.development`; purpose unclear |
| 10 | Dev-only tool endpoint | `App.jsx` loads `agentation` in dev mode with a hard-coded internal endpoint (dev builds only) |

