# <Topic Title>

> Copy this file to `docs/NN-<task>.md` (next free number, stable forever) and link it from `docs/00-master.md`.
> Target length: 70-160 lines. Short paragraphs, tables, and numbered steps only.

## Abstract

Two to four sentences: what this topic covers, which roles or agents use it, and the one
architectural invariant that must never be broken.

## 1. Purpose & Scope

- In scope: the exact views, domains, or agent tasks this document covers.
- Out of scope: adjacent topics, with relative links to their docs.

## 2. Entry Points & Code Map

Use repo-relative paths only. Omit a row when the topic has no such layer.

| Layer | Path |
| --- | --- |
| Browser route | `hackathon-frontend/src/client/routes/constants.js` |
| Page / component | `hackathon-frontend/src/client/features/...` |
| Client API slice | `hackathon-frontend/src/client/app/api/...` |
| Express route | `hackathon-frontend/src/server/routes/api...` |
| Express service | `hackathon-frontend/src/server/services/...` |
| FastAPI router | `hackathon-backend/app/routers/...` |
| FastAPI service | `hackathon-backend/app/services/...` |
| Data file(s) | `hackathon-backend/data/...` |
| Tests | `hackathon-backend/tests/...` |

## 3. Method & Data Flow

Numbered lifecycle from user action to stored bytes, naming the exact functions that matter.
State the role checks, validation rules, and mutation rules in force.

## 4. Procedure (Ordered Steps to Change This)

1. First change (data contract or backend service).
2. Next change (router and permissions).
3. Next change (Express proxy route and service).
4. Next change (client API slice).
5. Next change (UI component).
6. Verify, then update this document.

## 5. Verification & Quality Gate

Exact commands and what a pass looks like. Reference known baseline failures instead of repeating them.

## 6. Known Limitations & Failure Modes

Real traps observed in this repo: missing proxy routes, stale instructions, immutability rules,
409 conflicts, hidden tabs, and baseline test failures.

## 7. References

- [Master index](00-master.md)
- [Agent workflow](06-agent-workflow-and-skills.md)
- Source files listed above, linked with relative paths.


