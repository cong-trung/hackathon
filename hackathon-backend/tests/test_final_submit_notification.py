import csv
import logging
import shutil
import smtplib
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


BACKEND_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATA_DIR = BACKEND_ROOT / "data"
QUESTION_MODULE_MAP = "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv"
SUBMISSION_CELLS = "QualityMatrix/PYPCS_SubmissionCells.csv"

MODULES = ["HDMx_Class", "HDMx_EQA", "STHI"]
PRODGROUP3 = "GNRLCP/GNRLR1S"
OWNER_A = "owner.a@example.com"
OWNER_B = "owner.b@example.com"
GROUP_EMAIL = "group.dl@example.com"
GROUP_EMAIL_2 = "group.two@example.com"
BCC = "anh.minh.phan@intel.com"
ADMIN_EMAIL = "admin.person@intel.com"
ADMIN_BCC_EXTRA = "cong.trung.nguyen@intel.com"


def _write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


class FakeSMTP:
    """Stands in for smtplib.SMTP; records every message it is asked to send."""

    created = []
    sent = []
    recipients = []
    fail = False
    fail_times = 0
    reject_senders = set()

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.started_tls = False
        self.logged_in = None
        FakeSMTP.created.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def starttls(self, context=None):
        self.started_tls = True

    def login(self, username, password):
        self.logged_in = username

    def send_message(self, message, to_addrs=None):
        if FakeSMTP.fail_times > 0:
            FakeSMTP.fail_times -= 1
            raise OSError("relay unavailable")
        if FakeSMTP.fail:
            raise OSError("relay unavailable")
        if message["From"] in FakeSMTP.reject_senders:
            raise smtplib.SMTPSenderRefused(550, b"sender rejected", message["From"])
        FakeSMTP.sent.append(message)
        FakeSMTP.recipients.append(to_addrs)


@pytest.fixture
def mail(monkeypatch):
    import app.services.notification_service as notification_service

    FakeSMTP.created = []
    FakeSMTP.sent = []
    FakeSMTP.recipients = []
    FakeSMTP.fail = False
    FakeSMTP.fail_times = 0
    FakeSMTP.reject_senders = set()
    monkeypatch.setattr(notification_service.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_TRANSPORT", "smtp")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_HOST", "smtp.test")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_PORT", 2525)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_STARTTLS", False)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_USERNAME", "")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_BCC", (BCC,))
    # Existing tests assert the ICMPCS Cc / fixed BCC alone; the admin BCC has its own tests.
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", ())
    monkeypatch.setattr(notification_service, "ALWAYS_ADMIN_BCC", ())
    # Retries are real in production but pointless in tests: do not sleep between attempts.
    monkeypatch.setattr(notification_service, "SMTP_RETRY_DELAY_SECONDS", 0)
    return FakeSMTP


@pytest.fixture
def matrix(tmp_path, monkeypatch, mail):
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("EDIT_PIN", raising=False)
    data_dir = tmp_path / "data"
    for folder in ("QualityMatrix", "View2", "View3"):
        shutil.copytree(SOURCE_DATA_DIR / folder, data_dir / folder)
    # Turn off required flags in the test copy so a final submit only needs the cells we send.
    map_path = data_dir / QUESTION_MODULE_MAP
    map_rows = _read_csv(map_path)
    for row in map_rows:
        row["required"] = "N"
    _write_csv(map_path, map_rows, list(map_rows[0]))
    monkeypatch.setenv("QUALITY_MATRIX_DATA_DIR", str(data_dir))

    import app.config as config
    import app.io.concurrency as concurrency
    import app.io.generic_csv as generic_csv
    import app.services.product_action_matrix_service as matrix_service
    import app.services.pypcs_service as pypcs_service
    from app.auth import get_current_user
    from app.main import app

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(matrix_service, "DATA_DIR", data_dir)
    pypcs_service._canonical_module_keys.cache_clear()

    user = {
        "username": "notify-test",
        "role": "admin",
        "email": "submitter@example.com",
        "display_name": "Submitter Name",
    }
    app.dependency_overrides[get_current_user] = lambda: dict(user)
    client = TestClient(app)
    yield client, user
    client.close()
    app.dependency_overrides.pop(get_current_user, None)
    pypcs_service._canonical_module_keys.cache_clear()


