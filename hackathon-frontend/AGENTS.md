# AGENTS.md

- always enable caveman

## Architecture

- Dual `src/client/` (React frontend) and `src/server/` (Express API proxy) with separate import aliases.
- `@/` resolves to `src/client/` — used for UI components, features, shared lib, hooks, and routes.
- `~/` resolves to `src/server/` — used for server config, services, utils, and routes.
- The Express server proxies API requests to a Django backend (`DJANGO_BASE_URL`). All server-side routes live under `/api` and delegate to service functions that call `forwardRequest()`.
- `forwardRequest()` in `src/server/utils/forwardRequest.js` builds the URL as `${DJANGO_BASE_URL}/api${path}` and forwards the HTTP method, body, query params, and auth header.

## Commands

| Command            | Purpose                                                                       |
| ------------------ | ----------------------------------------------------------------------------- |
| `npm run dev`      | Start dev server (Vite + Express via vite-express). Reads `.env.development`. |
| `npm run build`    | Production build (`vite build` → `dist/`).                                    |
| `npm start`        | Start production server. Reads `.env.production`.                             |
| `npx vite preview` | Preview the production build locally.                                         |

There is no `npm test`, `npm run lint`, or `npm run typecheck` script defined. There are no test files in the repo.

## Quality gate

Run from `hackathon-frontend` before reporting a change done or committing:

```powershell
npx eslint <changed .js/.jsx files> 2>&1 | Select-Object -Last 20
npx vite build 2>&1 | Select-Object -Last 8
```

- Known baseline (2026-12-04): `src/server/services/pypcsService.js` line 51 reports
  `'Buffer' is not defined (no-undef)` in `proxyRawRequest`; it predates current work.
- For UI changes, a successful build is not proof of correct rendering; add a browser check.
- New FastAPI endpoints also need an Express proxy route in `src/server/services/pypcsService.js`
  and `src/server/routes/api.js`, or the browser call returns 404.

## Path Aliases & Imports

- `@/` → `src/client/` (vite.config.js alias + jsconfig.json)
- `~/` → `src/server/` (vite.config.js alias + jsconfig.json)

When importing from the client side, use `@/`-prefixed paths. The shadcn/ui component import path is `@/shared/components/ui/<component>`.

## State Management

- Redux Toolkit Query (`@reduxjs/toolkit/query/react`) is used for all API data fetching.
- APIs are defined in `src/client/app/api/` using `apiSlice.injectEndpoints()`.
- The store (`src/client/app/store.js`) only includes the apiSlice reducer and middleware.
- Each endpoint declares `providesTags` / `invalidatesTags` for automatic cache invalidation — follow the existing pattern when adding new APIs.

## shadcn/ui

- Component library is shadcn/ui (New York style) with Tailwind CSS variables.
- Use `npx shadcn@latest add <component>` to add components.
- Components are stored in `src/client/shared/components/ui/`.
- The `cn()` utility is at `@/shared/lib/utils` (re-exported as `@/lib/utils` per shadcn conventions via `components.json` aliases).

## Routing
cd "c:\Coding\Soucre code\TheMatrix\hackathon-backend"
.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --port 8004cd "c:\Coding\Soucre code\TheMatrix\hackathon-frontend"
npm run dev
- Route definitions in `src/client/routes/routes.js` use `react-router-dom` lazy imports.
- Features follow a `src/client/features/<featureName>/pages/<PageName>.jsx` structure.
- The `AppLayout` (`src/client/shared/layout/AppLayout.jsx`) wraps all routes with a sidebar.

## Environment

- `.env.development` is loaded automatically by the server (`src/server/config/env.js`).
- `DJANGO_BASE_URL` must point to the backend Django server.
- `PORT` sets the Express server port (defaults in `.env.development`: 5173).

## Code Style

- Prettier: 4-space tabs, single quotes, trailing commas, 80 char print width.
- ESLint: flat config with React + hooks plugins. `react/prop-types` is off.
- File extensions: `.jsx` for React components, `.js` for plain modules.

