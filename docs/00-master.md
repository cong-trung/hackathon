# Quality Matrix Agent Docs - Master

## Abstract

This is the single entry point for agent work on TheMatrix / Quality Matrix. Each task lives in
its own numbered Markdown file (`01-` to `21-`), and every file links back here. An agent reads
this master, picks the task, and follows the listed files in order.

## 0. How to Use This File

1. Read the routing table in section 4 for your task.
2. Open the numbered files it lists, in that order.
3. Read the owning `AGENTS.md`:
   [backend](../hackathon-backend/AGENTS.md) or [frontend](../hackathon-frontend/AGENTS.md).
4. Record the task in `work_state_write`; search prior context with `mem_search`.
5. Run the gates in [02-quality-gates.md](02-quality-gates.md) before claiming done.
6. Update the affected numbered file in the same change set
   ([07-docs-maintenance-loop.md](07-docs-maintenance-loop.md)).

Numbering is stable. Never renumber an existing file; append a new task as the next number.

## 1. Agent Procedures (01-07)

| # | Task | File | Use when |
| --- | --- | --- | --- |
| 01 | Build, run, and verify | [01-build-and-run.md](01-build-and-run.md) | Starting a local or Docker stack |
| 02 | Quality gates | [02-quality-gates.md](02-quality-gates.md) | Before reporting any change done |
| 03 | Three-hop API contract | [03-proxy-contract.md](03-proxy-contract.md) | Touching any `/api/*` call |
| 04 | Add an endpoint end-to-end | [04-add-endpoint-e2e.md](04-add-endpoint-e2e.md) | New backend + proxy + client capability |
| 05 | Add a tab end-to-end | [05-add-tab-e2e.md](05-add-tab-e2e.md) | New route, sidebar item, or page |
| 06 | Agent workflow and skills | [06-agent-workflow-and-skills.md](06-agent-workflow-and-skills.md) | Planning with Antigravity, memory, work state |
| 07 | Docs maintenance loop | [07-docs-maintenance-loop.md](07-docs-maintenance-loop.md) | After any code change |

## 2. Shared Features (08-13)

| # | Feature | File |
| --- | --- | --- |
| 08 | Auth, roles, permissions | [08-auth-and-rbac.md](08-auth-and-rbac.md) |
| 09 | CSV storage, locking, concurrency | [09-csv-storage-and-concurrency.md](09-csv-storage-and-concurrency.md) |
| 10 | PYPCS workflow and revisions | [10-pypcs-workflow-and-revisions.md](10-pypcs-workflow-and-revisions.md) |
| 11 | Option review and field options | [11-option-review-and-field-options.md](11-option-review-and-field-options.md) |
| 12 | Change log, history, notifications, change watches, change feeds | [12-change-log-and-notifications.md](12-change-log-and-notifications.md) |
| 13 | Health, product basis, solutions, PdO | [13-health-and-product-basis.md](13-health-and-product-basis.md) |

## 3. Workspace Tabs (14-21)

| # | Route | File | UI notes |
| --- | --- | --- | --- |
| 14 | `/` | [14-tab-home.md](14-tab-home.md) | Idea hub, workspace launcher |
| 15 | `/login`, `/request-account` | [15-tab-auth-login-and-requests.md](15-tab-auth-login-and-requests.md) | Sign in, request access, guest |
| 16 | `/admin/users` | [16-tab-admin-users.md](16-tab-admin-users.md) | Users, Activity, Dashboard, Watches |
| 17 | `/product-info` | [17-tab-product-info-pypcs.md](17-tab-product-info-pypcs.md) | Matrix submission, review, field options |
| 18 | `/actionable-items` | [18-tab-actionable-items.md](18-tab-actionable-items.md) | View 2 action items |
| 19 | `/quality-product-matrix` | [19-tab-quality-product-matrix.md](19-tab-quality-product-matrix.md) | View 3 decisions and evidence |
| 20 | `/chat` | [20-tab-chat-nyra.md](20-tab-chat-nyra.md) | SOPMOD / NYRA assistant |
| 21 | `/ti/*`, `/pdo/*`, `/gl-mqr/*` | [21-tab-legacy-hidden-tabs.md](21-tab-legacy-hidden-tabs.md) | Hidden but supported APIs |

Screenshots are in `screenshots/` and referenced from the tab files.

## 4. Task Routing (Read in This Order)

