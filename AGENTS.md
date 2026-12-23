# AGENTS.md

## Start here

Before any task, read [docs/00-master.md](docs/00-master.md). Its routing table lists the topic docs
to read, in order, for the task you are doing (tabs, shared features, endpoints, builds).

## Scope

This file applies to the whole repository. Nested instructions take precedence:
[docs/00-master.md](docs/00-master.md), then [hackathon-backend/AGENTS.md](hackathon-backend/AGENTS.md)
or [hackathon-frontend/AGENTS.md](hackathon-frontend/AGENTS.md) for code changes.

## Non-negotiables

- Browser calls go through the Express proxy; a new FastAPI endpoint without a proxy route is a
  browser 404. See [docs/03-proxy-contract.md](docs/03-proxy-contract.md).
- Wrap CSV read-modify-write in `locked_files(...)`; final PYPCS submissions are immutable and
  revisions use `previous_id`.
- Run the gates in [docs/02-quality-gates.md](docs/02-quality-gates.md) and report deltas
  against the documented baseline failures.
- Update the owning topic doc and [docs/00-master.md](docs/00-master.md) in the same change set.


