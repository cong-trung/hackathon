# Docs Maintenance Loop

## Abstract

These docs are the agent's operating manual, so they rot faster than normal documentation.
Any change to a route, endpoint, CSV column, role rule, or baseline test count must update the
owning topic doc in the same change set.

## 1. Purpose & Scope

- In scope: when and how to update `docs/tabs/`, `docs/features/`, and `docs/agent/`.
- Out of scope: installation instructions in the root README.

## 2. Entry Points & Code Map

| Trigger | Doc to update |
| --- | --- |
| Route or page changed | `docs/tabs/<tab>.md` |
| Endpoint or proxy changed | `docs/tabs/<tab>.md` and `docs/agent/proxy-contract.md` |
| CSV column or file moved | `docs/features/csv-storage-and-concurrency.md` |
| Role or permission changed | `docs/features/auth-and-rbac.md` and affected tab docs |
| Mail or notification changed | `docs/features/change-log-and-notifications.md` |
| Baseline test count changed | `docs/agent/quality-gates.md` |
| New doc added or removed | `docs/README.md` |

## 3. Method & Data Flow

Docs are validated mechanically: every relative Markdown link must resolve from its file, every
backticked repo path must exist, and every topic doc under `tabs/`, `features/`, and `agent/`
must contain the template headings from `docs/TEMPLATE.md`.

## 4. Procedure (Ordered Steps to Change This)

1. Make the code change and run the gates.
2. Open the owning topic doc and update Entry Points, Data Flow, Procedure, and Limitations.
3. If a new file was added, update the index table in `docs/README.md`.
4. Run the validation block below.
5. Only then report the change as done.

```powershell
# From repo root: verify relative links in all active docs
Get-ChildItem docs -Recurse -Filter *.md | Where-Object { $_.FullName -notmatch 'docs\\archive' } | ForEach-Object {
  $dir = $_.DirectoryName
  [regex]::Matches((Get-Content -Raw $_.FullName), '\]\(([^)#]+?)(#[^)]*)?\)') | ForEach-Object {
    $p = $_.Groups[1].Value
    if ($p -notmatch '^(https?:|mailto:)') { if (-not (Test-Path (Join-Path $dir $p))) { "BROKEN: $($_.Groups[0].Value) in $($_)" } }
  }
}
```

## 5. Verification & Quality Gate

- Zero broken relative links in active docs.
- Every backticked `hackathon-backend/...`, `hackathon-frontend/...`, `.ai/...`, or `docs/...`
  path exists.
- `git status --short` shows changes under `docs/` only for a docs-only task.

## 6. Known Limitations & Failure Modes

- Links inside `docs/archive/` point to archived siblings and are excluded from checks.
- Screenshots are binary; never rename one without updating every reference.
- Do not copy large payloads from `docs/archive/`; link to source files instead.
- Stale claims in `AGENTS.md` are documented in [proxy-contract.md](03-proxy-contract.md); do not
  propagate them into topic docs.

## 7. References

- [Docs index](00-master.md)
- [Template](TEMPLATE.md)
- [Agent workflow](06-agent-workflow-and-skills.md)


