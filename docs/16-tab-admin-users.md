# Admin Users Tab (`/admin/users`)

## Abstract

Admin-only user administration with four top tabs (`Users`, `Activity`, `Dashboard`, `Watches`),
status sub-tabs, role assignment, disable, change-log reporting with per-entity version history
and RSS/JSON change feeds, and change-watch rules. Non-admins who open the URL directly see an
in-app 403 view.

## 1. Purpose & Scope

- In scope: user listing, approval, rejection, disable, role changes, activity, dashboard, entity history, change feeds, watches.
- Out of scope: login and account request forms; see [auth-login-and-requests.md](15-tab-auth-login-and-requests.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/admin/users` (`adminOnly: true`) |
| Page | `hackathon-frontend/src/client/features/auth/pages/UsersPage.jsx` |
| Tabs | `DashboardTab.jsx`, `ActivityTab.jsx`, `WatchesTab.jsx` |
| Entity history sheet | `hackathon-frontend/src/client/features/auth/components/EntityHistorySheet.jsx` |
| Entity type labels | `hackathon-frontend/src/client/features/auth/entityTypes.js` |
| Client slices | `hackathon-frontend/src/client/app/api/adminApi.js`, `authApi.js` |
| Proxy | `hackathon-frontend/src/server/routes/api/admin.js`, `auth.js` |
| FastAPI | `hackathon-backend/app/routers/admin.py`, `auth.py` |
| Watch rules | `hackathon-backend/app/services/change_watch.py` |
| Data | `Auth/Users.csv`, `AuditLog.csv`, `ChangeLog.csv`, `ChangeWatches.csv` |
| Screenshots | `docs/screenshots/25..27`, `29`, `30` |

## 3. Method & Data Flow

- `GET /auth/users` and `/auth/users/meta` list accounts with status counts.
- `POST /auth/users/{username}/approve` requires a role; `/reject` and `/disable` revoke access.
- `PATCH /auth/users/{username}/role` changes a role; admin cannot change their own.
- `GET /admin/changes`, `/stats`, `/export.csv` back the Activity and Dashboard tabs.
- Clicking an Activity row's Ticket opens the entity history sheet (`GET /admin/changes/entity`)
  with per-version snapshots (versions grouped by `request_id`); `compare_from`/`compare_to` add a
  field-level diff between two versions.
- `GET /admin/changes/feed.rss` (RSS 2.0) and `GET /admin/changes/feed.json` (JSON Feed 1.1)
  expose change events grouped by `request_id` with the same filters as `/admin/changes`.
- `GET/POST /admin/watches` and `PATCH/DELETE /admin/watches/{watch_id}` manage watch rules.
  A matching change-log event emails `notify_email` (default: the creator's account email) once per
  event and updates `last_notified_at`.
- Status sub-tabs: `Pending`, `Active`, `Rejected`, `Disabled`.

## 4. Procedure (Ordered Steps to Change This)

1. Change the backend rule in `auth.py` / `admin.py`; keep `require_admin` dependencies.
2. Update the proxy service and the client slice payloads.
3. Update `UsersPage.jsx` and the tab components.
4. Verify the in-app 403 path for non-admins.
5. Update this doc.

## 5. Verification & Quality Gate

- Approve a pending user with each role; confirm role badge and permissions.
- Disable an active user and confirm they can no longer mutate.
- Export the change log CSV.
- Open an entity's history from Activity, compare two versions, and confirm the diff matches the timeline.
- Create a watch (from the entity sheet or Watches tab), record a matching change, and confirm the
  email appears in `Auth/MailLog.csv` with `event=change_watch`.
- Fetch `/api/admin/changes/feed.json` and `/api/admin/changes/feed.rss` as an admin (non-admin 403).
- Backend pytest and frontend gates.

## 6. Known Limitations & Failure Modes

- Admins cannot disable or re-role their own account.
- `adminOnly` hides the sidebar entry only; server-side checks are still required.
- ME and Quality Rep approval requires an email.
- The Users tab does not expose password resets.
- Change feeds are admin-only: an RSS reader must send `Authorization: Bearer <token>` or the
  `qm_token` cookie.
- Watch mail runs inline after the change-log append; delivery failures are logged and never fail the save.
- Watch rules email every matching event, one email per rule per event (no digest/batching).

## 7. References

- [Auth and RBAC](08-auth-and-rbac.md)
- [Change log and notifications](12-change-log-and-notifications.md)
- [Docs index](00-master.md)