def _payload(status, owners, submission_id=None, group_email=None):
    cells = []
    for module in MODULES:
        cells.append({"question_id": "product_name", "module_key": module, "answer": "Notify Product"})
        cells.append({"question_id": "prodgroup3", "module_key": module, "answer": PRODGROUP3})
        if owners.get(module):
            cells.append({"question_id": "pdo_owner", "module_key": module, "answer": owners[module]})
        if group_email is not None:
            cells.append({"question_id": "product_group_email", "module_key": module, "answer": group_email})
    body = {
        "selected_modules": MODULES,
        "role": "TI",
        "product_name": "Notify Product",
        "prodgroup3": PRODGROUP3,
        "status": status,
        "cells": cells,
        # A final save must carry the reviewed mail (mandatory review gate).
        "mail_reviewed": status == "final",
    }
    if submission_id:
        body["submission_id"] = submission_id
    return body


OWNERS = {
    "HDMx_Class": OWNER_A,
    "HDMx_EQA": OWNER_A.upper(),
    "STHI": OWNER_B,
}


def test_new_final_submit_sends_one_group_email_to_every_owner(matrix, mail):
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 200

    # A single group email lists every unique owner once; no per-recipient copies.
    assert len(mail.sent) == 1
    assert len(mail.created) == 1
    message = mail.sent[0]
    assert sorted(message["To"].split(", ")) == [OWNER_A, OWNER_B]
    assert message["Bcc"] == BCC
    assert message["Subject"] == (
        f"New Product Final Submission \u2013 Notify Product ({PRODGROUP3}) for ICMPCS Set up and Quality Matrix review"
    )
    from app.services.notification_service import QUALITY_MATRIX_MAIL_FROM, QUALITY_MATRIX_PUBLIC_URL

    assert message["From"] == QUALITY_MATRIX_MAIL_FROM
    assert message["Reply-To"] == "submitter@example.com"
    plain = message.get_body(preferencelist=("plain",)).get_content()
    assert "Hi Team," in plain
    assert f"The Product Info for Notify Product (ProdGroup3: {PRODGROUP3}) has been finalized" in plain
    assert f"and submitted at: {QUALITY_MATRIX_PUBLIC_URL}/" in plain
    assert "1. Go to ICMPCS app for NPI setup : goto/icmpcsapp." in plain
    assert f"2. Review quality matrix at: Quality matrix ({QUALITY_MATRIX_PUBLIC_URL}/quality-product-matrix)" in plain
    assert "Thank you." in plain
    assert "Submitter Name" not in plain
    html_part = message.get_body(preferencelist=("html",)).get_content()
    assert f'href="{QUALITY_MATRIX_PUBLIC_URL}/quality-product-matrix"' in html_part
    assert ">Quality matrix</a>" in html_part


def test_smtp_sends_to_all_recipients_and_bcc_explicitly(matrix, mail):
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200
    assert mail.recipients == [[OWNER_B, ICM_PCS_CC, BCC]]


def test_from_is_configured_sender_and_submitter_is_reply_to(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    default_from = "ba-chu-YP@intel.com"
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_FROM", default_from)
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["From"] == default_from
    assert mail.sent[0]["Reply-To"] == "submitter@example.com"
    assert mail.recipients == [[OWNER_B, ICM_PCS_CC, BCC]]


def test_draft_save_sends_no_email(matrix, mail):
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("draft", OWNERS))
    assert response.status_code == 200
    assert mail.sent == []


