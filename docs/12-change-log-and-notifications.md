# Change Log, History, and Notifications

## Abstract

Three audit surfaces exist: the mutation change log, per-submission history, and outbound mail.
Mail never uses a personal mailbox; it goes through the configured SMTP relay or a log
transport. Admin BCC addresses are added server-side and are invisible to the submitter.

## 1. Purpose & Scope

- In scope: change-log endpoints, submission history rows, and PdO notification rules.
- Out of scope: SMTP relay configuration for IT; see [../MAIL_SETUP_FOR_IT.md](MAIL_SETUP_FOR_IT.md).

## 2. Entry Points & Code Map

| Layer | Path |
| --- | --- |
| Change log | `hackathon-backend/app/services/change_log.py` |
| Watch rules | `hackathon-backend/app/services/change_watch.py` |
| History | `hackathon-backend/app/services/submission_history.py` |
| Notifications | `hackathon-backend/app/services/notification_service.py` |
| Due reminders | `hackathon-backend/app/services/due_reminder_service.py` |
| Admin endpoints | `hackathon-backend/app/routers/admin.py` |
| Data | `Auth/AuditLog.csv`, `Auth/ChangeLog.csv`, `Auth/ChangeWatches.csv`, `Auth/MailLog.csv`, `QualityMatrix/History/` |
| UI | `hackathon-frontend/src/client/features/auth/pages/ActivityTab.jsx`, `DashboardTab.jsx`, `WatchesTab.jsx`, `components/EntityHistorySheet.jsx` |

## 3. Method & Data Flow

- Every mutation appends a change-log row; `GET /admin/changes` lists it, `/stats` aggregates,
  and `/export.csv` downloads it.
- Entity history: `GET /admin/changes/entity` replays one entity's rows into per-version snapshots
  (versions grouped by `request_id`) and can diff two versions with `compare_from`/`compare_to`.
- Feeds: `GET /admin/changes/feed.rss` (RSS 2.0) and `/admin/changes/feed.json` (JSON Feed 1.1)
  group rows by `request_id` and accept the same filters as `/admin/changes`.
- Watch rules (`Auth/ChangeWatches.csv`) are evaluated inside `record_changes` after the audit rows
  are appended. A rule matches when every non-empty criterion (`entity_type`, `entity_id`,
  `username`) matches the event; one email is sent per matching rule per event, `last_notified_at`
  is updated, and `MailLog.csv` records `event=change_watch`.
- Submission saves append history rows; revisions add `action=revise` with reason
  `Superseded by <new-id>`.
- Final submit sends one group email to all PdO owners and product-group addresses, not one per
  recipient. From is always the configured sender; submitter email becomes Reply-To. The ICMPCS
  working group (`vnat.ted.icm.pcs.wg@intel.com`) is always Cc'd: it is fixed like the admin Bcc,
  so the mail review cannot edit it away and an empty `QUALITY_MATRIX_MAIL_CC` cannot drop it.
- TI submit (waiting_me) sends one email per PdO owner: To is the owner, Cc is the TI submitter,
  Bcc is the admin list (active admins plus `QUALITY_MATRIX_MAIL_ADMIN_BCC`).
- Daily expected-completion-date reminder: `due_reminder_service.run_daily_due_reminders(today)`
  finds active (non-superseded) submissions whose `expected_completion_date` is 0..7 days away
  (`QUALITY_MATRIX_DUE_REMINDER_DAYS`, statuses `QUALITY_MATRIX_DUE_REMINDER_STATUSES`), and
  sends one mail per ticket per UTC day to PdO owners + product group email + the TI submitter,
  Bcc'ing the admin list. Daily dedupe reads `Auth/MailLog.csv` (`event=timeline_due`, failed
  attempts retry). Triggered by an hourly startup loop in `app/main.py`
  (`QUALITY_MATRIX_DUE_REMINDER_ENABLED`, `QUALITY_MATRIX_DUE_REMINDER_CHECK_INTERVAL_SECONDS`),
  the admin-only `POST /admin/reminders/due/run?dry_run=&as_of=YYYY-MM-DD` endpoint, and the CLI
  `python -m app.services.due_reminder_service --date YYYY-MM-DD`.
- `QUALITY_MATRIX_MAIL_TRANSPORT` is `smtp` or `log` only. Unset defaults to `smtp` when a host
  is configured, else `log`. `QUALITY_MATRIX_MAIL_ENABLED=false` forces `log`.
- `QUALITY_MATRIX_MAIL_BCC` and `QUALITY_MATRIX_MAIL_ADMIN_BCC` (hardcoded default
  `cong.trung.nguyen@intel.com,hoang.viet.dang@intel.com`) are added on every submission mail;
  addresses outside `QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS` are dropped with a warning. The fixed
  `ALWAYS_ADMIN_BCC` pair (`cong.trung.nguyen@intel.com`, `hoang.viet.dang@intel.com`) rides Bcc
  on every outbound mail — submission, timeline reminder, account request and change watch —
  even when `QUALITY_MATRIX_MAIL_ADMIN_BCC` is overridden or empty.

## 4. Procedure (Ordered Steps to Change This)

1. Change the notification service rule, not the router.
2. Keep mail sends off the request path where possible (background task or safe try/except).
3. Log attempts so failures are diagnosable in `MailLog.csv` and stderr.
4. Update the mail preview endpoint if the payload shown to users changes.
5. Update this doc and any affected tab doc.

## 5. Verification & Quality Gate

- `python -m app.services.notification_service --test-to you@intel.com` exits 0 when sent.
- With `MAIL_TRANSPORT=log`, final submit writes a WARNING and no mail leaves the host.
- Admin Activity tab shows the new change-log rows.
- A watch rule matching a recorded change sends one email and appends a `change_watch` row to
  `MailLog.csv`; `tests/test_change_watch_and_feed.py` covers watch CRUD, matching, history, feeds.

## 6. Known Limitations & Failure Modes

- Final submit returns 422 `field: "product_group_email"` when the group email is empty; drafts
  still save.
- Domain allow-list matches exact domains for delivery even though validation accepts subdomains.
- A startup WARNING `Mail transport is 'log'` means no SMTP host is configured.
- Never route notifications through a personal Outlook mailbox.
- Watch notification mail runs inline after the append (not backgrounded); a slow SMTP host slows
  that save, though failures never fail it.
- Feed endpoints are admin-only; feed readers must send `Authorization: Bearer <token>` or the
  `qm_token` cookie.

## 7. References

- [Mail setup for IT](MAIL_SETUP_FOR_IT.md)
- [PYPCS workflow](10-pypcs-workflow-and-revisions.md)
- [Admin Users tab](16-tab-admin-users.md)


