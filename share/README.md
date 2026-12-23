# Quality Matrix — "How to Use the New System" Share Package

Self-contained onboarding deck and reproducible build script for **Quality Matrix**, the web workspace unifying Product Info, Actionable Items, Quality Product Matrix, SOPMOD Chat, and Admin governance.

---

## 1. Package Contents

| File | Purpose |
| --- | --- |
| `Quality-Matrix-How-To-Use.pptx` | 20-slide Intel dark-theme presentation (`16:9`, `13.333" × 7.5"`) with UI screenshots, role/notification/troubleshooting tables, glossary, and presenter speaker notes on every slide. |
| `Quality-Matrix-How-To-Use.pdf` | Optional read-only PDF export of the deck for sharing where PowerPoint is unavailable. |
| `build_deck.py` | Deterministic `python-pptx` generator that builds and verifies `Quality-Matrix-How-To-Use.pptx` directly from the Intel dark template and `docs/screenshots/*.png`. |
| `README.md` | This guide: audience, presenter paths, source doc index, and exact rebuild commands. |
| `quality-matrix-how-to-use-package.zip` | Compressed (`ZIP_DEFLATED`) share bundle containing `Quality-Matrix-How-To-Use.pptx` (plus the PDF when present), `build_deck.py`, and `README.md`. |

---

## 2. Who This Package Is For

| Audience | What You Will Learn |
| --- | --- |
| **TI (Technical Integrator)** | Creating Product Info tickets, selecting applicable modules, filling TI rows, handing off via **Submit TI part**, completing **Final submit**, governing **Field options**, and maintaining Actionable Items / Quality Product Matrix records. |
| **ME (Module Engineer)** | Requesting an account with exact work email, understanding `PdO owner (email)` edit scoping, completing owned-module reviews (**Mark my review done**), and recording Quality Product Matrix decisions + `No Go` evidence. |
| **Quality Rep** | Owner-scoped Product Info and Quality Product Matrix editing plus adding/editing quality checks in **Actionable Items**. |
| **Admin** | Approving pending accounts with role/email checks, revising immutable Final tickets (`Rev of <id>`), auditing **Activity** diffs, subscribing via **RSS/JSON** feeds, and configuring **Change Watches**. |
| **Viewer / Guest** | Browsing workspaces read-only, exporting Quality Product Matrix CSVs, and querying **SOPMOD Chat**. |

---

## 3. Presenter Paths

### 15-Minute All-Hands Presenter Path (11 Core Slides)

Use this fast-track sequence for a broad team kickoff; leave the remaining slides in the deck as a self-service leave-behind.

| Time | Slides | Topic & Key Point |
| --- | --- | --- |
| **0:00 – 2:00** | **1 – 2** | **Opening & Mental Model:** How Product Info + Actionable Items feed Quality Product Matrix decisions and SOPMOD Chat. |
| **2:00 – 4:30** | **3 – 4** | **Roles & Access:** `PdO owner (email)` scoping, Guest vs. active accounts, and entering work email at Sign Up. |
| **4:30 – 8:30** | **6 – 8** | **Product Info Lifecycle:** Selecting modules first, TI → ME handoff (`Waiting for ME`), owned vs. read-only ME view, and immutable Finals. |
| **8:30 – 10:30** | **10** | **Actionable Items:** Module tabs, column filters, and how applicability rules drive `NA auto` in the Quality Product Matrix. |
| **10:30 – 13:00** | **12 – 13** | **Quality Product Matrix:** Completion formula, `Needs review only`, mandatory review comments, and `No Go` evidence attachments. |
| **13:00 – 15:00** | **18, 20** | **Self-Service Troubleshooting & Close:** Point teammates to Slide 18 (common fixes), Slide 19 (Glossary), live app URL, and Admin contact. |

*(Optional quick swap: if Admins are in the room, spend 1 minute on **Slide 15** or **Slide 17**; if showcasing AI Q&A, show **Slide 14**.)*