def test_draft_to_final_sends_once_and_admin_edit_of_final_sends_nothing(matrix, mail):
    client, _ = matrix
    draft = client.post("/pypcs/matrix-submission", json=_payload("draft", OWNERS))
    assert draft.status_code == 200
    submission_id = draft.json()["submission_id"]

    final = client.post(
        "/pypcs/matrix-submission", json=_payload("final", OWNERS, submission_id)
    )
    assert final.status_code == 200
    assert len(mail.sent) == 1
    assert sorted(mail.sent[0]["To"].split(", ")) == [OWNER_A, OWNER_B]

    mail.sent.clear()
    edit = client.post(
        "/pypcs/matrix-submission", json=_payload("final", OWNERS, submission_id)
    )
    assert edit.status_code == 200
    assert mail.sent == []


def test_malformed_owner_email_in_list_is_rejected_before_any_mail(matrix, mail):
    client, _ = matrix
    owners = {"STHI": f"{OWNER_B}; not-an-email"}
    response = client.post("/pypcs/matrix-submission", json=_payload("final", owners))
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "field": "pdo_owner",
        "message": "Invalid email: not-an-email",
    }
    assert mail.sent == []


def test_send_failure_does_not_fail_the_submit(matrix, mail):
    client, _ = matrix
    mail.fail = True
    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 200
    assert response.json()["submission_id"]
    assert mail.sent == []


def test_log_mode_logs_and_does_not_open_smtp(matrix, mail, monkeypatch, caplog):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_HOST", "")
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_TRANSPORT", "log")
    caplog.set_level(logging.INFO, logger="app.services.notification_service")
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 200
    assert mail.created == []
    assert "log mode" in caplog.text
    assert OWNER_A in caplog.text
    assert OWNER_B in caplog.text
    assert BCC in caplog.text
    assert any(record.levelno == logging.WARNING and "log mode" in record.getMessage() for record in caplog.records)


