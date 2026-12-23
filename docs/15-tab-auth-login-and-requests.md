# Login and Account Requests (`/login`, `/request-account`)

## Abstract

Authentication uses a local CSV account store and a signed bearer token in the `qm_token`
cookie. New accounts are pending until an admin approves them with a role. Guest mode grants a
view-only session.

## 1. Purpose & Scope

- In scope: login form, sign-up flip card, account request, guest mode, change password.
- Out of scope: admin management UI; see [admin-users.md](16-tab-admin-users.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Routes | `/login`, `/request-account` |
| Pages | `hackathon-frontend/src/client/features/auth/pages/LoginPage.jsx`, `RequestAccountPage.jsx` |
| Auth gate | `hackathon-frontend/src/client/shared/components/auth/RequireAuth.jsx` |
| Client slice | `hackathon-frontend/src/client/app/api/authApi.js` |
| Proxy | `hackathon-frontend/src/server/routes/api/auth.js`, `services/authService.js` |
| FastAPI | `hackathon-backend/app/routers/auth.py`, `app/auth.py` |
| Data | `hackathon-backend/data/Auth/Users.csv`, `AuditLog.csv` |
| Screenshots | `docs/screenshots/01-login-page.png`, `02-request-account-form.png`, `28-change-password-dialog.png` |

## 3. Method & Data Flow

1. `POST /auth/login` verifies the scrypt hash and sets the `qm_token` cookie (TTL from
   `QUALITY_MATRIX_TOKEN_TTL_HOURS`, default 12).
2. `GET /auth/me` returns identity plus permission flags; 401 when signed out is expected.
3. `POST /auth/request-account` creates a `pending` row; an admin later approves with a role.
   Email is required (`422 email_required` when blank or missing).
4. `POST /auth/guest` creates a view-only session.
5. `POST /auth/change-password` rotates the hash after verifying the current password.

## 4. Procedure (Ordered Steps to Change This)

1. Change backend validation in `app/routers/auth.py` / `app/auth.py`.
2. Keep token and cookie flags consistent (`COOKIE_SECURE` in production over HTTPS).
3. Update the Express proxy and `authApi` if a field is added.
4. Update the flip-card UI and its Zod schema.
5. Update this doc.

## 5. Verification & Quality Gate

- Log in, request an account, and continue as guest on a local stack.
- Signed-out `/api/auth/me` returns 401 without a crash.
- Backend pytest and frontend gates.

## 6. Known Limitations & Failure Modes

- The sign-up card has a fixed height with an internal scrollbar; the submit button can sit
  below the fold at 1280x720.
- Accounts need admin approval before editing; pending users can sign in but cannot mutate.
- Unset `QUALITY_MATRIX_AUTH_SECRET` invalidates tokens on restart.
- Self-service password reset does not exist; only change-password while signed in.

## 7. References

- [Auth and RBAC](08-auth-and-rbac.md)
- [Admin Users](16-tab-admin-users.md)
- [Docs index](00-master.md)