| Agent task | Read in order | Likely files to touch |
| --- | --- | --- |
| Any task | 00 -> 06 -> owning `AGENTS.md` | `.ai/codex/` prompt/plan/result |
| Start the stack | 01 | `.env.development`, `docker-compose.yaml` |
| Verify before done | 02 -> 07 | changed files + owning doc |
| Add/change an endpoint | 03 -> 04 -> relevant 08-13 + 14-21 -> 02 | `app/routers/*.py`, `app/services/*.py`, `src/server/routes/api*`, `src/client/app/api/*` |
| Add a tab/page | 05 -> 03 -> 07 | `routes/constants.js`, `routes/routes.js`, `features/<new>/`, a new `NN-*.md` |
| Product Info / PYPCS | 17 -> 10 -> 09 -> 02 | `PYPCSMatrixTab.jsx`, `pypcsSubmissionsApi.js`, `app/routers/pypcs.py`, `services/pypcs_service.py`, `me_review.py` |
| Actionable Items / View 2 | 18 -> 08 -> 09 | `ActionableItemsPage.jsx`, `pypcsActionItemsApi.js`, `View2/PYPCS_ActionItems.csv` |
| Quality Product Matrix / View 3 | 19 -> 09 -> 03 | `QualityProductMatrixPage.jsx`, `productActionMatrixApi.js`, `routers/product_action_matrix.py`, `services/product_action_matrix_service.py` |
| Chat / SOPMOD | 20 -> 01 -> 03 | `ChatBotPage.jsx`, `chatApi.js`, `routes/api/chat.js`, `routers/chat.py`, `services/chat_*.py` |
| Auth, roles, Users tab, SSO | 08 -> 16 or 15 -> SSO_SETUP_FOR_IT.md (SSO) | `UsersPage.jsx`, `WatchesTab.jsx`, `EntityHistorySheet.jsx`, `adminApi.js`, `authApi.js`, `LoginPage.jsx`, `MicrosoftSsoButton.jsx`, `authService.js`, `routers/admin.py`, `routers/auth.py`, `auth.py`, `services/sso.py`, `services/change_watch.py` |
| Mail, notifications, history | 12 -> MAIL_SETUP_FOR_IT.md | `services/notification_service.py`, `change_log.py`, `submission_history.py`, `due_reminder_service.py` |
| TI / PdO / GL-MQR APIs | 21 -> 13 | `routes/api/{ti,pdo,glMqr}.js`, `routers/{product_basis,solutions,pdsolutions}.py` |

## 5. File Layout Rules

- One task per file: `NN-<kebab-name>.md`, two-digit zero-padded number, stable forever.
- Every numbered file starts with `# <Title>`, then the sections in
  [TEMPLATE.md](TEMPLATE.md): Abstract, 1 Purpose & Scope, 2 Entry Points & Code Map,
  3 Method & Data Flow, 4 Procedure, 5 Verification, 6 Limitations, 7 References.
- All links are repo-relative with forward slashes and resolve from `docs/`.
- Keep each file to roughly 70-160 lines; link to source instead of copying payloads.
- New file => add a row to the matching table above and to the routing table if needed.

## 6. Validation

```powershell
# relative links in all active docs
Get-ChildItem docs -File -Filter *.md | ForEach-Object {
  $file = $_; $dir = $file.DirectoryName
  [regex]::Matches((Get-Content -Raw $file.FullName), '\]\(([^)#]+?)(#[^)]*)?\)') | ForEach-Object {
    $p = $_.Groups[1].Value
    if ($p -notmatch '^(https?:|mailto:)' -and -not (Test-Path (Join-Path $dir $p))) { "BROKEN: $($_.Value) in $($file.Name)" }
  }
}
```

Acceptance: zero broken links, every backticked repo path exists, and every numbered file has
the template headings.

## 7. Other Files

- [MAIL_SETUP_FOR_IT.md](MAIL_SETUP_FOR_IT.md): SMTP relay configuration for IT/ops.
- [SSO_SETUP_FOR_IT.md](SSO_SETUP_FOR_IT.md): Microsoft Entra ID app registration request and deployment steps for IT/ops.
- [TEMPLATE.md](TEMPLATE.md): the paper template for new numbered files.
- [../share/README.md](../share/README.md): shareable onboarding deck package ("How to Use the New System": 20-slide pptx from the Intel dark template, PDF, build script, zip).
- `screenshots/`: UI captures 01-30 referenced by tab files.
- `archive/`: frozen legacy dumps (`USER_GUIDE`, `ARCHITECTURE`, `API_ENDPOINTS`, `DATA_MODEL`).
