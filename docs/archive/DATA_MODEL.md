> **ARCHIVED.** This file is a frozen legacy dump kept for historical reference.
> The active agent docs start at [docs/README.md](../README.md).

---

# Data Model

The Quality Matrix has **no database**. All state lives in CSV (and optionally XLSX) files under one data directory (`DATA_DIR`) plus an evidence folder for uploaded files. This document is the "schema" of those files: layout, columns, value conventions, relationships and maintenance scripts.

For the system overview see [ARCHITECTURE.md](ARCHITECTURE.md); for the endpoints that read and write these files see [API_ENDPOINTS.md](API_ENDPOINTS.md).

## Contents

- [Storage engine](#storage-engine)
- [Directory layout](#directory-layout)
- [Value conventions](#value-conventions)
- [Files](#files): [Auth](#auth) · [Quality Matrix](#quality-matrix-view-1--product-info) · [Settings](#quality-matrix-settings) · [View 2](#view-2--action-items) · [View 3](#view-3--product-action-decisions) · [TI / PdO / GL-MQR](#ti-pdo-and-gl-mqr) · [XRB and unused files](#xrb-and-unused-files) · [Evidence folder](#evidence-folder)
- [Relationships](#relationships)
- [Derived values (not stored)](#derived-values-not-stored)
- [Migrations and maintenance](#migrations-and-maintenance)
- [Test and seed data](#test-and-seed-data)

## Storage engine

| Aspect | Behaviour | Source |
|--------|-----------|--------|
| Location | `DATA_DIR` = env `QUALITY_MATRIX_DATA_DIR`, default `data` (relative to the backend working directory). In Docker the team share is mounted at `/app/data` (`docker-compose.yaml`). | [`app/config.py`](../hackathon-backend/app/config.py) |
| Evidence location | `EVIDENCE_DIR` = env `QUALITY_MATRIX_EVIDENCE_DIR`; the default is a team network share (see [Evidence folder](#evidence-folder)). Not under `DATA_DIR`. | `app/config.py` |
| Format | Header row + rows, UTF-8. Writers emit a **UTF-8 BOM** (`EF BB BF`); readers use `utf8-lossy` (bad bytes become `U+FFFD` instead of failing). Every value is read as a string (`infer_schema_length=0`); there are no typed columns. | [`app/io/generic_csv.py`](../hackathon-backend/app/io/generic_csv.py), [`app/io/csv_excel.py`](../hackathon-backend/app/io/csv_excel.py) |
| CSV vs XLSX | Only the **schema-mapped** files (TI product basis, PdO matrix, GL-MQR solutions — see [TI, PdO and GL-MQR](#ti-pdo-and-gl-mqr)) go through `read_data`/`write_data`, which detect a real XLSX by content (`zipfile.is_zipfile`), **not** by extension, and read/write the first sheet. All other files are plain CSV only (generic helpers do not detect XLSX). | `app/io/csv_excel.py` |
| Concurrency | Every read-modify-write is wrapped in `locked_files(...)` (in-process `RLock` per absolute path, 30 s timeout → HTTP 503 `busy`). Locks are **per process**, so the backend must run as a **single uvicorn worker**. | [`app/io/concurrency.py`](../hackathon-backend/app/io/concurrency.py) |
| Atomic writes | Whole-file rewrites go to a temp file in the same folder, `fsync`, then `os.replace`; `PermissionError` (e.g. file open in Excel) is retried 10 × 0.3 s, then 503 `busy`. Append-only logs use `append_bytes` (also retried). | `app/io/concurrency.py` |
| Optimistic concurrency | Editable records expose an opaque `version` (`sha256` of the normalised field values, first 16 hex chars). Clients send it back as `expected_version`; a mismatch returns 409 `{"code": "conflict"}`. Versions are **derived, never stored**. | `record_version` in `app/io/concurrency.py` |
| Missing files | Most files are created on demand; a missing file reads as empty (`read_generic_csv` returns `[]`). Product-basis reads of a missing file return the configured header set and no rows. | `generic_csv.py`, `csv_excel.py` |
| Legacy-layout guard | At import time [`app/main.py`](../hackathon-backend/app/main.py) raises `RuntimeError` if any pre-folder file name (`LEGACY_ROOT_DATA_FILES`, e.g. `PYPCS_Submissions.csv`, `Solution.csv`) still sits directly in `DATA_DIR`. Run the [layout migration](#migrations-and-maintenance) first. | `app/main.py` |
| Caches | View 3 matrix and chat snapshots are cached and keyed on file `mtime`/size, so manual edits to the files are picked up on the next request. | `product_action_matrix_service.py`, `chat_context.py`, `chat_retrieval.py` |

## Directory layout

`Used by UI` = a frontend screen reads/writes the file through the API (see [ARCHITECTURE.md](ARCHITECTURE.md#frontend-architecture)).

```text
DATA_DIR/
├── Auth/
│   ├── Users.csv                      accounts (auth.py)                         UI: Users admin, login
│   ├── AuditLog.csv                   one row per mutating request (auth.py)     UI: no (file only)
│   ├── ChangeLog.csv                  field-level change log (change_log.py)     UI: Change log (admin)
│   └── MailLog.csv                    every notification attempt                 UI: no (file only)
├── QualityMatrix/                     View 1 – Product Info
│   ├── PYPCS_Submissions.csv          one row per ticket (submission)            UI: Product Info
│   ├── PYPCS_SubmissionCells.csv      per-question/per-module answers            UI: Product Info
│   ├── PYPCS_OptionReviews.csv        review decisions for custom "Other" values UI: Option review  (created on demand)
│   ├── Settings/
│   │   ├── PYPCS_Modules.csv          module catalogue (canonical module keys)   UI: yes (read)
│   │   ├── PYPCS_Questions.csv        question catalogue                         UI: yes (read; options edited by option review)
│   │   ├── PYPCS_QuestionModuleMap.csv  question × module visibility/required    UI: yes (read)
│   │   └── Operation_Process_Step.csv operation step options per module          UI: yes (read; option review can append)
│   ├── History/
│   │   └── PYPCS_SubmissionHistory.csv  JSON snapshots of replaced/deleted tickets  UI: no (audit only)
│   └── Source/
│       └── Test Quality Product Matrix_Curent.xlsx   original workbook; not read by app/ <!-- TODO: document purpose -->
├── View2/
│   └── PYPCS_ActionItems.csv          actionable-item catalogue                  UI: View 2
├── View3/
│   └── PYPCS_ProductActionDecisions.csv  decisions only (matrix is generated)    UI: View 3
├── TI/
│   ├── ProductBasisInfo_STHI.csv      (currently a real XLSX with a .csv name)   UI: Product Basis tab (hideable)
│   └── ProductBasisInfo_LCBI.csv                                                 UI: Product Basis tab (hideable)
├── PdO/
│   ├── ProductSolutionMatrix_STHI.csv                                            UI: PdSolutions tab (hideable)
│   └── ProductSolutionMatrix_LCBI.csv
├── GL-MQR/
│   └── Solution.csv                   solution catalogue                         UI: Solutions tab (hideable)
├── XRB.csv                            optional export, chat only (not in repo data/)
├── PYPCS_logic.xlsx, PYPCS_logic_rev2.xlsx   reference workbooks; not read by app/ <!-- TODO: document purpose -->
└── backups/                           timestamped copies written by one-off scripts (see Migrations)

EVIDENCE_DIR/                          (separate location, default = team network share)
└── <product folder>/<uploaded evidence files>
```

Notes:

- The TI/PdO/GL-MQR APIs stay enabled even when the corresponding UI tabs are hidden ([`hackathon-backend/AGENTS.md`](../hackathon-backend/AGENTS.md)).
- `backups/` content in the repo's `hackathon-backend/data/` is historic output of past scripts (`module_keys_*`, `settings_db_cutover_*`, `quality_matrix_import_*`, `admin_*` …) and is not read by the app.
- `Role.csv` and `User.csv` are mentioned in the backend AGENTS file as present-but-unused; they do not exist in the checked-in `data/`.

## Value conventions

| Convention | Meaning | Where |
|------------|---------|-------|
| `\|`-joined multi-values | Several values in one cell, e.g. `A\|B\|C`; split with `split_options`/`split_pipe_value` (trimmed, empties dropped). | `selected_modules`, `operation`, multiselect answers, View 2 applicability and `module`, `me_reviewed_modules`, `evidence` |
| Multiselect order | Canonical option order from `PYPCS_Questions.options`, then custom `Other` text in submitted order; duplicates removed case-insensitively. | `canonical_multiselect_answer` in [`pypcs_service.py`](../hackathon-backend/app/services/pypcs_service.py) |
| `All` / `NA` / `Multiple` | Applicability markers in View 2: `All`, `NA`/`N/A` and `Multiple` do **not** restrict an action (blank too). | View 2 applicability columns; `OPEN_APPLICABILITY_VALUES` in View 3 service |
| `Other` + custom text | A select/multiselect with an `Other` option stores the typed text itself (≤ 100 chars) instead of the literal `Other`; those values feed the [option review](#qualitymatrixpypcs_optionreviewscsv-on-demand) queue. | Cells, submission summary fields |
| `Y` / `N` | Flags (`yn_to_bool` also accepts `YES`, `TRUE`, `1`, case-insensitive). | Modules `enabled_default`, Map `required`/`visible_default`, Questions `required_default` |
| Timestamps | UTC ISO-8601 with seconds and trailing `Z` (e.g. `2026-01-31T08:15:00Z`) from `timestamp_now()` / `action_item_timestamp()`. Older rows may differ. | all `*_at` columns |
| Ids | `submission_id`, `history_id`, `change_id`, `request_id`, `review_id` are UUID4 strings. | |
| Submission `status` | `draft` → `waiting_me` → `final`. Missing/unknown status is read as `final` (`normalize_status`). | `PYPCS_Submissions.status` |
| View 3 `status` | `Yes`, `Pending`, `NoGo`, `NA`. Legacy values map on read: `Y`→`Yes`, `N`→`Pending`, `NA`→`NA`, `N-Reviewed`/`N-reviewed`→`NoGo`. Blank = no saved decision (shown/exported as `Pending`). | `PYPCS_ProductActionDecisions.status` |
| View 3 `decision_state` | `draft` or `final`; legacy non-blank decisions default to `final`. | `PYPCS_ProductActionDecisions.decision_state` |
| Roles | `admin`, `ti`, `me`, `quality_rep`, `viewer`. Legacy aliases accepted: `editor`→`ti`, `guest`→`viewer`, `qualityrep`/`quality rep`→`quality_rep`. Cell `role` uses the question role `TI` or `ME` (upper-case), a different vocabulary. | `app/auth.py` |
| User `status` | `pending`, `active`, `rejected`, `disabled`. | `Users.status` (`_USER_STATUSES` in `routers/auth.py`) |
| Module keys | Stored with the exact spelling in `PYPCS_Modules.csv` (not upper-cased), e.g. `HDMx_AHMT`. `HDMx_*` keys group under the View 2/3 module group `HDMx`. | many |
| Messy headers | Files owned by the schema map (`TI`, `PdO`, `GL-MQR`) have real-world headers with typos and embedded newlines. `schema_config.py` maps variants to API keys; unknown extra columns are preserved on write. | [`app/schema_config.py`](../hackathon-backend/app/schema_config.py) |

## Files

Column tables list the real header row of the checked-in data. **Written by** names the backend module (router/service) that creates or updates the column; all of them go through the lock + atomic-write path unless noted. No data values are reproduced here.

### Auth

#### `Auth/Users.csv`

Local accounts. Key: `username`. Created on demand; an admin is bootstrapped from `QUALITY_MATRIX_ADMIN_USERNAME`/`_PASSWORD` when no active admin exists. `password_hash` is never returned by the API.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `username` | text, unique | Login name; `guest` is reserved for the one-click viewer login. | `auth.py`, `routers/auth.py` |
| `display_name` | text | Shown in the UI. | `routers/auth.py` |
| `email` | email | Required for `me`/`quality_rep` before approval; matched against PdO-owner emails for ME scope. | `routers/auth.py` |
| `password_hash` | scrypt hash string | **Secret.** Never expose or copy. | `auth.py` |
| `role` | enum | See [roles](#value-conventions). | `routers/auth.py` |
| `status` | enum | `pending` / `active` / `rejected` / `disabled`. | `routers/auth.py` |
| `created_at` | ISO timestamp | Request time. | `routers/auth.py` |
| `decided_by` | username | Admin who approved/rejected. | `routers/auth.py` |
| `decided_at` | ISO timestamp | Decision time. | `routers/auth.py` |

#### `Auth/AuditLog.csv`

Append-only request audit: one row per mutating API call. No key.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `timestamp` | ISO timestamp | Request time. | `auth.py` |
| `username` | text | Authenticated user. | `auth.py` |
| `method` | HTTP verb | Observed values: `POST`, `DELETE`. | `auth.py` |
| `path` | URL path | Request path. | `auth.py` |
| `status_code` | integer (as text) | Response status. | `auth.py` |

#### `Auth/ChangeLog.csv`

Append-only, one row **per changed field**; rows from one save share a `request_id`. Written best-effort (a failed audit write is logged and never fails the request). Created lazily with a BOM and CRLF line endings; values are clipped to 2000 chars; fields whose name contains `password`/`token`/`secret`/`hash` are flagged as secret and treated specially ([`change_log.py`](../hackathon-backend/app/services/change_log.py)). <!-- TODO: confirm the secret-field values are redacted rather than stored -->.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `change_id` | UUID | Row id. | `change_log.py` |
| `changed_at` | ISO timestamp | | `change_log.py` |
| `username` | text | Actor (`update_by`/`updated_by` elsewhere carry the same username). | `change_log.py` |
| `role` | enum | Actor role at the time. | `change_log.py` |
| `entity_type` | enum | `product_info`, `action_item`, `matrix_decision`, `user`, `option`. | `change_log.py` |
| `entity_id` | text | `submission_id`, action `nbr`, `product_key…`, username, … depending on `entity_type`. | routers/services |
| `ticket_label` | text | Human label (e.g. product name) for search. | routers/services |
| `action` | text | e.g. `create`, `update`, `delete`, `status_change`, `approve`, `role_change`, `password_change`, `me_review`, `option_map`. | routers/services |
| `field` | text | Changed field / question id. | routers/services |
| `module_key` | text | Module when the change is per module, else blank. | routers/services |
| `old_value` / `new_value` | text (≤ 2000) | Before / after. | routers/services |
| `request_id` | UUID | Groups the rows of one request. | `change_log.py` |

<!-- TODO: confirm the complete list of `action` values; the list above is what the code was seen to emit -->

#### `Auth/MailLog.csv`

One row per notification attempt, including skipped/failed ones. Created on demand.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `logged_at` | ISO timestamp | | `notification_service.py` |
| `event` | enum | `final`, `waiting_me`, `me_review_complete`. | `notification_service.py` |
| `submission_id` | UUID | Ticket the mail is about. | `notification_service.py` |
| `subject` | text | Mail subject. | `notification_service.py` |
| `to` / `cc` / `bcc` | address list | Recipients (personal data — do not paste into docs or tickets). | `notification_service.py` |
| `transport` | enum | `smtp` or `log` (log = not actually sent). | `notification_service.py` |
| `status` | enum | `sent`, `logged`, `skipped`, `failed`. | `notification_service.py` |
| `error` | text (≤ 300) | Failure reason. | `notification_service.py` |

### Quality Matrix (View 1 – Product Info)

#### `QualityMatrix/PYPCS_Submissions.csv`

One row per ticket (a "submission"). Key: `submission_id`. Updated with `upsert_rows_to_csv` (replace the row with the same id). Saving a **final** ticket never edits it in place: it creates a new row linked via `previous_id` (see [Relationships](#relationships)).

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `submission_id` | UUID | Ticket id; also the join key to cells, history and change log. | `routers/pypcs.py` |
| `created_at` | ISO timestamp | | `routers/pypcs.py` |
| `updated_at` | ISO timestamp | | `routers/pypcs.py` |
| `submitted_by` | username | Creating/owning account (TI). Mailed when ME review completes. | `routers/pypcs.py` |
| `role` | `TI` or blank | Role scope of the author; blank on old rows. | `routers/pypcs.py` |
| `selected_modules` | `\|`-joined module keys | Modules the ticket covers (canonical spelling). | `routers/pypcs.py` |
| `product_name` | text | Summary of the `product_name` answer. | `routers/pypcs.py` |
| `prodgroup3` | `\|`-joined text | Summary of the `prodgroup3` answer (multiselect). | `routers/pypcs.py` |
| `operation` | `\|`-joined text | Summary of the `operation` answers. | `routers/pypcs.py` |
| `answer_count` | integer (as text) | Number of cells saved. | `routers/pypcs.py` |
| `status` | enum | `draft` / `waiting_me` / `final`. | `routers/pypcs.py` |
| `previous_id` | UUID or blank | The ticket this one revised; blank for non-revisions. In-place saves carry it forward. | `routers/pypcs.py` |
| `me_reviewed_modules` | `\|`-joined module keys | Modules an ME marked reviewed. **Added on first save** (`ME_REVIEWED_FIELD`); absent from older files. | `routers/pypcs.py`, [`me_review.py`](../hackathon-backend/app/services/me_review.py) |
| `me_review_notified_at` | ISO timestamp or blank | When the "ready for final submit" mail was sent; blank until then. **Added on first save** (`ME_NOTIFIED_FIELD`). | `routers/pypcs.py` |

Both `me_*` columns are cleared when a ticket leaves `waiting_me` or is revised, so each `waiting_me` cycle mails TI once. The checked-in `data/` header has only the first 12 columns; the last two appear in the real share once a ticket has been saved by the current code.

#### `QualityMatrix/PYPCS_SubmissionCells.csv`

"Slim" answers: one row per submission × question × module. Key: `(submission_id, question_id, module_key)`. Rewritten as a whole on save; deleting a submission deletes its cells. Header constant: `PYPCS_SUBMISSION_CELL_HEADERS` in `routers/pypcs.py`.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `submission_id` | UUID | FK → `PYPCS_Submissions`. | `routers/pypcs.py` |
| `question_id` | text | FK → `PYPCS_Questions.question_id`. | `routers/pypcs.py` |
| `module_key` | text | Module the answer belongs to. **Blank = submission-wide (legacy) answer.** | `routers/pypcs.py` |
| `role` | `TI` / `ME` | Which role may edit the answer (copied from the question). | `routers/pypcs.py` |
| `answer` | text, `\|`-joined for multiselect | The value. `pdo_owner` and `product_group_email` hold comma-separated email lists (≤ 10 addresses, allowed domains only). | `routers/pypcs.py` |
| `updated_at` | ISO timestamp | | `routers/pypcs.py` |
| `updated_by` | username | | `routers/pypcs.py` |

#### `QualityMatrix/PYPCS_OptionReviews.csv` (on demand)

Append-only decisions on custom "Other" values; **not present in the checked-in `data/`**, created by the first review. Latest row per `(question_id, module_key, value)` (case-insensitive) wins. Headers: `OPTION_REVIEW_HEADERS` in [`option_review_service.py`](../hackathon-backend/app/services/option_review_service.py).

| Column | Type / format | Description |
|--------|---------------|-------------|
| `review_id` | UUID | Row id. |
| `question_id` | text | Question the custom value was typed into (`operation` is special-cased). |
| `module_key` | text | Module scope of the value. |
| `value` | text (≤ 100) | The custom text under review. |
| `decision` | enum | `approved`, `rejected`, `mapped` (also `pending` for rollback rows). |
| `mapped_to` | text | Existing option the value was mapped to (`mapped` only). |
| `operation_description` | text (≤ 200) | Description for a new `Operation_Process_Step` row (`operation` approvals). |
| `decided_by` | username | |
| `decided_at` | ISO timestamp | |
| `note` | text (≤ 500) | Reviewer note; `rolled back: data write failed` on rollback rows. |

Side effects of a decision: *approve* appends the value to the question's `options` (before `Other`) or adds an `Operation_Process_Step.csv` row; *map* rewrites matching cells and submission summary fields and writes a history entry (`option_map`); the change log gets an `option` entity row. `PYPCS_Questions.csv` is edited in place so its BOM, CRLF endings and quoting are preserved.

#### `QualityMatrix/History/PYPCS_SubmissionHistory.csv`

Append-only snapshots of a ticket **before** it was replaced or removed. Key: `history_id`. Written by `append_submission_history` ([`submission_history.py`](../hackathon-backend/app/services/submission_history.py)); module keys inside the JSON are canonicalised. Created on demand.

| Column | Type / format | Description |
|--------|---------------|-------------|
| `history_id` | UUID | |
| `submission_id` | UUID | Ticket the snapshot belongs to (the **old** id for a revision). |
| `action` | text | Written by current code: `revise` (reason `Superseded by <new-id>`, optional ` - <edit reason>`), `delete` (final ticket deleted by an admin), `option_map` (option review mapping). The checked-in file also contains legacy `edit`. |
| `changed_at` | ISO timestamp | |
| `changed_by` | username | |
| `reason` | text | |
| `previous_submission_json` | JSON object | The full submission row before the change. |
| `previous_cells_json` | JSON array | The submission's cell rows before the change. |

### Quality Matrix settings

Catalogue tables under `QualityMatrix/Settings/`. They are edited as files (no CRUD endpoints for modules, questions or the map); option review is the only code path that modifies `PYPCS_Questions.csv` and `Operation_Process_Step.csv`. A past move of these from a database to CSV is recorded in `data/backups/settings_db_cutover_*`.

#### `PYPCS_Modules.csv`

Key: `module_key` (canonical spelling for the whole app). Observed keys: `LCBI`, `HDBI`, `HDMx_AHMT`, `HDMx_Class`, `HDMx_Cfuse`, `HDMx_EQA`, `V8`, `OLB`, `STHI`, `HSX` (10 rows).

| Column | Type / format | Description |
|--------|---------------|-------------|
| `module_id` | integer (as text) | Surrogate id; referenced by `PYPCS_QuestionModuleMap.module_id`. |
| `module_key` | text | Canonical key stored in cells, submissions, View 2/3. |
| `module_label` | text | Display label. |
| `enabled_default` | `Y`/`N` | Selected by default in a new ticket. |
| `allowed_roles` | text | Role scope of the module (observed: `TI`). |
| `sort_order` | integer | Display order. |
| `notes` | text | Free text. |

#### `PYPCS_Questions.csv`

Key: `question_id`. 27 questions observed; ids include `product_name`, `product_group_email`, `product_remark`, `pdo_owner`, `prodgroup3`, `operation`, `tp_name`, `package`, `bare_die_lid`, `foveros`, `segment`, `xvi_tool_type`, `fab_technology`, `lts_ball`, `hdmx_ap_pan`, `ppv_sw_platform`, `fusion_or_apse`, `socket_type`, `thermal_technology`, … Question ids named like View 2 applicability fields (`package`, `bare_die_lid`, `foveros`, `segment`, `xvi_tool_type`, `lts_ball`, `hdmx_ap_pan`) drive [package suggestions](#derived-values-not-stored).

| Column | Type / format | Description |
|--------|---------------|-------------|
| `question_id` | text | Stable id used by cells and View 2 applicability. |
| `source_prefix` | text | Row prefix in the original workbook. <!-- TODO: document purpose --> |
| `header` | text | Original workbook column header. |
| `display_label` | text | Label shown in the UI. |
| `description` | text | Help text. |
| `role` | `TI` / `ME` | Who fills the question (TI at draft time, ME in the review). |
| `field_type` | enum | `text`, `textarea`, `select`, `multiselect`. |
| `required_default` | `Y`/`N` | Default required flag (the map can override per module). |
| `sort_order` | integer | Form order. |
| `options` | `\|`-joined | Select/multiselect options; `Other` allows custom text. |
| `dependency_rule` | text | Passed through to the API by the question normaliser in `pypcs_service.py`. <!-- TODO: document purpose: rule syntax and whether the backend evaluates it --> |
| `notes` | text | |

#### `PYPCS_QuestionModuleMap.csv`

Which questions appear for which module. Key: `(question_id, module_key)`.

| Column | Type / format | Description |
|--------|---------------|-------------|
| `question_id` | text | FK → Questions. |
| `module_id` | integer (as text) | FK → Modules.`module_id`. |
| `module_key` | text | FK → Modules.`module_key` (denormalised). |
| `required` | `Y`/`N` | Required for this module. |
| `visible_default` | `Y`/`N` | Shown by default. |
| `source_rule` | text | Provenance from the import (`0 common`, `0 per module`, `prefix …`). |
| `notes` | text | |

#### `Operation_Process_Step.csv`

Per-module list of valid `operation` values (derived from the ATRMS Operation_Process_Step tracker). Headers are **upper-case**, unlike other settings files. Operation values are digit strings (`\d+`).

| Column | Type / format | Description |
|--------|---------------|-------------|
| `MODULE_KEY` | text | FK → Modules.`module_key`. |
| `OPERATION` | digits | Operation number; the allowed values of the `operation` question for that module. |
| `OPER_SHORT_DESC` | text (≤ 20 for new rows) | Short description. |
| `OPER_LONG_DESC` | text (≤ 200 for new rows) | Long description. |

### View 2 – Action items

#### `View2/PYPCS_ActionItems.csv`

Key: `nbr` (integer, unique). There is **no `owner` column**; attribution is `update_by`, which the API always overwrites with the authenticated username. Headers: `ACTION_ITEM_HEADERS` in [`pypcs_service.py`](../hackathon-backend/app/services/pypcs_service.py). Old files without `event_id` read it as blank. Admin-only delete via `DELETE /pypcs/action-items/{nbr}`.

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `nbr` | integer | Action number; referenced as `action_nbr` by View 3. | `routers/pypcs.py` |
| `event_id` | text (≤ 50, no `\|`) | Optional event reference, immediately after `nbr`. | `routers/pypcs.py` |
| `module` | `\|`-joined module **groups** | Modules the action applies to (`HDMx_*` collapse to `HDMx`). | `routers/pypcs.py` |
| `ar_follow_up` | text | Action/follow-up. <!-- TODO: document purpose --> | `routers/pypcs.py` |
| `actionable_item` | text | The action's title. | `routers/pypcs.py` |
| `reference` | text | Link or reference. | `routers/pypcs.py` |
| `description` | text | | `routers/pypcs.py` |
| `package`, `bare_die_lid`, `foveros`, `segment`, `xvi_tool_type`, `lts_ball`, `hdmx_ap_pan` | `\|`-joined; `All`/`NA`/`Multiple` | Applicability filters; mirror the same-named `question_id`s. | `routers/pypcs.py` |
| `xvi_tool_comment` | text | Comment on the xVI tool type applicability. | `routers/pypcs.py` |
| `update_by` | username | Last editor (see above). | `routers/pypcs.py` |
| `scenario` | text | Blank in all checked-in rows. <!-- TODO: document purpose --> | `routers/pypcs.py` |
| `updated_at` | ISO timestamp | | `routers/pypcs.py` |

Filterable by `f__<column>` query params (see [API_ENDPOINTS.md](API_ENDPOINTS.md#column-filters-f__column)). The API `version` of an item is `record_version` over all 18 header values.

### View 3 – Product action decisions

#### `View3/PYPCS_ProductActionDecisions.csv`

The View 3 matrix (product × module group × action) is **generated** from submissions, cells, modules and action items; only reviewer decisions and identifying labels are stored. Key: `(product_key, module_group, action_nbr)`. Rebuilds preserve decisions and refresh the label columns for active rows; **orphaned** decisions (product or action no longer present) keep their last labels. Rows with no decision data are not written. Checked-in file is header-only (0 rows).

| Column | Type / format | Description | Written by |
|--------|---------------|-------------|------------|
| `product_key` | text | `lower(trim(prodgroup3))\|\|lower(trim(product_name))` (literal `\|\|` separator). | [`product_action_matrix_service.py`](../hackathon-backend/app/services/product_action_matrix_service.py) |
| `module_group` | text | Module group; `HDMx_*` modules group under `HDMx`. | same |
| `action_nbr` | integer (as text) | FK → View 2 `nbr`. | same |
| `status` | enum | `Yes` / `Pending` / `NoGo` / `NA` (see [conventions](#value-conventions)). Final `NoGo` requires ≥ 1 evidence file. | same |
| `decision_state` | enum | `draft` / `final`. Final statuses require a comment; drafts allow an optional comment; a blank draft clears the cell. | same |
| `comment` | text | Reviewer comment. | same |
| `evidence` | `\|`-joined file names | Names of files uploaded to the [evidence folder](#evidence-folder). Part of `DECISION_FIELDS` in code but **missing from the checked-in header**; written once the first row is saved. <!-- TODO: confirm evidence column is written as file names (inferred from `_pipe_values`/`store_evidence_file`) --> | same |
| `updated_by` | username | | same |
| `updated_at` | ISO timestamp | | same |
| `product_name` | text | Label. | same |
| `prodgroup3` | text | Label. | same |
| `event_id` | text | Label copied from the action item. | same |
| `actionable_item` | text | Label copied from the action item. | same |

The migration script's own `DECISION_HEADERS` (see [Migrations](#migrations-and-maintenance)) has the 12 columns without `evidence`.

The CSV **export** of the matrix (`PYPCS_ProductActionMatrix*.csv`, download only, never stored) has the 29 columns of `PRODUCT_ACTION_MATRIX_HEADERS` (product attributes, action fields, `suggested_status`, `suggested_comment`, decision fields).

### TI, PdO and GL-MQR

These three families use the **header-mapped** layer: `schema_config.py` defines for each file the API field keys (`fields`), a header→key map (`original_to_fe`, several variants allowed) and key→header map (`fe_to_original`, the spelling written back). Unknown extra columns survive a rewrite.

#### `TI/ProductBasisInfo_STHI.csv` and `TI/ProductBasisInfo_LCBI.csv`

Product basis info per module. Row identity: `prodgroup3` (case-insensitive linear lookup, `find_by_key`). API: `/product-basis/{module}` (see [API_ENDPOINTS.md](API_ENDPOINTS.md)). The checked-in **STHI** file is a real XLSX (sheet `Sheet1`) that keeps the `.csv` name; the code detects this by content. The **LCBI** file is a UTF-8 CSV with BOM.

| API key | STHI header (real) | LCBI header (real) |
|---------|--------------------|--------------------|
| `product` | `Product (Die code name)` | `Product` |
| `prodgroup3` | `ProdGroup3` | `ProdGroup3` |
| `module` | `Module` | `Module` |
| `nsb` | `NSB? ⏎(Non-Synergy-Build)` *(embedded newline; two other spellings are accepted)* | — |
| `mcp` | `MCP (Multi chip package - products have multiple dies?)` | — |
| `pkg` | `Package` | `Package` |
| `pkg_1` | `Package (1)` | `Package (1)` |
| `prd_seg` | `Product segment` | `Product segment` |
| `xvi_tool_type` | `xVI tool type` | — |
| `fab_tech` | `Fab Technology` | `Fab Technology` |
| `thermal_tech` | `Thermal Technology` | — |
| `sw_platform` | `SW platform` | — |
| `lts_ball` | `LTS ball` | — |
| `fusion_or_apse` | `Fusion or Apse` | — |
| `socket_type` | `Socket Type` | — |

`product`, `prodgroup3`, `module` are required on write; other keys may be blank. UI labels come from `FIELD_LABELS`.

#### `PdO/ProductSolutionMatrix_STHI.csv` and `PdO/ProductSolutionMatrix_LCBI.csv`

Product × solution status pairs per module. API: `/pdsolutions/{module}` only — there is no CRUD for solution rows via this config.

| Column | API key | Description |
|--------|---------|-------------|
| `PdID` | `pdid` | Product id. <!-- TODO: document which file/column PdID refers to (no FK is enforced) --> |
| `SolutionID` | `solutionid` | FK → `GL-MQR/Solution.csv` `ID` (not enforced). |
| `Status` | `status` | Free text; observed `N/A`, `N-reviewed`, `On hold`. |
| `Note` | `note` | Free text. |

#### `GL-MQR/Solution.csv`

Solution catalogue. Key: `ID` (auto-incremented in `create_solution`). `key_summary` and `excursion_related` are optional; every other field is required.

| Column (real header) | API key | Description |
|----------------------|---------|-------------|
| `ID` | `id` | Integer id (as text). |
| `Module` | `module` | Module the solution belongs to. |
| `Solution` | `solution` | Solution name. |
| `Key Summary` | `key_summary` | Summary (optional). |
| `Excursion Releated` | `excursion_related` | Sic — typo kept as the written header; `Excursion Related` is also accepted on read. |

### XRB and unused files

| File | Status |
|------|--------|
| `XRB.csv` (in `DATA_DIR` root) | Optional large export of excursion cases. **Not in the repo's `data/`.** Read only by the chat snapshot ([`chat_context.py`](../hackathon-backend/app/services/chat_context.py), summarised on a background thread) and chat retrieval. Columns the snapshot code reads: `excursion_id`, `excursion_title`, `excursion_status`, `excursion_type`, `module_detected`, `create_date`; the chat system prompt additionally lists `problem_owner_name`, `responsible_func_area`, `root_cause_fix_summary`, `problem_desc` (personal names possible — treat as sensitive). Read with `utf-8`/`errors=replace`. <!-- TODO: document the full XRB export schema --> |
| `PYPCS_logic.xlsx`, `PYPCS_logic_rev2.xlsx` (root) | Reference workbooks; no code in `app/` reads them. <!-- TODO: document purpose --> |
| `QualityMatrix/Source/Test Quality Product Matrix_Curent.xlsx` | Source workbook of the original import; not read by `app/`. <!-- TODO: document purpose --> |
| `Role.csv`, `User.csv` | Referenced as unused in the backend AGENTS file; absent from checked-in `data/`. |

### Evidence folder

Uploaded View 3 evidence (final `NoGo` requires at least one file) is stored **outside** `DATA_DIR` by `store_evidence_file` in `product_action_matrix_service.py` via `POST /pypcs/product-action-matrix/evidence`.

```text
EVIDENCE_DIR/                         env QUALITY_MATRIX_EVIDENCE_DIR (default: team network share)
└── <product_name>/                   product name with  < > : " / \ | ? *  and control chars replaced by "_",
    │                                 trimmed of spaces/dots; falls back to product_key, then "product"
    ├── <file name>                   same sanitising; the file is never overwritten
    └── <file name> (2).<ext>         a name clash gets " (2)", " (3)", … appended
```

The folder is created on first upload. `MAX_EVIDENCE_FILES = 20` is defined in the service. <!-- TODO: confirm where the 20-file limit is enforced (only the constant was found in app/services) -->  The `evidence` column of the decisions file stores the file names.

## Relationships

```text
Modules (module_key, module_id)
   ▲        ▲                          Questions (question_id) ◀──────────┐
   │        └──── QuestionModuleMap (question_id, module_id, module_key)  │
   │                                                                      │
   │   Operation_Process_Step (MODULE_KEY, OPERATION)                     │
   │                                                                      │
Submissions (submission_id) ──1:N── SubmissionCells (submission_id, question_id, module_key)
   │  │  │
   │  │  └─ previous_id ──▶ Submissions.submission_id          (revision chain)
   │  ├──── SubmissionHistory.submission_id  (1:N snapshots)
   │  └──── ChangeLog.entity_id (entity_type=product_info) / MailLog.submission_id
   │
   │ product_key = lower(trim(prodgroup3)) || lower(trim(product_name))
   ▼
ProductActionDecisions (product_key, module_group, action_nbr)
                                           └── action_nbr ──▶ View2 ActionItems.nbr
Cells(question_id = pdo_owner).answer emails ──▶ Users.email   (ME / Quality Rep scope)
Cells.updated_by, Submissions.submitted_by, ActionItems.update_by, Decisions.updated_by ──▶ Users.username
PdO ProductSolutionMatrix.SolutionID ──▶ GL-MQR Solution.ID
```

| From | To | Rule |
|------|----|------|
| `SubmissionCells.submission_id` | `Submissions.submission_id` | N:1. Deleting a submission removes its cells; the cells' rows are re-written on every matrix save. |
| `SubmissionHistory.submission_id` | `Submissions.submission_id` | N:1; a history row for a deleted ticket outlives it (snapshot JSON keeps the data). |
| `Submissions.previous_id` | `Submissions.submission_id` | The ticket this one revised. `superseded_by` is **derived** (the submission whose `previous_id` equals this id, first match in list order), not stored. Chain: original (`final`) ← revision ← revision … |
| `SubmissionCells.question_id` | `Questions.question_id` | Not enforced; orphans are tolerated. |
| `SubmissionCells.module_key`, `Submissions.selected_modules` | `Modules.module_key` | Canonical spelling; non-canonical spellings are repaired by [`normalize_module_keys.py`](#migrations-and-maintenance) and normalised on read by `canonical_module_key`. |
| `QuestionModuleMap.(question_id, module_id)` | `Questions`, `Modules` | Defines which questions a module shows and whether they are required. |
| `Operation_Process_Step.MODULE_KEY` | `Modules.module_key` | Valid `operation` values per module. |
| `Decisions.product_key` | derived from `Submissions` (`prodgroup3`, `product_name`) | `lower(trim(prodgroup3))\|\|lower(trim(product_name))`; renaming a product orphans its decisions (labels are kept). |
| `Decisions.action_nbr` | `ActionItems.nbr` | Action deleted → decision becomes orphaned but kept. |
| `Decisions.module_group` | `ActionItems.module`, `Modules.module_key` | `HDMx_*` keys group under `HDMx`. |
| `Cells(pdo_owner).answer` | `Users.email` | Email match (case-insensitive) defines ME/Quality Rep edit scope per module, in Product Info and View 3 — not ticket status. |
| `*.updated_by` / `submitted_by` / `update_by` / `changed_by` / `decided_by` | `Users.username` | Plain text; not enforced, survives account removal. |
| `ChangeLog.entity_id` | depends on `entity_type` | `product_info` → `submission_id`; `action_item` → `nbr`; `user` → username; `matrix_decision`/`option` → composite or value keys. <!-- TODO: confirm exact entity_id format for matrix_decision and option --> |
| `PdO.SolutionID` | `GL-MQR/Solution.ID` | Not enforced. |

No referential integrity is enforced anywhere; consistency is maintained by the write paths and the maintenance scripts.

## Derived values (not stored)

| Value | Computed from | Where |
|-------|---------------|-------|
| `version` / `expected_version` | `sha256` of normalised row fields (action item: all 18 headers; submission: per-scope `selected_modules`, status, cells JSON) | `record_version`, `routers/pypcs.py` |
| `superseded_by` | submission whose `previous_id` = this id (first match in list order) | `routers/pypcs.py` (list + detail) |
| `me_review` (`total`, `reviewed_count`, `pending`, `complete`; detail adds per-module `owners`) | `selected_modules` ∩ modules having a `pdo_owner` cell, minus `me_reviewed_modules` | [`me_review.py`](../hackathon-backend/app/services/me_review.py), `OwnerIndex` |
| `can_me_review`, `me_review_modules` | account email vs `pdo_owner` cells | `routers/pypcs.py`, `permissions.py` |
| View 3 rows / `module_group` / `review_status` (`needs_review`, `draft`, `reviewed`) | submissions × cells × action items × decisions | `product_action_matrix_service.py` |
| `completion` (per row) and tab `overall` | `(Yes + NoGo) / (applicable actions − NA)`; blank cells count as `Pending` | same |
| `suggested_status` / `suggested_comment` (package suggestions) | action `package` vs product `package`: `Y` on match, `NA` on non-match; blank/`All`/only-`NA` action packages or a blank product package give no suggestion | same |
| Chat snapshot / retrieval text | modules, solutions, PdO, View 2, submissions, XRB, View 3 | `chat_context.py`, `chat_retrieval.py` (cached by file mtime) |

## Migrations and maintenance

There are no schema migrations: a column is added by the code that first writes it (`write_rows_to_csv` merges headers; existing columns and unknown extras are kept). Two scripts under [`hackathon-backend/scripts/`](../hackathon-backend/scripts) handle data-level changes. Both default to **preview**; stop the backend before `--apply`. Run from `hackathon-backend` (Windows venv paths as in the project README):

| Script | Purpose | Preview | Apply |
|--------|---------|---------|-------|
| [`migrate_data_layout.py`](../hackathon-backend/scripts/migrate_data_layout.py) | Move legacy root-level files into the folder layout (`MOVE_MAP`), convert legacy `PYPCS_SubmissionAnswers.csv`/old cells to the 7-column cell file, convert legacy `PYPCS_ProductActionMatrix.csv` to the decisions file. Copies sources to a backup folder (default `<DATA_DIR>/_migration_backup_<UTC stamp>`, or `--backup-dir`), writes and byte-verifies targets, then deletes the legacy sources. Refuses if a target already exists next to its legacy source. | `.\.venv\Scripts\python.exe scripts\migrate_data_layout.py --data-dir "<data-dir>"` | add `--apply` |
| [`normalize_module_keys.py`](../hackathon-backend/scripts/normalize_module_keys.py) | Rewrite module keys in submissions, cells, map, operation steps, questions, View 2 and View 3 to the canonical spelling from `PYPCS_Modules.csv`. Keeps each file's delimiter, BOM and line endings. Backs up to `<DATA_DIR>/backups/module_keys_<UTC stamp>/`. Extra flags: `--inventory` (list distinct spellings and counts), `--strict` (non-zero exit on cell-key collisions). | `.\.venv\Scripts\python.exe scripts\normalize_module_keys.py --data-dir "<data-dir>"` | add `--apply` |

Backup advice:

- The files are the only copy of the data. Copy `DATA_DIR` (at least `Auth/`, `QualityMatrix/`, `View2/`, `View3/`) before any manual edit, import or script run; do it with the backend stopped or at least idle.
- Prefer editing through the app. If you edit a CSV by hand, keep UTF-8 (BOM is fine), do not reorder or rename headers, avoid cells starting with `=`, `+`, `@` (spreadsheet formula injection), and close Excel before the app writes (an open file causes 503 `busy`).
- The app rewrites whole files atomically; never keep two backend processes pointed at the same `DATA_DIR` (locks are in-process).

### Adding or renaming a field in the header-mapped files (TI / PdO / GL-MQR)

In [`app/schema_config.py`](../hackathon-backend/app/schema_config.py), all four must change together or `field_schema()` and read/write will drop or mislabel the column:

1. `fields` (API keys) in the module/solution entry;
2. `original_to_fe` (CSV header → key; add every header spelling you must tolerate);
3. `fe_to_original` (key → header written back);
4. `FIELD_LABELS` (UI label).

Existing files keep unknown extra columns, so no data migration is needed for an added optional field.

### Adding a column to a PYPCS file

Add it to the header constant of the owning module (e.g. `ACTION_ITEM_HEADERS`, `PRODUCT_ACTION_DECISION_HEADERS`/`DECISION_FIELDS`, `PYPCS_SUBMISSION_CELL_HEADERS`, the `submission_headers` lists in `routers/pypcs.py`) and to the normalising/serialising code and the migration script constants if they duplicate it. Old files read the new column as blank.

## Test and seed data

- Backend tests copy the relevant folders of `hackathon-backend/data/` into a pytest temp directory and monkeypatch `DATA_DIR` (and the modules that cached it) — they never write the real data files.
- `.ai/e2e/seed_me_review.py` is a local throwaway used for manual ME-review checks; it is not part of the product or the test suite.
- No other seed script exists; the checked-in `data/` is the reference dataset (it contains real-looking accounts and addresses — do not copy rows into documents).

