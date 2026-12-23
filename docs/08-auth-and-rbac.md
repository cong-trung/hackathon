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
| Router | `hackathon-backend/app/routers/auth.py`, `admin.py` |
| Permissions helper | `hackathon-backend/app/services/permissions.py` |
| Client slices | `hackathon-frontend/src/client/app/api/authApi.js`, `adminApi.js` |
| Login UI | `hackathon-frontend/src/client/features/auth/pages/LoginPage.jsx`, `RequestAccountPage.jsx` |
| Admin UI | `hackathon-frontend/src/client/features/auth/pages/UsersPage.jsx` (+ `DashboardTab.jsx`, `ActivityTab.jsx`) |
| Proxy | `hackathon-frontend/src/server/routes/api/auth.js`, `admin.js`; `services/authService.js`, `adminService.js` |
| Data | `hackathon-backend/data/Auth/Users.csv`, `AuditLog.csv` |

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
- Backend pytest and frontend gates per [../agent/quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- `GET` endpoints are open by design; only mutations require an active account.
- Admin cannot change their own role or disable their own account (`Your account`).
- `password_hash` must never appear in API responses.
- A missing `QUALITY_MATRIX_AUTH_SECRET` silently resets tokens on every restart.
- UI flags are hints; a direct API call is authorized separately.

## 7. References

- [Admin Users tab](16-tab-admin-users.md)
- [Login and account requests tab](15-tab-auth-login-and-requests.md)
- [CSV storage](09-csv-storage-and-concurrency.md)