def test_smtp_settings_are_used_when_host_is_set(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_STARTTLS", True)
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_SMTP_USERNAME", "relay-user")
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200
    assert len(mail.created) == 1
    smtp = mail.created[0]
    assert (smtp.host, smtp.port) == ("smtp.test", 2525)
    assert smtp.started_tls is True
    assert smtp.logged_in == "relay-user"


def _build(**overrides):
    from app.services.notification_service import build_final_submission_message

    kwargs = {
        "recipients": {"a@example.com": ("a@example.com", ["HDMx"])},
        "product_name": "<script>x</script>",
        "prodgroup3": PRODGROUP3,
        "submitter_username": "Tester",
        "submitter_display_name": "",
        "submitter_email": "",
    }
    kwargs.update(overrides)
    return build_final_submission_message(**kwargs)


def test_html_body_escapes_product_and_prodgroup3_text():
    message = _build(prodgroup3="A<b>&C")
    html_part = message.get_body(preferencelist=("html",)).get_content()
    assert "<script>" not in html_part
    assert "&lt;script&gt;" in html_part
    assert "A&lt;b&gt;&amp;C" in html_part


def test_final_message_lists_configured_bcc_addresses(monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(
        notification_service, "QUALITY_MATRIX_MAIL_BCC", ("anh.minh.phan@intel.com", "second@intel.com")
    )
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", ())
    monkeypatch.setattr(notification_service, "ALWAYS_ADMIN_BCC", ())
    # No user file in this unit test: the admin BCC lookup must not read the developer's copy.
    monkeypatch.setattr(notification_service, "read_generic_csv", lambda *_args, **_kwargs: [])
    message = _build()
    assert message["Bcc"] == "anh.minh.phan@intel.com, second@intel.com"


def test_final_message_drops_bcc_already_addressed_in_to(monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_BCC", ("a@intel.com",))
    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", ())
    monkeypatch.setattr(notification_service, "ALWAYS_ADMIN_BCC", ())
    monkeypatch.setattr(notification_service, "read_generic_csv", lambda *_args, **_kwargs: [])
    message = _build(recipients={"a@intel.com": ("a@intel.com", ["HDMx"])})
    assert message["To"] == "a@intel.com"
    assert message["Bcc"] is None


def test_final_message_is_none_without_recipients():
    from app.services.notification_service import build_final_submission_message

    assert (
        build_final_submission_message(
            recipients={},
            product_name="P",
            prodgroup3=PRODGROUP3,
            submitter_username="tester",
            submitter_display_name="",
            submitter_email="",
        )
        is None
    )


def test_no_submitter_email_uses_default_sender_and_no_reply_to(monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_FROM", "no-reply@localhost")
    message = _build(submitter_email="")
    plain = message.get_body(preferencelist=("plain",)).get_content()
    assert "Reply to contact" not in plain
    assert message["From"] == "no-reply@localhost"
    assert message["Reply-To"] is None


def _require_group_email(tmp_path):
    map_path = tmp_path / "data" / QUESTION_MODULE_MAP
    rows = _read_csv(map_path)
    for row in rows:
        if row["question_id"] == "product_group_email":
            row["required"] = "Y"
    _write_csv(map_path, rows, list(rows[0]))


def test_final_submit_without_group_email_is_422_when_required(matrix, mail, tmp_path):
    client, _ = matrix
    _require_group_email(tmp_path)
    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 422
    assert response.json()["detail"]["field"] == "product_group_email"
    assert mail.sent == []


def test_draft_without_group_email_is_allowed_when_required(matrix, mail, tmp_path):
    client, _ = matrix
    _require_group_email(tmp_path)
    response = client.post("/pypcs/matrix-submission", json=_payload("draft", OWNERS))
    assert response.status_code == 200
    assert mail.sent == []


def test_invalid_group_email_is_422(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("draft", {}, group_email="not-an-email"),
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["field"] == "product_group_email"
    assert detail["message"] == "Invalid email: not-an-email"


def test_group_email_receives_final_submission_email(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=GROUP_EMAIL),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["To"] == GROUP_EMAIL
    assert mail.sent[0]["Bcc"] == BCC
    plain = mail.sent[0].get_body(preferencelist=("plain",)).get_content()
    assert "Hi Team," in plain
    assert "2. Review quality matrix at: Quality matrix (" in plain


def test_group_email_and_owner_same_address_sends_one_email(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {"STHI": GROUP_EMAIL.upper()}, group_email=GROUP_EMAIL),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["To"].casefold() == GROUP_EMAIL
    assert mail.sent[0]["Bcc"] == BCC
    plain = mail.sent[0].get_body(preferencelist=("plain",)).get_content()
    assert "Hi Team," in plain
    assert "Thank you." in plain


def test_group_email_with_owner_sends_one_email_to_both(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {"STHI": OWNER_B}, group_email=GROUP_EMAIL),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert sorted(mail.sent[0]["To"].split(", ")) == sorted([GROUP_EMAIL, OWNER_B])
    assert mail.sent[0]["Bcc"] == BCC


def test_no_owner_sends_only_to_group_email(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=GROUP_EMAIL),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["To"] == GROUP_EMAIL
    assert mail.sent[0]["Bcc"] == BCC


def test_bcc_omitted_when_configured_address_is_already_a_recipient(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=BCC),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["To"] == BCC
    assert mail.sent[0]["Bcc"] is None


def test_bcc_outside_allowed_domains_is_dropped(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_BCC", ("someone@outside.org",))
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["Bcc"] is None


ICM_PCS_CC = "vnat.ted.icm.pcs.wg@intel.com"


def _plain(message):
    return message.get_body(preferencelist=("plain",)).get_content()


def test_final_submission_copies_the_icmpcs_working_group(matrix, mail):
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 200

    assert len(mail.sent) == 1
    message = mail.sent[0]
    assert message["Cc"] == ICM_PCS_CC
    # The Cc is on the envelope too, so the working group actually receives it.
    assert ICM_PCS_CC in mail.recipients[0]
    assert ICM_PCS_CC not in (message["Bcc"] or "")
    assert message["Bcc"] == BCC


def test_cc_is_skipped_when_it_is_already_a_recipient(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_CC", (GROUP_EMAIL,))
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {}, group_email=GROUP_EMAIL))
    assert response.status_code == 200

    assert len(mail.sent) == 1
    # The configured Cc is skipped because it is already a recipient; the fixed ICMPCS group stays.
    assert mail.sent[0]["Cc"] == ICM_PCS_CC
    assert GROUP_EMAIL not in mail.sent[0]["Cc"]


def test_cc_outside_allowed_domains_is_dropped(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_CC", ("someone@outside.org",))
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200

    assert len(mail.sent) == 1
    assert mail.sent[0]["Cc"] == ICM_PCS_CC
    assert "someone@outside.org" not in mail.sent[0]["Cc"]


def test_icmpcs_group_keeps_cc_when_configured_cc_is_empty(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_CC", ())
    client, _ = matrix
    preview = client.post(
        "/pypcs/matrix-submission/mail-preview",
        json={
            "selected_modules": MODULES,
            "cells": _payload("final", OWNERS)["cells"],
            "product_name": "Notify Product",
            "prodgroup3": PRODGROUP3,
        },
    ).json()
    assert preview["cc"] == [ICM_PCS_CC]

    response = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert response.status_code == 200
    assert mail.sent[0]["Cc"] == ICM_PCS_CC
    assert ICM_PCS_CC in mail.recipients[0]


def test_icmpcs_group_is_always_ccd_even_when_review_clears_cc(matrix, mail):
    client, _ = matrix
    body = _payload("final", OWNERS)
    body["mail_cc"] = []
    response = client.post("/pypcs/matrix-submission", json=body)
    assert response.status_code == 200
    message = mail.sent[0]
    assert message["Cc"] == ICM_PCS_CC
    assert ICM_PCS_CC in mail.recipients[0]


def _seed_admins(tmp_path, *admins):
    """Write active admins (plus one non-admin) into the temp data dir's Auth/Users.csv."""
    from app.auth import USER_HEADERS

    rows = [
        {
            "username": username, "display_name": username, "email": email,
            "password_hash": "", "role": role, "status": "active",
            "created_at": "", "decided_by": "", "decided_at": "",
        }
        for username, role, email in [
            *[(f"admin{index}", "admin", email) for index, email in enumerate(admins, 1)],
            ("ti-user", "ti", "ti.user@intel.com"),
        ]
    ]
    _write_csv(tmp_path / "data" / "Auth" / "Users.csv", rows, USER_HEADERS)


def test_final_submission_always_bccs_the_fixed_admin_addresses(matrix, mail, monkeypatch):
    import app.services.notification_service as notification_service

    # The mail fixture clears the configured admin BCC list; the fixed pair must still ride Bcc.
    monkeypatch.setattr(
        notification_service,
        "ALWAYS_ADMIN_BCC",
        ("cong.trung.nguyen@intel.com", "hoang.viet.dang@intel.com"),
    )
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200

    message = mail.sent[0]
    assert "cong.trung.nguyen@intel.com" in message["Bcc"]
    assert "hoang.viet.dang@intel.com" in message["Bcc"]
    assert "cong.trung.nguyen@intel.com" in mail.recipients[0]


def test_final_submission_bccs_active_admins_and_the_extra_address(matrix, mail, tmp_path, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", (ADMIN_BCC_EXTRA,))
    _seed_admins(tmp_path, ADMIN_EMAIL)
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200

    assert len(mail.sent) == 1
    message = mail.sent[0]
    # Admins ride a hidden Bcc so they always go out and cannot be edited or dropped.
    assert ADMIN_EMAIL not in (message["Cc"] or "")
    assert ADMIN_EMAIL in message["Bcc"]
    assert ADMIN_BCC_EXTRA in message["Bcc"]
    # Only admin accounts are copied, not every user, and the Bcc rides the envelope too.
    assert "ti.user@intel.com" not in message["Bcc"]
    assert ADMIN_EMAIL in mail.recipients[0]
    assert ADMIN_BCC_EXTRA in mail.recipients[0]


def test_ti_submission_bccs_active_admins(matrix, mail, tmp_path, monkeypatch):
    import app.services.notification_service as notification_service

    monkeypatch.setattr(notification_service, "QUALITY_MATRIX_MAIL_ADMIN_BCC", (ADMIN_BCC_EXTRA,))
    _seed_admins(tmp_path, ADMIN_EMAIL)
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("waiting_me", OWNERS))
    assert response.status_code == 200

    # One email per distinct owner, each Bcc'ing the admin addresses.
    assert len(mail.sent) == len({OWNER_A.casefold(), OWNER_B.casefold()})
    for message in mail.sent:
        assert message["Cc"] == "submitter@example.com"
        assert ADMIN_EMAIL in message["Bcc"]
        assert ADMIN_BCC_EXTRA in message["Bcc"]
        assert message["To"] not in message["Bcc"]


def test_resubmitting_a_final_product_sends_an_update_email(matrix, mail):
    client, _ = matrix
    first = client.post("/pypcs/matrix-submission", json=_payload("final", OWNERS))
    assert first.status_code == 200
    submission_id = first.json()["submission_id"]
    assert len(mail.sent) == 1
    assert "has been finalized and submitted at:" in _plain(mail.sent[0])

    # Editing a final ticket creates a linked revision; saving it as a draft stays quiet.
    mail.sent.clear()
    revision = client.post(
        "/pypcs/matrix-submission", json=_payload("draft", OWNERS, submission_id=submission_id)
    )
    assert revision.status_code == 200, revision.text
    revision_id = revision.json()["submission_id"]
    assert revision_id != submission_id
    assert revision.json()["previous_id"] == submission_id
    assert mail.sent == []

    # Finalizing the revision is what notifies, and it reads as an update.
    finalized = client.post(
        "/pypcs/matrix-submission", json=_payload("final", OWNERS, submission_id=revision_id)
    )
    assert finalized.status_code == 200, finalized.text

    assert len(mail.sent) == 1
    message = mail.sent[0]
    assert message["Subject"] == (
        f"New Product Information Update \u2013 Notify Product ({PRODGROUP3}) "
        "for ICMPCS Set up and Quality Matrix review"
    )
    body = _plain(message)
    assert "has been finalized and submitted again at:" in body
    assert message["Cc"] == ICM_PCS_CC
    assert sorted(message["To"].split(", ")) == [OWNER_A, OWNER_B]

def _stored_answers(tmp_path, submission_id, question_id, module_key):
    rows = _read_csv(tmp_path / "data" / SUBMISSION_CELLS)
    return [
        row["answer"]
        for row in rows
        if row["submission_id"] == submission_id
        and row["question_id"] == question_id
        and row["module_key"] == module_key
    ]


def test_owner_list_is_normalized_stored_and_each_owner_emailed(matrix, mail, tmp_path):
    client, _ = matrix
    owners = {"STHI": f"{OWNER_B};{OWNER_A} ,{OWNER_B}"}
    response = client.post("/pypcs/matrix-submission", json=_payload("final", owners))
    assert response.status_code == 200
    submission_id = response.json()["submission_id"]
    assert _stored_answers(tmp_path, submission_id, "pdo_owner", "STHI") == [
        f"{OWNER_B}, {OWNER_A}"
    ]
    assert len(mail.sent) == 1
    assert sorted(mail.sent[0]["To"].split(", ")) == sorted([OWNER_A, OWNER_B])


def test_group_email_list_is_stored_normalized_and_emails_each_address(matrix, mail, tmp_path):
    client, _ = matrix
    group_list = f"{GROUP_EMAIL}\n{GROUP_EMAIL_2}; {GROUP_EMAIL.upper()}"
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=group_list),
    )
    assert response.status_code == 200
    submission_id = response.json()["submission_id"]
    assert _stored_answers(tmp_path, submission_id, "product_group_email", "STHI") == [
        f"{GROUP_EMAIL}, {GROUP_EMAIL_2}"
    ]
    assert len(mail.sent) == 1
    assert sorted(mail.sent[0]["To"].split(", ")) == sorted([GROUP_EMAIL, GROUP_EMAIL_2])
    plain = mail.sent[0].get_body(preferencelist=("plain",)).get_content()
    assert "Hi Team," in plain
    assert "Thank you." in plain


def test_invalid_address_in_group_list_is_422_naming_it(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=f"{GROUP_EMAIL}; bad<b>@x"),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "field": "product_group_email",
        "message": "Invalid email: bad&lt;b&gt;@x",
    }
    assert mail.sent == []


def test_too_many_addresses_in_group_list_is_422(matrix, mail):
    client, _ = matrix
    group_list = ", ".join(f"u{index}@example.com" for index in range(11))
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {}, group_email=group_list),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "field": "product_group_email",
        "message": "Too many email addresses (max 10).",
    }
    assert mail.sent == []


def _normalize(value):
    from app.routers.pypcs import normalize_email_list

    return normalize_email_list(value, field="pdo_owner")


def test_final_submit_without_mail_review_is_rejected(matrix, mail):
    client, _ = matrix
    body = _payload("final", OWNERS)
    body.pop("mail_reviewed")
    response = client.post("/pypcs/matrix-submission", json=body)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "mail_review_required"
    # Nothing was sent and nothing was saved.
    assert mail.sent == []
    saved = client.get("/pypcs/submissions").json()["items"]
    assert all(item["product_name"] != "Notify Product" for item in saved)


def test_mail_preview_composes_the_mail_without_sending_or_saving(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission/mail-preview",
        json={
            "selected_modules": MODULES,
            "cells": _payload("final", OWNERS)["cells"],
            "product_name": "Notify Product",
            "prodgroup3": PRODGROUP3,
        },
    )
    assert response.status_code == 200
    preview = response.json()
    assert preview["has_recipients"] is True
    assert sorted(preview["to"]) == [OWNER_A, OWNER_B]
    assert ICM_PCS_CC in preview["cc"]
    assert preview["subject"].startswith("New Product Final Submission")
    assert "Hi Team," in preview["body_text"]
    assert "<p>Hi Team,</p>" in preview["body_html"]
    assert mail.sent == []
    # The preview saves nothing: no ticket for this product appears.
    saved = client.get("/pypcs/submissions").json()["items"]
    assert all(item["product_name"] != "Notify Product" for item in saved)


def test_reviewed_to_and_cc_replace_the_derived_lists(matrix, mail):
    client, _ = matrix
    body = _payload("final", OWNERS, group_email=GROUP_EMAIL_2)
    body["mail_to"] = [OWNER_B]
    body["mail_cc"] = [GROUP_EMAIL]
    response = client.post("/pypcs/matrix-submission", json=body)
    assert response.status_code == 200
    message = mail.sent[0]
    assert message["To"] == OWNER_B
    assert message["Cc"] == f"{GROUP_EMAIL}, {ICM_PCS_CC}"
    assert GROUP_EMAIL_2 not in (message["To"] or "")


def test_reviewed_mail_must_keep_a_recipient(matrix, mail):
    client, _ = matrix
    body = _payload("final", OWNERS)
    body["mail_to"] = []
    response = client.post("/pypcs/matrix-submission", json=body)
    assert response.status_code == 422
    assert response.json()["detail"]["field"] == "mail_to"
    assert mail.sent == []


def test_reviewed_recipient_outside_allowed_domains_is_rejected(matrix, mail):
    client, _ = matrix
    body = _payload("final", OWNERS)
    body["mail_cc"] = ["someone@outside.org"]
    response = client.post("/pypcs/matrix-submission", json=body)
    assert response.status_code == 422
    assert response.json()["detail"]["field"] == "mail_cc"
    assert mail.sent == []


def test_smtp_send_retries_after_transient_failures(matrix, mail):
    mail.fail_times = 2
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert len(mail.created) == 3


def test_mail_attempt_is_recorded_in_the_mail_log(matrix, mail, tmp_path):
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    assert response.status_code == 200

    rows = _read_csv(tmp_path / "data" / "Auth" / "MailLog.csv")
    assert len(rows) == 1
    row = rows[0]
    assert row["event"] == "final"
    assert row["status"] == "sent"
    assert row["transport"] == "smtp"
    assert OWNER_B in row["to"]
    assert BCC in row["bcc"]
    assert row["subject"].startswith("New Product Final Submission")


def test_failed_mail_is_recorded_in_the_mail_log(matrix, mail, tmp_path):
    mail.fail = True
    client, _ = matrix
    response = client.post("/pypcs/matrix-submission", json=_payload("final", {"STHI": OWNER_B}))
    # The submit still succeeds; only the notification fails.
    assert response.status_code == 200
    assert mail.sent == []

    rows = _read_csv(tmp_path / "data" / "Auth" / "MailLog.csv")
    assert rows and rows[-1]["status"] == "failed"
    assert rows[-1]["transport"] == "smtp"
    assert OWNER_B in rows[-1]["to"]
    assert "OSError" in rows[-1]["error"]


def test_normalize_email_list_accepts_comma_semicolon_and_newlines():
    expected = "a@example.com, b@example.com"
    assert _normalize("a@example.com,b@example.com") == expected
    assert _normalize("a@example.com;b@example.com") == expected
    assert _normalize(" a@example.com \n\n b@example.com ;; ") == expected
    assert _normalize("  ") == ""


def test_normalize_email_list_dedupes_case_insensitively_keeping_order():
    assert _normalize("b@example.com, A@example.com, B@EXAMPLE.COM") == "b@example.com, A@example.com"


def test_normalize_email_list_reports_first_invalid_address():
    with pytest.raises(HTTPException) as info:
        _normalize("a@example.com; bad-address")
    assert info.value.status_code == 422
    assert info.value.detail == {
        "field": "pdo_owner",
        "message": "Invalid email: bad-address",
    }


def test_normalize_email_list_truncates_and_escapes_bad_value():
    with pytest.raises(HTTPException) as info:
        _normalize("<" + "a" * 200)
    message = info.value.detail["message"]
    assert message == "Invalid email: " + "&lt;" + "a" * 99


def test_normalize_email_list_limits_to_ten_unique_addresses():
    ten = ", ".join(f"u{index}@example.com" for index in range(10))
    assert _normalize(ten + ", U0@example.com").count("@") == 10
    with pytest.raises(HTTPException) as info:
        _normalize(ten + ", u10@example.com")
    assert info.value.detail == {
        "field": "pdo_owner",
        "message": "Too many email addresses (max 10).",
    }


def test_subdomain_address_is_accepted_and_notified(matrix, mail):
    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {"STHI": "Owner@AMR.Intel.COM"}),
    )
    assert response.status_code == 200
    assert len(mail.sent) == 1
    assert mail.sent[0]["To"] == "Owner@AMR.Intel.COM"
    assert mail.recipients == [["Owner@AMR.Intel.COM", ICM_PCS_CC, BCC]]


def test_lookalike_domain_is_rejected_by_validation_and_notification(matrix, mail):
    from app.services.notification_service import _recipient_address

    with pytest.raises(HTTPException) as info:
        _normalize("owner@evil-intel.com")
    assert info.value.status_code == 422
    assert info.value.detail["message"] == "Email domain not allowed: owner@evil-intel.com"
    assert _recipient_address("owner@evil-intel.com") is None
    assert _recipient_address("owner@amr.intel.com") == "owner@amr.intel.com"

    client, _ = matrix
    response = client.post(
        "/pypcs/matrix-submission",
        json=_payload("final", {"STHI": "owner@evil-intel.com"}),
    )
    assert response.status_code == 422
    assert mail.sent == []
