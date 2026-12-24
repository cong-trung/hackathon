# Build, Run, and Verify Locally

## Abstract

Quality Matrix runs as a FastAPI backend on `:8004` and a Vite/Express frontend on `:5173`.
The browser only talks to Express; Express proxies to FastAPI. Data is CSV files, chosen by
`QUALITY_MATRIX_DATA_DIR`.

## 1. Purpose & Scope

- In scope: local startup, Docker startup, environment variables that change behaviour, and
  the first health checks an agent should run.
- Out of scope: full installation prose, which stays in the root
  [README.md](../README.md), and mail relay setup, which stays in
  [MAIL_SETUP_FOR_IT.md](MAIL_SETUP_FOR_IT.md).

## 2. Entry Points & Code Map

| Item | Path |
| --- | --- |
| Backend app factory | `hackathon-backend/app/main.py` |
| Backend shim | `hackathon-backend/main.py` |
| Backend env loading | `hackathon-backend/app/config.py` |
| Frontend env loading | `hackathon-frontend/src/server/config/env.js` |
| Express entry | `hackathon-frontend/src/server/server.js` |
| Vite config | `hackathon-frontend/vite.config.js` |
| Container config | `docker-compose.yaml` |
| E2E fixtures | `.ai/e2e/data` |

## 3. Method & Data Flow

`uvicorn main:app --reload --port 8004` imports the FastAPI app. `app/config.py` loads
`.env.production` and resolves `DATA_DIR` from `QUALITY_MATRIX_DATA_DIR` (default `data`).
`npm run dev` starts Vite plus the Express server, which reads `.env.development` and proxies
`/api/*` to `DJANGO_BASE_URL`.

## 4. Procedure (Ordered Steps to Change This)

1. Follow the one-time setup in the root [README.md](../README.md).
2. Create `hackathon-frontend/.env.development` with `PORT`, `NODE_ENV`,
   `DJANGO_BASE_URL=http://127.0.0.1:8004`, and `VITE_ENCRYPTION_KEY`.
3. Start the backend with a local data override:

```powershell
cd hackathon-backend
$env:QUALITY_MATRIX_DATA_DIR = "data"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8004
```

4. Start the frontend in a second terminal: `cd hackathon-frontend; npm run dev`.
5. Verify backend `http://127.0.0.1:8004/health`, API docs `http://127.0.0.1:8004/docs`,
   and UI `http://localhost:5173`.
6. For an isolated E2E run, point `QUALITY_MATRIX_DATA_DIR` at `.ai/e2e/data` and use spare
   ports such as 8011/5180 as recorded in `.ai/progress/app-docs-user-guide.md`.

## 5. Verification & Quality Gate

- `curl.exe --noproxy "*" http://127.0.0.1:8004/health` returns JSON.
- The login page loads and `/api/auth/me` responds (401 when signed out is expected).
- Docker: `docker compose --env-file .env.production up -d --build`, then
  `docker exec hackathon-backend ls /app/data` shows `Auth`, `QualityMatrix`, `View2`, `View3`.

## 6. Known Limitations & Failure Modes

- Without `QUALITY_MATRIX_DATA_DIR=data`, the backend reads the team share and pages may look
  empty for local data; this is the most common "nothing shows up" cause.
- PowerShell `Invoke-WebRequest` can fail with 403 for localhost through the corporate proxy;
  use `curl.exe --noproxy "*"`.
- Chat requires `NYRA_API_KEY` plus the local `nyra-services` build context; without them the
  chat endpoint is unavailable.
- Compose reads the root `.env.production`, not the backend one. They are different files.
- Microsoft SSO is optional and off unless the `ENTRA_*` variables and
  `QUALITY_MATRIX_AUTH_SECRET` are set in the root `.env.production`; see
  [SSO_SETUP_FOR_IT.md](SSO_SETUP_FOR_IT.md).

## 7. References

- [Root README](../README.md)
- [Proxy contract](03-proxy-contract.md)
- [Quality gates](02-quality-gates.md)

