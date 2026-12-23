# CSV Storage, Locking, and Concurrency

## Abstract

There is no database. CSV (or occasionally XLSX) files under `QUALITY_MATRIX_DATA_DIR` are the
source of truth. Every mutation must run inside `locked_files(...)` with atomic replacement, and
editable flows accept `expected_version` and return `409 {"code": "conflict"}` on stale writes.

## 1. Purpose & Scope

- In scope: file layout, read/write helpers, locking, conflict handling, migration.
- Out of scope: field-by-field schemas, which live in `docs/archive/DATA_MODEL.md`.

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Config | `hackathon-backend/app/config.py` |
| Typed IO | `hackathon-backend/app/io/csv_excel.py` |
| Generic IO | `hackathon-backend/app/io/generic_csv.py` |
| Locking | `locked_files(...)` helper in `hackathon-backend/app/io/` |
| Schema maps | `hackathon-backend/app/schema_config.py` |
| Migration | `hackathon-backend/scripts/migrate_data_layout.py` |
| Module-key normalization | `hackathon-backend/scripts/normalize_module_keys.py` |

## 3. Method & Data Flow

Layout by owning tab:

| Area | Files |
| --- | --- |
| Auth | `Auth/Users.csv`, `Auth/AuditLog.csv`, plus `ChangeLog.csv`, `MailLog.csv` |
| Quality Matrix | `QualityMatrix/PYPCS_Submissions.csv`, `PYPCS_SubmissionCells.csv`, `History/`, `Settings/` |
| View 2 | `View2/PYPCS_ActionItems.csv` |
| View 3 | `View3/PYPCS_ProductActionDecisions.csv` |
| Hidden tabs | `TI/`, `PdO/`, `GL-MQR/`, plus `XRB.csv` |

Reads detect real XLSX by content (`is_excel_file()`), not extension. Writes build the full file
and replace atomically. The app refuses to start if legacy files remain directly in the data
root; run the migration script first.

## 4. Procedure (Ordered Steps to Change This)

1. Add or rename a column in the service and every writer/reader.
2. If it is a product-basis field, update `fields`, `original_to_fe`, `fe_to_original`, and
   `FIELD_LABELS` together, or data is dropped or mislabelled.
3. Wrap the whole read-modify-write in `locked_files` for every touched file.
4. Accept `expected_version`; return 409 on mismatch instead of overwriting.
5. Add migration or backfill logic if existing rows need the column.
6. Update this doc and the owning tab doc.

## 5. Verification & Quality Gate

- Backend pytest uses a temp copy of `data/`; confirm it never writes the real directory.
- Two concurrent saves produce one success and one 409, not data loss.
- `python -m py_compile` on changed files.

## 6. Known Limitations & Failure Modes

- Single uvicorn worker is required; multiple workers break in-process locking.
- CSV rewrite loses manual formatting; back up the share before bulk edits.
- Docker mounts the team share at `/app/data`; never set a UNC path inside the container.
- CIFS mount options are fixed at volume creation; recreate the volume after credential changes.

## 7. References

- [Data model (archived)](archive/DATA_MODEL.md)
- [Root README](../README.md)
- [PYPCS workflow](10-pypcs-workflow-and-revisions.md)