### 30-Minute Full Role Walkthrough (All 20 Slides)

1. **Opening & Access (Slides 1–5, ~7 min):** Workspace overview, capability matrix, Sign In / Sign Up / Guest, navigation `/` search, and Appearance settings.
2. **Product Info (Slides 6–9, ~8 min):** Ticket setup, matrix grid & lifecycle, ME module review vs. read-only view, Review Submissions, and Field Options governance.
3. **Actionable Items (Slides 10–11, ~4 min):** Filtering checks and applicability rules, adding/editing items, and Actionable Items role gates.
4. **Quality Product Matrix & Chat (Slides 12–14, ~5 min):** Completion tracking, draft vs. final save rules + `No Go` attachments, and SOPMOD Chat caveats.
5. **Admin Governance, Mail & Reference (Slides 15–20, ~6 min):** Account approvals, Activity/History diffs, RSS/JSON feeds, Change Watches, Email notification rules, Troubleshooting, Glossary, and Close.

### Slide-by-Slide Quick Index

| Slide | Title | Layout |
| --- | --- | --- |
| 1 | Quality Matrix: How to Use the New System | `0 \| Title Slide 1` |
| 2 | One Workspace for Product Quality | `31 \| Title, Sub, Content + Photo` |
| 3 | Roles, Scope, and Edit Rules | `27 \| Title Only` |
| 4 | Getting Started: Sign In, Sign Up, or Browse as Guest | `19 \| 2 Columns + Headers` |
| 5 | Navigation, Quick Search, and Personal Settings | `19 \| 2 Columns + Headers` |
| 6 | Product Info: Starting a Ticket | `31 \| Title, Sub, Content + Photo` |
| 7 | Product Info: Matrix Grid & Ticket Lifecycle | `31 \| Title, Sub, Content + Photo` |
| 8 | Product Info: ME Module Review vs. Read-Only View | `19 \| 2 Columns + Headers` |
| 9 | Product Info: Review Submissions & Field Options | `19 \| 2 Columns + Headers` |
| 10 | Actionable Items: Browse, Search, and Filter | `31 \| Title, Sub, Content + Photo` |
| 11 | Actionable Items: Add, Edit, and Role Controls | `19 \| 2 Columns + Headers` |
| 12 | Quality Product Matrix: Statuses & Completion | `31 \| Title, Sub, Content + Photo` |
| 13 | Quality Product Matrix: Recording Decisions & Evidence | `31 \| Title, Sub, Content + Photo` |
| 14 | Chat Assistant (SOPMOD) | `31 \| Title, Sub, Content + Photo` |
| 15 | Users (Admin Only): Account Approvals & Roles | `31 \| Title, Sub, Content + Photo` |
| 16 | Users (Admin Only): Activity, Feeds, and Change Watches | `19 \| 2 Columns + Headers` |
| 17 | Email Notifications: When & Who | `27 \| Title Only` |
| 18 | Troubleshooting Quick Reference | `27 \| Title Only` |
| 19 | Glossary | `27 \| Title Only` |
| 20 | Close | `44 \| End Slide` |

---

## 4. Source Documentation

All workflow rules, permissions, notifications, and screenshots in this deck trace back to the repository documentation:

- **Master index:** [`docs/00-master.md`](../docs/00-master.md)
- **Procedures & architecture (`01`–`07`):**
  - [`docs/01-build-and-run.md`](../docs/01-build-and-run.md)
  - [`docs/02-quality-gates.md`](../docs/02-quality-gates.md)
  - [`docs/03-proxy-contract.md`](../docs/03-proxy-contract.md)
  - [`docs/04-add-endpoint-e2e.md`](../docs/04-add-endpoint-e2e.md)
  - [`docs/05-add-tab-e2e.md`](../docs/05-add-tab-e2e.md)
  - [`docs/06-agent-workflow-and-skills.md`](../docs/06-agent-workflow-and-skills.md)
  - [`docs/07-docs-maintenance-loop.md`](../docs/07-docs-maintenance-loop.md)
