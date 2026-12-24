# Authentication, Roles, and Permissions

## Abstract

Accounts are local CSV rows with scrypt password hashes and signed bearer tokens stored in the
`qm_token` cookie. Five roles exist: `admin`, `ti`, `quality_rep`, `me`, `viewer`. `quality_rep`
shares the ME owner scope and may also edit action items; TI and admin may both revise final
submissions (saving a linked revision); only admin may manage users, delete final submissions,
or delete action items.

## 1. Purpose & Scope

- In scope: login, account requests, admin user management, role scopes, audit logging.
- Out of scope: token signing internals beyond the configuration rules below.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Auth core | `hackathon-backend/app/auth.py` |
| SSO service | `hackathon-backend/app/services/sso.py` |
| Router | `hackathon-backend/app/routers/auth.py`, `admin.py` |
| Permissions helper | `hackathon-backend/app/services/permissions.py` |
| Client slices | `hackathon-frontend/src/client/app/api/authApi.js`, `adminApi.js` |
| Login UI | `hackathon-frontend/src/client/features/auth/pages/LoginPage.jsx`, `components/MicrosoftSsoButton.jsx`, `RequestAccountPage.jsx` |
| Admin UI | `hackathon-frontend/src/client/features/auth/pages/UsersPage.jsx` (+ `DashboardTab.jsx`, `ActivityTab.jsx`) |
| Proxy | `hackathon-frontend/src/server/routes/api/auth.js`, `admin.js`; `services/authService.js`, `adminService.js` |
| Data | `hackathon-backend/data/Auth/Users.csv`, `AuditLog.csv` |
| Tests | `hackathon-backend/tests/test_auth.py`, `test_sso.py` |
| IT setup | [SSO_SETUP_FOR_IT.md](SSO_SETUP_FOR_IT.md) |

## 3. Method & Data Flow

- `POST /auth/login` validates the hash and issues a signed token with TTL
  (`QUALITY_MATRIX_TOKEN_TTL_HOURS`, default 12).
- `GET /auth/me` returns identity and `permissions` flags used by the UI
  (`can_create_product`, `can_edit_action_items`, `is_admin`, plus ticket-level flags).
- Ticket-level flags come from `submission_permissions` in `app/services/permissions.py`: TI and
  admin get `can_edit`/`can_final` on every status (`final` included, where a save files a linked
  revision); deleting a final ticket stays admin-only (`can_delete` is false for TI on `final`).
- `POST /auth/request-account` creates a pending row; an admin approves with a role, rejects, or
  disables (`/auth/users/{username}/approve|reject|disable`) and changes roles via
  `PATCH /auth/users/{username}/role`.
- `GET /admin/changes`, `/stats`, and `/export.csv` expose the change log.
- Tokens are signed with `QUALITY_MATRIX_AUTH_SECRET` (>= 32 chars); unset generates a random
  per-process secret and warns, invalidating tokens on restart.
- Every account request needs an email (`422 email_required` when blank); ME and Quality Rep
  accounts need one before approval or assignment, and ownership checks use that email against
  the module `pdo_owner` cell.
- Microsoft Entra ID SSO (optional) issues the same `qm_token`. `GET /api/auth/sso/start` (Express)
  calls `GET /auth/sso/start` (msal auth code + PKCE, `prompt=select_account`; scopes `email` plus
  the library defaults `openid`, `profile`, `offline_access`); a signed flow token
  goes in the httpOnly `qm_sso_flow` cookie (path `/api/auth/sso`, 10 min). `GET /api/auth/sso/callback`
  posts `{flow_token, params}` to `POST /auth/sso/callback`, which checks state, nonce, PKCE and
  tenant, maps the user in `app/services/sso.py`, and sets `qm_token`. `GET /api/auth/sso/config`
  returns `{enabled}`.
- SSO mapping: match `Users.csv` `entra_oid`; else, for member accounts (`acct = 0`, not an Entra
  guest/external identity) in an allowed mail domain, match `email` to a single `active` row with
  empty `entra_oid` (links the oid and clears `password_hash`, so the account is Microsoft-only);
  else create a `pending` request (admins are notified) that an admin approves with a role. Entra
  guest/external identities are never linked to an existing account. `guest` and the bootstrap
  admin username are never matched or created by SSO and keep password login.
- SSO is on only when `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET`,
  `ENTRA_REDIRECT_URI` and an explicit `QUALITY_MATRIX_AUTH_SECRET` are set and
  `QUALITY_MATRIX_SSO_ENABLED` is not `false` (`auto|true|false`, default `auto`).
- `/login?sso_error=` codes: `sso_request_created`, `account_pending`, `account_disabled`,
  `sso_ambiguous_email`, `sso_state_invalid`, `sso_disabled`, `sso_failed`.

## 4. Procedure (Ordered Steps to Change This)

1. Decide the role or permission flag; add it to `app/auth.py` and `/auth/me` output.
2. Apply it server-side with a dependency (`require_admin`, `require_ti_or_admin`,
   `require_action_item_editor`, owner scopes) - never rely on hidden UI.
3. Surface it to the client via `/auth/me` permissions.
4. Gate UI controls in the page component.
5. Update the Express proxy only if a new route was added.
6. Update this doc and every tab doc whose controls changed.

## 5. Verification & Quality Gate

- Log in as each role from `.ai/e2e/data/Auth/Users.csv`; verify sidebar and controls.
- Non-admin direct access to `/admin/users` returns the in-app 403 view.
- SSO: `cd hackathon-backend; .\.venv\Scripts\python.exe -m pytest tests/test_auth.py tests/test_sso.py -q`
  passes (fake MSAL, no network). With real `ENTRA_*` values, follow the verify step in
  [SSO_SETUP_FOR_IT.md](SSO_SETUP_FOR_IT.md).
- Backend pytest and frontend gates per [../agent/quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- `GET` endpoints are open by design; only mutations require an active account.
- Admin cannot change their own role or disable their own account (`Your account`).
- `password_hash` and `entra_oid` must never appear in API responses.
- A missing `QUALITY_MATRIX_AUTH_SECRET` silently resets tokens on every restart, and keeps SSO off.
- SSO logout clears only the app cookie; the Microsoft session remains (`prompt=select_account`
  mitigates). Disabling a user in Entra does not revoke an existing `qm_token` until
  `QUALITY_MATRIX_TOKEN_TTL_HOURS` (default 12); an admin can disable the user in the app.
- Two tabs starting SSO at once: the first gets `sso_state_invalid` (one `qm_sso_flow` cookie).
- A linked account has no password and the app has no admin password reset.
- SSO needs HTTPS, `COOKIE_SECURE=true`, and backend outbound HTTPS to `login.microsoftonline.com`.
- UI flags are hints; a direct API call is authorized separately.

## 7. References

- [Admin Users tab](16-tab-admin-users.md)
- [Login and account requests tab](15-tab-auth-login-and-requests.md)
- [CSV storage](09-csv-storage-and-concurrency.md)
- [Microsoft SSO setup for IT](SSO_SETUP_FOR_IT.md)


