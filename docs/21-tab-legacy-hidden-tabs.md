# Legacy Hidden Tabs (TI, PdO, GL-MQR)

## Abstract

The TI, PdO, and GL-MQR routes are commented out in `routes.js`, so they do not appear in the
sidebar or router. Their FastAPI routers and Express proxy routes remain active because other
data and scripts still depend on them. Treat them as supported APIs with no current UI.

## 1. Purpose & Scope

- In scope: `/ti/*`, `/pdo/*`, `/gl-mqr/*` routes, their APIs, data files, and reactivation cost.
- Out of scope: the visible tabs.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Routes (commented) | `hackathon-frontend/src/client/routes/routes.js` |
| Path constants | `hackathon-frontend/src/client/routes/constants.js` |
| Pages | `src/client/features/{ti,pdo,gl-mqr}/{sthi,lcbi}/pages/` |
| Client slices | `src/client/app/api/{ti,pdo,solution,pdSolution,glMqr}Api.js` |
| Proxy | `src/server/routes/api/{ti,pdo,glMqr,solutions,pdSolutions}.js` |
| FastAPI | `app/routers/{product_basis,solutions,pdsolutions}.py` |
| Data | `TI/`, `PdO/`, `GL-MQR/` |

## 3. Method & Data Flow

- TI: `GET /product-basis/{module}`, schema, get/create/update/delete by `prodgroup3`; proxy
  `GET /ti/{sthi|lcbi}`.
- PdO: `GET/POST /pdsolutions/{module}`; proxy `GET /pdo/{sthi|lcbi}`.
- GL-MQR: solution catalogue in `GL-MQR/Solution.csv`; proxy `GET /gl-mqr/{sthi|lcbi}`.
- `MODULE_SOLUTION_CONFIG` backs only `pdsolutions` status/note, not solution-row CRUD.

## 4. Procedure (Ordered Steps to Change This)

1. Decide whether the API, the UI, or both must change.
2. For API-only work, change the router/service and keep the proxy route alive.
3. To reactivate a tab, uncomment the route entries, re-add constants, and re-test role gating.
4. Update the archived [API endpoints](archive/API_ENDPOINTS.md) expectations and this doc.

## 5. Verification & Quality Gate

- `curl.exe --noproxy "*" http://127.0.0.1:8004/product-basis/STHI` returns rows.
- Proxy route returns data without a 404.
- Backend pytest.

## 6. Known Limitations & Failure Modes

- The GL-MQR proxy path and FastAPI route do not fully match; verify before relying on the page.
- Hidden UI is not disabled API; breaking these routes silently breaks other consumers.
- Route comments are easy to miss in grep results.
- `data/Role.csv`, `data/User.csv`, and `XRB.csv` are not uniformly wired; check usage.

## 7. References

- [Health and product basis](13-health-and-product-basis.md)
- [Add a tab end-to-end](05-add-tab-e2e.md)
- [Docs index](00-master.md)

