# Agent Workflow and Skills

## Abstract

Every agent session on this repo follows the same pre-flight: read this docs index, read the
owning AGENTS.md, record work state, then load only the topic docs for the task. Skills are
tools, not substitutes for repo evidence; every claim must be checked against source.

## 1. Purpose & Scope

- In scope: how an agent should plan, track, verify, and record work in this project.
- Out of scope: product behaviour, documented in [the tab docs](00-master.md) and
  [the feature docs](00-master.md).

## 2. Entry Points & Code Map

| Instruction source | Path |
| --- | --- |
| Backend rules | `hackathon-backend/AGENTS.md` |
| Frontend rules | `hackathon-frontend/AGENTS.md` |
| Copilot standards | `hackathon-frontend/.github/instructions/copilot.instructions.md` |
| shadcn rules | `hackathon-frontend/.github/instructions/shadcn-ui.instructions.md` |
| Plan/handoff records | `.ai/codex/*.prompt.md`, `.ai/codex/*.plan.md`, `.ai/codex/*.result.md` |
| Progress logs | `.ai/progress/*.md` |
| E2E fixtures and seeds | `.ai/e2e/` |

## 3. Method & Data Flow

1. Pre-flight: read `docs/README.md` routing table, then the owning `AGENTS.md`.
2. Plan: for multi-step work use the `antigravity-plan` skill (`agy` plans, Codex executes).
   Inline repo facts in the brief because `agy` cannot read files.
3. Track: use `work_state_write` / `work_state_read` as the canonical to-do list.
4. Recall: search prior context with the claude-mem `mem_search` tool before re-deriving it.
5. Execute: load only the relevant topic docs; verify paths and symbols in source.
6. Verify: run the gates in [quality-gates.md](02-quality-gates.md).
7. Record: save the prompt, plan, and result under `.ai/codex/`, and update `docs/`.

## 4. Procedure (Ordered Steps to Change This)

1. Read the routing table in `docs/README.md` and follow the ordered doc list for the task.
2. Write a short brief to `.ai/codex/<task>.prompt.md` with inlined context.
3. If asking Antigravity: `python scripts/agy_plan.py --brief @.ai/codex/<task>.prompt.md
   --out .ai/codex/<task>.plan.md`. A one-sentence plan means it stalled; inline more context.
4. Execute the plan with Codex; validate every path and claim against the repo.
5. Run the gates, then write `.ai/codex/<task>.result.md` with files changed and results.
6. Update the owning topic doc and `docs/README.md` when a file is added.

## 5. Verification & Quality Gate

- No claim in a plan or doc survives without a matching path on disk.
- Work state is updated when a step completes.
- Gates are run and baseline deltas are reported.

## 6. Known Limitations & Failure Modes

- Both AGENTS.md files say "always enable caveman"; caveman is a compression tool, not a
  license to omit detail from docs.
- `agy` cannot read files and has no permissions; short replies mean it stalled.
- Antigravity plans are untrusted input; they have already contained stale claims.
- claude-mem writes can fail when the observer is signed out; session notes may not persist.

## 7. References

- [Docs index](00-master.md)
- [Quality gates](02-quality-gates.md)
- [Docs maintenance loop](07-docs-maintenance-loop.md)