## Forms

- React Hook Form + Zod for form state and validation.
- Use shadcn/ui `Form` component (`@/shared/components/ui/form`) which wraps React Hook Form.
- Pattern: define a Zod schema, call `useForm({ resolver: zodResolver(schema) })`, render with `<FormField>` / `<FormItem>` / `<FormControl>`.
- See `src/client/features/loop/components/LoopForm.jsx` for a representative example.

## Data Tables

- TanStack React Table (`@tanstack/react-table`) for all data tables.
- Reusable `DataTable` component in `src/client/shared/components/data-table/`.
- Define column definitions in a `columns.jsx` file alongside the page, then pass them to `<DataTable>`.
- See `src/client/features/simulator/` for a representative example.

## Adding a New Feature

1. Create `src/client/features/<featureName>/pages/<PageName>.jsx` and optional `components/` folder.
2. Add an API slice in `src/client/app/api/<featureName>Api.js` using `apiSlice.injectEndpoints()`.
3. Register the route in `src/client/routes/routes.js` with `React.lazy()` and add the path constant to `src/client/routes/constants.js`.
4. If the feature needs a server proxy endpoint, add a route file in `src/server/routes/api/` and a service in `src/server/services/`, following the `forwardRequest()` pattern.
5. Wire the server route in `src/server/routes/api.js`.

## Key Dependencies

- `vite-express` bridges Vite dev server with Express in development.
- `agentation` is loaded in dev mode in `App.jsx` at `localhost:4747`.
- `ioredis` is a dependency but may not be used in this frontend (server-side only).

## View 3

- View 3 backend and Express proxy endpoints are implemented under `/pypcs/product-action-matrix`.
- View 3 decisions use the `Yes`/`Pending`/`NoGo`/`NA` statuses (cells with no saved decision default to `Pending`
  in the editor and table; there is no not-reviewed option); evidence files upload through
  `POST /pypcs/product-action-matrix/evidence` (Express proxies to FastAPI; JSON body limit is 35 MB), and the
  matrix table shows a `% completion` column plus an overall completion/proliferation banner.
- Actionable Items and View 3 tables use the shared `ColumnHeaderMenu`
  (`src/client/shared/components/data-table/column-header-menu.jsx`) for per-column sort + filter
  menus and `ActiveFilters` chips; `useServerTable` sends debounced `filters` as `f__<column>`
  query params alongside `q`/`sort`/`dir`/paging.

## Product Info (PYPCS submissions)

- Final submissions are immutable: editing a final ticket and saving again creates a linked revision with a
  new ticket ID. The form shows a `Rev of <id>` chip once a ticket has `previous_id`, appends
  `(revision of <id>)` to the save message, and keeps editing the new ticket automatically because it
  follows `result.submission_id` from the save response.
- The Review Submissions list and the full-width submission detail view (`/product-info?detail=<id>`) show a `Superseded` badge and a `Superseded by` line when
  `superseded_by` is set, and a `Rev of <id>` badge when `previous_id` is set (both fields come from the
  `/pypcs/submissions` list and detail endpoints).
- The detail view renders a `General info` section from `detail.general_info` (all shared answers,
  including `implementation_stage` and `expected_completion_date`); the matrix below skips
  general-info rows unless they vary by module. TI and admin both get `Edit (revise)` on final
  tickets (`can_edit`); deleting a final ticket stays admin-only.
- TP name validation mirrors the backend: letters, digits, and `%` only in every module, 7-character
  minimum only for `HDMx_Class`.

## Existing Instruction Sources

- [`.github/instructions/copilot.instructions.md`](.github/instructions/copilot.instructions.md) — general coding standards.
- [`.github/instructions/shadcn-ui.instructions.md`](.github/instructions/shadcn-ui.instructions.md) — always fetch latest shadcn/ui docs; do not rely on training data.
- [`.vscode/copilot-instructions.md`](.vscode/copilot-instructions.md) — `rtk` CLI proxy for token-optimized shell commands.