- **Shared features (`08`–`13`):**
  - [`docs/08-auth-and-rbac.md`](../docs/08-auth-and-rbac.md)
  - [`docs/09-csv-storage-and-concurrency.md`](../docs/09-csv-storage-and-concurrency.md)
  - [`docs/10-pypcs-workflow-and-revisions.md`](../docs/10-pypcs-workflow-and-revisions.md)
  - [`docs/11-option-review-and-field-options.md`](../docs/11-option-review-and-field-options.md)
  - [`docs/12-change-log-and-notifications.md`](../docs/12-change-log-and-notifications.md)
  - [`docs/13-health-and-product-basis.md`](../docs/13-health-and-product-basis.md)
- **Workspace tabs (`14`–`21`):**
  - [`docs/14-tab-home.md`](../docs/14-tab-home.md)
  - [`docs/15-tab-auth-login-and-requests.md`](../docs/15-tab-auth-login-and-requests.md)
  - [`docs/16-tab-admin-users.md`](../docs/16-tab-admin-users.md)
  - [`docs/17-tab-product-info-pypcs.md`](../docs/17-tab-product-info-pypcs.md)
  - [`docs/18-tab-actionable-items.md`](../docs/18-tab-actionable-items.md)
  - [`docs/19-tab-quality-product-matrix.md`](../docs/19-tab-quality-product-matrix.md)
  - [`docs/20-tab-chat-nyra.md`](../docs/20-tab-chat-nyra.md)
  - [`docs/21-tab-legacy-hidden-tabs.md`](../docs/21-tab-legacy-hidden-tabs.md)
- **Legacy narrative reference:** [`docs/archive/USER_GUIDE.md`](../docs/archive/USER_GUIDE.md)
- **UI captures:** `docs/screenshots/*.png` (18 captures embedded without cropping)

---

## 5. Exact Rebuild Command

### Prerequisites

- Python 3.10+ (tested on Python 3.15) with `python-pptx 1.0.2` (installs `Pillow` and `lxml`).
- Intel dark brand template at:
  `C:\Users\anhminhp\OneDrive - Intel Corporation\Documents\Intel\Custom Office Templates\brand-ppt-template-dark.pptx`
  (or pass `--template "<path>"`).
- Repository screenshots in `docs/screenshots/`.

### Rebuild Deck + Verify (from repo root)

```powershell
python share/build_deck.py
```

### Rebuild Deck, Verify, and Refresh ZIP Package (from repo root)

```powershell
python share/build_deck.py --package-zip
```

### Override Template Path (if running on another machine)

```powershell
python share/build_deck.py --template "C:\path\to\brand-ppt-template-dark.pptx" --package-zip
```

Running `build_deck.py` automatically reopens the generated `.pptx` and verifies:
- Exactly 20 slides (`13.333" × 7.5"` widescreen)
- Zero placeholder prompts (`"Click to add"`, `"Click to edit"`, `"Lorem ipsum"`)
- Zero empty or unfilled placeholders
- All 18 screenshots strictly within slide bounds with zero crop (`crop_* == 0`)
- Explicit solid fills and `IntelOne Text` fonts on all table cells
- Non-empty speaker notes on every slide (`1..20`)

### Optional: refresh the PDF export (Windows, PowerPoint installed)

The PDF is produced from the rebuilt deck with PowerPoint COM automation; rerun the build with
`--package-zip` afterwards so the zip picks it up:

```powershell
$ppt = New-Object -ComObject PowerPoint.Application
$pres = $ppt.Presentations.Open((Resolve-Path share\Quality-Matrix-How-To-Use.pptx).Path, $true, $false, $false)
$pres.SaveAs((Join-Path (Resolve-Path share).Path "Quality-Matrix-How-To-Use.pdf"), 32)
$pres.Close(); $ppt.Quit()
python share/build_deck.py --package-zip
```
