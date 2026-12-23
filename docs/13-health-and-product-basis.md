# Health, Product Basis, Solutions, and PdO APIs

## Abstract

Several APIs remain active even though their tabs are hidden: health/modules, product basis
(TI), solutions, PdO solutions, and GL-MQR-style solution listings. They share the same CSV
storage and proxy rules as the visible tabs, so changes there must not assume the UI exists.

## 1. Purpose & Scope

- In scope: `/health`, `/modules`, `/product-basis/*`, `/solutions*`, `/pdsolutions/*`, `/ti/*`,
  `/pdo/*`, `/gl-mqr/*`, and `XRB.csv`.
- Out of scope: visible-tab features; see [the tab docs](00-master.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Routers | `hackathon-backend/app/routers/health.py`, `product_basis.py`, `solutions.py`, `pdsolutions.py` |
| Schema | `hackathon-backend/app/schema_config.py` |
| Client slices | `hackathon-frontend/src/client/app/api/{health,ti,pdo,solution,pdSolution,glMqr}Api.js` |
| Proxy | `hackathon-frontend/src/server/routes/api/{health,ti,pdo,solutions,pdSolutions,glMqr}.js` |
| Data | `TI/ProductBasisInfo_{STHI,LCBI}.csv`, `PdO/ProductSolutionMatrix_{STHI,LCBI}.csv`, `GL-MQR/Solution.csv`, `XRB.csv` |
| UI (hidden) | `hackathon-frontend/src/client/features/{ti,pdo,gl-mqr}/` |

## 3. Method & Data Flow

- `GET /health` reports service status; `GET /modules` lists module metadata.
- Product basis: `GET /schema/product-basis/{module}`, list, get by `prodgroup3`, and
  `POST`/`PUT`/`PATCH`/`DELETE`. Rows are keyed by `prodgroup3`.
- Solutions: `GET /schema/solution`, `GET/POST /solutions`, `PATCH/DELETE /solutions/{id}`;
  `create_solution` auto-increments `id`.
- PdO: `GET/POST /pdsolutions/{module}` stores status/note per product-solution pair.
- The Express TI/PdO/GL-MQR routes return list data; the GL-MQR proxy path and FastAPI route do
  not fully match, so verify before relying on that page.

## 4. Procedure (Ordered Steps to Change This)

1. Confirm which layers still exist: router, proxy route, client slice, hidden page.
2. Change `schema_config.py` maps together when a field is added.
3. Keep `prodgroup3` / `id` keys stable; they are row identity.
4. Update the proxy and slice if the payload changes.
5. Do not reopen a hidden tab without checking role visibility and navigation.

## 5. Verification & Quality Gate

- `curl.exe --noproxy "*" http://127.0.0.1:8004/health` returns JSON.
- Backend pytest; frontend gates only if the hidden UI is touched.
- Check the archived [API endpoints](archive/API_ENDPOINTS.md) for historical route lists.

## 6. Known Limitations & Failure Modes

- Hidden UI does not mean disabled API; keep these routes working.
- `data/Role.csv`, `data/User.csv`, `data/XRB.csv` are not read by all services; verify usage
  before documenting behaviour.
- `MODULE_SOLUTION_CONFIG` backs only `/pdsolutions/{module}`; there is no CRUD for solution rows
  through it.
- GL-MQR page/route mismatch is a known gap.

## 7. References

- [Legacy hidden tabs](21-tab-legacy-hidden-tabs.md)
- [CSV storage](09-csv-storage-and-concurrency.md)
- [Root README](../README.md)



