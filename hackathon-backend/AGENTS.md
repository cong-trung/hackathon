# AGENTS.md

- always enable caveman

## Project

FastAPI backend ("Quality Matrix Multi-Module API") that serves/edits product data for two
modules, STHI and LCBI, backed directly by CSV/XLSX files grouped under [data/](data) — no database.
Code lives under the [app/](app) package; root [main.py](main.py) is only a thin
`from app.main import app` shim kept so `uvicorn main:app` keeps working.

## Run

```bash
source .venv/bin/activate
uvicorn main:app --reload
```

## Quality gate

Run from `hackathon-backend` before reporting a change done or committing:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:warnings 2>&1 | Select-Object -Last 20
```

- Tests live in `tests/` and copy `data/` into a temp dir; they never write the real data files.
- Known baseline (2026-12-04): 14 tests in `tests/test_option_review.py` and
  `tests/test_lazy_tabs_api.py` fail with `dict contains fields not in fieldnames: 'previous_id'`
  (their CSV fixtures predate the `previous_id` column). Report these as pre-existing, never as passes;
  any other failure is new.
- There is no lint config; `python -m py_compile <changed files>` is the minimum syntax check.

## Architecture

- [app/config.py](app/config.py) — env loading (`.env.production`), `DATA_DIR`, `ALLOWED_ORIGINS`.
- [app/schema_config.py](app/schema_config.py) — `MODULE_CONFIG["STHI"|"LCBI"]`, `SOLUTION_CONFIG`,
  `MODULE_SOLUTION_CONFIG`, `FIELD_LABELS`, `get_module_config()`, `get_module_solution_config()`,
  `field_schema()`. Each module entry maps a data file to its `fields` (frontend/API keys),
  `original_to_fe` (CSV header -> API key), and `fe_to_original` (reverse). CSV headers are messy
  real-world strings (typos, embedded newlines, e.g. `"NSB? \n(Non-Synergy-Build)"`,
  `"Excursion Releated"`) — `original_to_fe` maps multiple header variants to the same key to
  tolerate that.
- To add/rename a field: update `fields`, both header maps, and `FIELD_LABELS` together — all
  four must stay in sync or `field_schema()`/read/write will drop or mislabel the column.
- [app/io/csv_excel.py](app/io/csv_excel.py) — `read_data`/`write_data` auto-detect file format via
  `is_excel_file()` (checks if the file is a real zip/xlsx, not by extension) and dispatch to the
  CSV or `openpyxl` codepath accordingly — current `data/*.csv` files are true CSV, so the excel
  path is currently unused but must keep working if a file is swapped for a real `.xlsx`. Also
  holds `find_by_key()` (case-insensitive, linear scan — fine at this data size, no indexing).
- [app/io/generic_csv.py](app/io/generic_csv.py) — schema-less CSV helpers (`read_generic_csv`,
  `append_rows_to_csv`, etc.) used by the PYPCS subsystem, plus `split_options`/`safe_int`/
  `yn_to_bool`.
- [app/services/pypcs_service.py](app/services/pypcs_service.py) — PYPCS CSV filenames, row
  normalization, and `build_pypcs_visible_questions()`.
- `data/View2/PYPCS_ActionItems.csv` (View 2) uses `nbr` as its key; applicability fields mirror
  PYPCS_Questions `question_id`s and are `|`-joined, with `All`/`NA`/`Multiple` semantics.
  Action items support add/edit only through the `/pypcs/action-items` endpoints; delete is admin-only via `DELETE /pypcs/action-items/{nbr}`.
  There is no `owner` column: attribution is `update_by`, which the API always overwrites with the
  authenticated username on create/update.
- View 2/View 3 page endpoints accept DataTable column filters as `f__<column>=<value>` query
  params (`|` joins multi-values): action items support text (contains) and list-membership columns
  plus `f__updated_at` (`preset:30d`, `YYYY-MM-DD`, `A..B`, `from:`/`to:`); the matrix supports
  text attributes, `f__module_group`, `f__completion` (`<100`, `=100`, ...) and `f__action-<nbr>`
  status filters (blank cells read as `Pending`; only rows where the action applies). Unknown
  columns or invalid values return 422; filters apply only with `view=page`.
- [app/services/chat_service.py](app/services/chat_service.py) — `get_nyra_client()` and the
  `CHAT_SYSTEM_PROMPT` (project context + brevity/grounding rules) for the AI chat endpoints.
- [app/services/chat_router.py](app/services/chat_router.py) — deterministic intent router for chat (no LLM): named intents, `mutation_redirect` / `out_of_scope` boundary replies with zero NYRA calls, 1-round loop breaker; [app/services/chat_analytics.py](app/services/chat_analytics.py) — read-only analytics (Product 360, submissions/action items/solutions/View 3 queries, my ME-review queue) returning exact `COMPUTED RESULTS`, deterministic citations and follow-ups; [app/services/chat_telemetry.py](app/services/chat_telemetry.py) — JSONL per-turn telemetry (OS temp dir by default, `QUALITY_MATRIX_CHAT_TELEMETRY_FILE` overrides) with a `python -m app.services.chat_telemetry` summary.
- [app/services/chat_context.py](app/services/chat_context.py) — compact data snapshot
  (modules, solutions, PdO, View 2, submissions with active/superseded counts, View 3 status counts, XRB) injected into the chat system prompt;
  the light snapshot rebuilds when a tracked CSV's `(mtime_ns, size)` fingerprint changes, and
  XRB is summarized on a background thread from `<DATA_DIR>/XRB.csv` (1 h TTL, latest 5 by `create_date`) because the
  export is large. Frontend chat UI uses `@ant-design/x`.
- [app/services/chat_bm25.py](app/services/chat_bm25.py) — BM25F ranking (Lucene non-negative IDF, per-section field weights) and query-time bilingual synonym expansion; [app/services/chat_retrieval.py](app/services/chat_retrieval.py) — BM25 retrieval over submissions + cells, View 2, solutions, PdO, Product Basis, questions, View 3 and XRB, cached by `(mtime_ns, size)`; record cards carry `[source: file | id: id]`, superseded tickets are down-ranked/`[SUPERSEDED]` unless history is asked, sticky entities from the router are injected, and `retrieve_relevant_data` returns a `RetrievalBundle` (text + citations); `get_relevant_data` stays the string API; [app/routers/chat.py](app/routers/chat.py) merges analytics + retrieval citations.
- [app/routers/](app/routers) — one FastAPI `APIRouter` per feature area (`health`,
  `auth`, `product_basis`, `solutions`, `pdsolutions`, `pypcs`, `chat`), wired up in
  [app/main.py](app/main.py).
- [app/auth.py](app/auth.py) and [app/routers/auth.py](app/routers/auth.py) — local account
  validation, scrypt password hashes, signed bearer tokens, admin approval, and audit logging.
- Row identity: product-basis rows are keyed by `prodgroup3`, solutions by `id` (auto-incremented
  in `create_solution`).
- `MODULE_SOLUTION_CONFIG` (`ProductSolutionMatrix_{STHI,LCBI}.csv`) backs `/pdsolutions/{module}`
  only (status/note per product-solution pair) — there's no CRUD for solution rows themselves via
  this config. `data/Role.csv`, `data/User.csv`, `data/XRB.csv` also exist but aren't read
  anywhere in `app/` — don't assume they're wired up.

## Conventions

- `DATA_DIR` (env `QUALITY_MATRIX_DATA_DIR`, default `data`) and `ALLOWED_ORIGINS` (env, comma
  separated, default covers Vite `:5173` and CRA `:3000`) configure storage and CORS.
- `QUALITY_MATRIX_AUTH_SECRET` signs tokens; when unset, a random per-process secret is generated
  and a warning is logged, so tokens reset on restart; configured secrets must be at least 32
  characters. `QUALITY_MATRIX_TRUSTED_PROXIES` is a comma-separated IP list, defaulting to
  `127.0.0.1,::1`. `QUALITY_MATRIX_TOKEN_TTL_HOURS` defaults
  to 12. `QUALITY_MATRIX_ADMIN_USERNAME` and `QUALITY_MATRIX_ADMIN_PASSWORD` bootstrap an active
  admin on startup when no active admin exists.
- The app refuses to import if any legacy data file remains directly in `DATA_DIR`; migrate the
  files before starting the backend.
- GET endpoints remain open; every data mutation requires an active local account. Account requests
  remain pending until an admin approves them. Only admins may edit or delete final PYPCS
  submissions.
- Wrap every read-modify-write in `locked_files(...)` for all touched files; writes use atomic replace.
- Keep a single uvicorn worker; editable flows accept optional `expected_version` and return 409 `{"code": "conflict"}`.

## PYPCS Views

- Module keys are canonicalized to the exact spelling in
  `QualityMatrix/Settings/PYPCS_Modules.csv`; do not uppercase them for storage or API output.
  Preview and then apply local data normalization from `hackathon-backend`:

  ```powershell
  .\.venv\Scripts\python.exe scripts\normalize_module_keys.py --data-dir "<data-dir>"
  .\.venv\Scripts\python.exe scripts\normalize_module_keys.py --data-dir "<data-dir>" --apply
  ```

- View 2 `data/View2/PYPCS_ActionItems.csv` has an optional `event_id` column immediately after `nbr`.
  It is trimmed, limited to 50 characters, and cannot contain `|`; old files read it as blank.
- View 1 matrix `operation` cell answers are validated per module and stored as trimmed,
  de-duplicated `|`-joined values. `Other` uses the existing custom-text convention.
- `multiselect` questions store canonical option-order values joined by `|`; `Other` custom text follows options in submitted order.
- View 3 builds one API row per product/module-group. Its decisions-only file is
  `data/View3/PYPCS_ProductActionDecisions.csv` and retains labels for orphaned decisions.
  Product keys are `lower(trim(prodgroup3))||lower(trim(product_name))`; HDMx modules group
  under `HDMx`. Package suggestions set `Y` for a match and `NA` for a non-match; empty,
  `All`, or only-`NA` action packages and blank product packages produce no suggestion.
- View 3 rows expose `decision_state` (`draft`/`final`); legacy nonblank decisions default to `final`,
  and rebuilds preserve it while export includes it. PUT `mode` defaults to `final`; final statuses require comments, drafts allow optional comments, and blank draft cells clear.
- View 3 review statuses are `Yes`, `Pending`, `NoGo`, and `NA` (legacy `Y`/`N`/`N-Reviewed` values map on read;
  cells with no saved decision read and export as `Pending`; the UI has no separate not-reviewed option);
  final `NoGo` requires at least one evidence file, uploaded via `POST /pypcs/product-action-matrix/evidence` and stored
  under `QUALITY_MATRIX_EVIDENCE_DIR` (env; defaults to the TE Quality share) in one folder per product. Page responses add
  per-row `completion` and tab-level `overall` rates = (Yes + No Go) / (applicable actions - NA).
- Final PYPCS submissions are immutable. Saving a final ticket again creates a linked revision: a new
  `submission_id`, cells carried from the old ticket, and `previous_id` = the old ticket id (the token to
  follow the chain); TI and admin may create revisions (deleting a final ticket stays admin-only). The original row stays `final` and gains a history
  entry (`action=revise`, reason `Superseded by <new-id>`); the change log records `previous_id` on the new
  ticket; the save response returns `{"message": "revised", "submission_id": <new>, "previous_id": <old>}`.
  List and detail payloads expose `previous_id` plus derived `superseded_by`. Resaving a final ticket sends
  no notification mail; a revision later finalized through draft->final notifies once, like any draft->final save.
- Submit flow: TI saves draft -> `waiting_me` (TI required cells; each PdO owner is mailed once) -> MEs
  fill ME cells and mark their modules done via `POST /pypcs/submissions/{id}/me-review`
  (`{"reviewed": true|false, "modules": [...]?}`; owning ME or admin only, waiting_me only, required ME
  cells of those modules must be filled) -> when every module with a PdO owner is reviewed, the TI
  `submitted_by` account is mailed "ready for final submit" (admins if TI has no email) -> TI/admin
  submits final. Final is not blocked by pending reviews; the UI only warns.
  Reviewed modules are stored pipe-joined in the submission `me_reviewed_modules` column; saves keep a
  module's review while it stays selected with the same PdO owners, and revisions start blank.
  Reviews and the TI mail marker (`me_review_notified_at`) carry over only between waiting_me saves;
  leaving waiting_me or a revision resets both, so each waiting_me cycle mails TI once. List and
  detail payloads expose `me_review` (`total`, `reviewed_count`, `pending`, `complete`; detail adds
  per-module `owners`) and permissions `can_me_review` / `me_review_modules`.
- TP name / timeline rules live in `app/services/pypcs_service.py`: `tp_name` accepts letters,
  digits, and `%` only in every module, and the 7-character minimum applies to `HDMx_Class`
  only; `implementation_stage` is a select (`ES|QS|PRQ|HVM`) and `expected_completion_date` is
  a `date` field (calendar picker, stored as `mm/dd/yyyy`). Both are general info (`GENERAL_INFO_QUESTION_IDS`), exposed as
  `is_general_info` on questions and resolved as `general_info` on `GET /pypcs/submissions/{id}`.
  Owner-scoped saves validate only the modules the owner owns.
- `app/services/due_reminder_service.py` sends the daily expected-completion-date reminder
  (`timeline_due`, 7-day window, deduped per UTC date in `Auth/MailLog.csv`); triggered by the
  startup loop in `app/main.py`, `POST /admin/reminders/due/run`, or the module CLI.
- ME edit scope (Product Info and View 3) is by account email matching the module `pdo_owner` cell,
  not by ticket status; an ME whose email is not in any owner cell is read-only everywhere.
- Roles: `admin`, `ti`, `quality_rep` (label "Quality Rep"), `me`, `viewer`. `quality_rep` shares the
  ME owner scope (`OWNER_SCOPED_ROLES` in `app/auth.py`: ME-role cells, View 3 rows, ME review; no
  create, delete, or status change) and may also add/edit View 2 action items
  (`require_action_item_editor`). ME and Quality Rep accounts need an email before approval or assignment.

## Data Layout and Migration

- Local accounts and mutation audit rows are stored in `data/Auth/Users.csv` and
  `data/Auth/AuditLog.csv`; both are created on demand and updated under `locked_files(...)` with
  atomic replacement. Never expose `password_hash` in API responses.
- Quality Matrix submissions and slim cells live under `data/QualityMatrix/`; modules,
  questions, question/module mappings, and operation steps live under `data/QualityMatrix/Settings/`.
  Submission rows carry an optional `previous_id` column (blank for non-revisions) linking a revision to
  the ticket it superseded; in-place saves carry it forward.
- Cells have exactly `submission_id, question_id, module_key, role, answer, updated_at,
  updated_by`. Blank `module_key` marks a submission-wide legacy answer. Matrix saves preserve
  these rows; deleting a submission removes them.
- View 2 action items live at `data/View2/PYPCS_ActionItems.csv`.
- View 3 decisions live at `data/View3/PYPCS_ProductActionDecisions.csv`; only decisions and
  identifying labels are stored. Active labels refresh during rebuilds; orphan labels persist.
- TI files live under `data/TI/`, PdO files under `data/PdO/`, and the solution catalog under
  `data/GL-MQR/`. Their APIs remain enabled when the corresponding UI tabs are hidden.
- Stop the backend before migration. From `hackathon-backend`, preview and then apply with an
  explicit data directory; apply backs up and verifies files before removing root-level sources:

  ```powershell
  .\.venv\Scripts\python.exe scripts\migrate_data_layout.py --data-dir "<data-dir>"
  .\.venv\Scripts\python.exe scripts\migrate_data_layout.py --data-dir "<data-dir>" --apply
  ```
