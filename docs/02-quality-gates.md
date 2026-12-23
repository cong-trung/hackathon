# Quality Gates and Baseline Failures

## Abstract

A change is not done until the relevant gate has run and its result has been compared with the
documented baseline. This repo has known pre-existing failures; reporting them as new failures,
or reporting them as passes, both mislead the next agent.

## 1. Purpose & Scope

- In scope: commands that decide whether backend or frontend work is complete.
- Out of scope: deployment and mail-relay checks; see [build-and-run.md](01-build-and-run.md) and
  [../MAIL_SETUP_FOR_IT.md](MAIL_SETUP_FOR_IT.md).

## 2. Entry Points & Code Map

| Gate | Working directory | Path |
| --- | --- | --- |
| Backend tests | `hackathon-backend` | `hackathon-backend/tests/` |
| Frontend lint | `hackathon-frontend` | ESLint flat config in `hackathon-frontend` |
| Frontend build | `hackathon-frontend` | `vite.config.js` |
| Docs link check | repo root | `docs/**/*.md` |

## 3. Method & Data Flow

Backend tests copy `data/` into a temporary directory, so they never mutate the real CSVs.
Frontend has no unit-test runner; correctness is lint plus a production build plus a browser
check. Docs changes are validated by resolving every relative link and every backticked repo
path.

## 4. Procedure (Ordered Steps to Change This)

1. From `hackathon-backend`, run the pytest command below.
2. From `hackathon-frontend`, run ESLint on the changed files, then `npx vite build`.
3. For UI work, open the page in a browser and exercise the changed control.
4. Update the affected topic doc under `docs/`.
5. Report exact command output deltas and any baseline failures you observed.

```powershell
# backend (from hackathon-backend)
.\.venv\Scripts\python.exe -m pytest -q -p no:warnings 2>&1 | Select-Object -Last 20

# frontend (from hackathon-frontend)
npx eslint src/client/features/<feature>/<file>.jsx 2>&1 | Select-Object -Last 20
npx vite build 2>&1 | Select-Object -Last 8
```

## 5. Verification & Quality Gate

Known backend baseline (recorded 2026-12-04): 14 tests in `tests/test_option_review.py` and
`tests/test_lazy_tabs_api.py` fail with
`dict contains fields not in fieldnames: 'previous_id'` because their CSV fixtures predate the
`previous_id` column. Treat only those as pre-existing.

Known frontend baseline: `src/server/services/pypcsService.js` reports
`'Buffer' is not defined (no-undef)` in `proxyRawRequest`. No `npm test`, lint script, or
typecheck script exists.

## 6. Known Limitations & Failure Modes

- A successful `vite build` does not prove rendering; add a browser check for UI changes.
- Backend has no lint config; `python -m py_compile <files>` is the minimum syntax gate.
- Do not "fix" baseline failures unless the task explicitly includes them.
- Never run tests against the real data directory through environment overrides.

## 7. References

- [Backend AGENTS.md](../hackathon-backend/AGENTS.md)
- [Frontend AGENTS.md](../hackathon-frontend/AGENTS.md)
- [Build and run](01-build-and-run.md)

