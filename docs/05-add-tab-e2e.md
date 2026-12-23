# Add a Tab or Page End-to-End

## Abstract

A new workspace tab is a route constant, a lazy route entry with the right visibility rule, a
feature folder, and usually an API slice plus proxy route. Registering only a component leaves
the tab unreachable from the sidebar or reachable by users who should not see it.

## 1. Purpose & Scope

- In scope: adding a new sidebar workspace or a sub-page inside an existing tab.
- Out of scope: adding a sub-tab inside an existing page (edit that page's `tabs.config.js`).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Route constants | `hackathon-frontend/src/client/routes/constants.js` |
| Route table | `hackathon-frontend/src/client/routes/routes.js` |
| App router | `hackathon-frontend/src/client/routes/App.jsx` |
| Layout and sidebar | `hackathon-frontend/src/client/shared/layout/AppLayout.jsx` |
| Sidebar nav | `hackathon-frontend/src/client/shared/components/app-sidebar/` |
| Feature folder | `hackathon-frontend/src/client/features/<name>/` |
| Auth gate | `hackathon-frontend/src/client/shared/components/auth/RequireAuth.jsx` |

## 3. Method & Data Flow

`routes.js` holds objects with `route_name`, `key`, `title`, `icon`, `breadcrumb`, optional
`adminOnly`, and a lazy `component`. `AppLayout` renders the sidebar from this list and hides
`adminOnly` entries from non-admins. `constants.js` is the single source of route strings.

## 4. Procedure (Ordered Steps to Change This)

1. Add the path to `routesConfig` in `constants.js`.
2. Add the route object to `routes.js` with a lazy import; set `adminOnly: true` only for
   admin pages.
3. Create `features/<name>/pages/<Page>.jsx` and any components.
4. If data is needed, follow [add-endpoint-e2e.md](04-add-endpoint-e2e.md) for slice, proxy, router.
5. Guard mutating controls with the permissions returned by `/api/auth/me`
   (`can_create_product`, `can_edit_action_items`, `is_admin`).
6. Run ESLint and `npx vite build`; log in as each role that should or should not see the tab.
7. Add `docs/tabs/<name>.md` following the template and register it in `docs/README.md`.

## 5. Verification & Quality Gate

- Sidebar shows the tab only for intended roles.
- Direct URL access by a disallowed role is denied or redirected, not blank.
- Breadcrumb renders the expected label.
- Frontend gate passes; see [quality-gates.md](02-quality-gates.md).

## 6. Known Limitations & Failure Modes

- `adminOnly` only hides the sidebar entry; server-side authorization is still required.
- Hiding a route in `routes.js` does not disable its backend APIs (see the TI/PdO/GL-MQR case).
- Lazy import typos fail only when the route is first opened; always click the tab.
- Do not add a second route for an existing path; `routesConfig` must stay unique.

## 7. References

- [Proxy contract](03-proxy-contract.md)
- [Docs maintenance loop](07-docs-maintenance-loop.md)
- [Home tab](14-tab-home.md)

