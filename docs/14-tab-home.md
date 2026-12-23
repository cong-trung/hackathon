# Home Tab (`/`)

## Abstract

Home is the landing workspace: a role-aware hero, a searchable workspace launcher, and a
"Getting started" card for non-admins. It holds no data and makes no mutations; it is a router
surface plus a quick role/status display.

## 1. Purpose & Scope

- In scope: `/` hero, workspace cards, search, getting-started card, admin workspace count.
- Out of scope: the pages it links to; see the other files in this folder.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route | `/` (`routesConfig.homepage`) |
| Page | `hackathon-frontend/src/client/features/home/pages/HomePage.jsx` |
| Table helpers | `hackathon-frontend/src/client/features/home/components/` |
| Layout/sidebar | `hackathon-frontend/src/client/shared/layout/AppLayout.jsx` |
| API | `hackathon-frontend/src/client/app/api/healthApi.js` (if used) |
| Screenshot | `docs/screenshots/03-home-overview.png`, `04-navigation-sidebar.png` |

## 3. Method & Data Flow

1. `AppLayout` renders the sidebar from `routes.js`, hiding `adminOnly` entries.
2. `HomePage` reads the current user from the auth hook (`/api/auth/me`).
3. Hero text and workspace count derive from role: admins see 5 workspaces (`Users` card);
   others see 4.
4. Workspace search filters the static card list; `/` focuses the search and Enter opens the
   top match.

## 4. Procedure (Ordered Steps to Change This)

1. Change the card copy or list in `HomePage.jsx`.
2. If a new workspace is added, register it in `routes.js` and `constants.js` first.
3. Keep role-dependent counts derived from `routes.js`, not hard-coded.
4. Update the screenshot if the layout changes materially.
5. Update this doc.

## 5. Verification & Quality Gate

- Sign in as admin and as TI; confirm the card count and the Admin card.
- Search "matrix" and "chat"; confirm filtering and Enter navigation.
- Frontend gate per [../agent/quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- The "Everything autosaves" hero line is marketing copy; Product Info requires explicit saves.
- "Getting started" still shows for already-approved users.
- Sidebar starts collapsed to an icon rail; "Toggle Sidebar" expands it.

## 7. References

- [Login and account requests](15-tab-auth-login-and-requests.md)
- [Add a tab end-to-end](05-add-tab-e2e.md)
- [Docs index](00-master.md)


