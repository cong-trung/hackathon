"""Email notifications for PYPCS matrix submissions and account requests.

Mail always leaves through the SMTP relay, never through a personal Outlook mailbox; with no
relay configured the message is logged instead of sent. A final submission sends one group
email addressed to every PdO owner and product-group address, Cc'ing the ICMPCS working group
and BCC'ing QUALITY_MATRIX_MAIL_BCC plus every active admin (and QUALITY_MATRIX_MAIL_ADMIN_BCC)
so the admin copies stay hidden and cannot be edited away. A waiting-for-ME submission sends
each PdO owner their own per-module email, Cc'ing the TI submitter and BCC'ing the same admin
addresses. When every owning ME marks their modules reviewed, the TI submitter gets a
"ready for final submit" email. An account request alerts every active admin.
"""

import argparse
import datetime
import html
import logging
import re
import smtplib
import ssl
import sys
import time
from collections.abc import Iterable, Mapping
from email.message import EmailMessage
from urllib.parse import quote

from fastapi import HTTPException

from app.auth import ROLE_ADMIN, normalize_role, validate_email
from app.config import (
    is_allowed_email_domain,
    QUALITY_MATRIX_MAIL_ADMIN_BCC,
    QUALITY_MATRIX_MAIL_BCC,
    QUALITY_MATRIX_MAIL_CC,
    QUALITY_MATRIX_MAIL_FROM,
    QUALITY_MATRIX_MAIL_TRANSPORT,
    QUALITY_MATRIX_PUBLIC_URL,
    QUALITY_MATRIX_SMTP_HOST,
    QUALITY_MATRIX_SMTP_PASSWORD,
    QUALITY_MATRIX_SMTP_PORT,
    QUALITY_MATRIX_SMTP_STARTTLS,
    QUALITY_MATRIX_SMTP_USERNAME,
)
from app.io.csv_excel import value_to_str
from app.io.generic_csv import append_rows_to_csv, read_generic_csv
from app.services import change_log
from app.services.pypcs_service import canonical_module_key
from app.services.product_action_matrix_service import _group_for_module, _module_catalog

logger = logging.getLogger(__name__)

PDO_OWNER_QUESTION_ID = "pdo_owner"
PRODUCT_GROUP_EMAIL_QUESTION_ID = "product_group_email"
SMTP_TIMEOUT_SECONDS = 20
# The SMTP host is a load-balanced VIP (smtp.iglb.intel.com) whose members are not always
# reachable, so a single attempt can time out. Retry a few times before giving up.
SMTP_SEND_ATTEMPTS = 3
SMTP_RETRY_DELAY_SECONDS = 3
# The ICMPCS working group always receives the final-submission mail on Cc. It is fixed like
# the admin Bcc: the mail review cannot edit it away and an empty QUALITY_MATRIX_MAIL_CC
# cannot drop it.
ICMPCS_GROUP_EMAIL = "vnat.ted.icm.pcs.wg@intel.com"
# Always Bcc'd on every outbound mail (final, waiting-ME, ME-review, timeline, account request,
# change watch), even when the deployment env overrides QUALITY_MATRIX_MAIL_ADMIN_BCC.
ALWAYS_ADMIN_BCC = (
    "cong.trung.nguyen@intel.com",
    "hoang.viet.dang@intel.com",
)

# Every submission mail attempt is recorded here so a trigger can be checked from the data.
MAIL_LOG_FILE = "Auth/MailLog.csv"
MAIL_LOG_HEADERS = [
    "logged_at", "event", "submission_id", "subject", "to", "cc", "bcc",
    "transport", "status", "error",
]
MAIL_LOG_MAX_ERROR = 300


def _valid_address(value: str) -> str | None:
    try:
        email = validate_email(value)
    except HTTPException:
        return None
    if not email or "\r" in email or "\n" in email:
        return None
    return email


def _recipient_address(value: str) -> str | None:
    """Valid, allowed recipient address, or None (disallowed addresses are logged and dropped)."""
    email = _valid_address(value)
    if email and not is_allowed_email_domain(email):
        logger.warning("Skipping recipient %s: domain is not in QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS.", email)
        return None
    return email


def collect_pdo_owner_groups(
    cells: Iterable[dict[str, str]],
) -> dict[str, tuple[str, list[str]]]:
    """Map each unique owner email (casefolded) to its display email and module groups."""
    by_key, _ = _module_catalog()
    recipients: dict[str, tuple[str, list[str]]] = {}
    for cell in cells:
        if value_to_str(cell.get("question_id", "")) != PDO_OWNER_QUESTION_ID:
            continue
        module_key = value_to_str(cell.get("module_key", "")).strip()
        if not module_key:
            continue
        group = _group_for_module(module_key, by_key)
        for raw in re.split(r"[;,|\s]+", value_to_str(cell.get("answer", ""))):
            raw = raw.strip()
            if not raw:
                continue
            email = _recipient_address(raw)
            if not email:
                logger.warning("Skipping invalid PdO owner email for module group %s.", group)
                continue
            display, groups = recipients.setdefault(email.casefold(), (email, []))
            if group not in groups:
                groups.append(group)
    return recipients


def collect_notification_recipients(
    cells: list[dict[str, str]],
    selected_modules: list[str],
) -> dict[str, tuple[str, list[str]]]:
    """Merge PdO owners (their module groups) with the product group email (all module groups)."""
    by_key, _ = _module_catalog()
    recipients = collect_pdo_owner_groups(cells)
    all_groups = list(dict.fromkeys(_group_for_module(module, by_key) for module in selected_modules))
    for cell in cells:
        if value_to_str(cell.get("question_id", "")) != PRODUCT_GROUP_EMAIL_QUESTION_ID:
            continue
        for raw in re.split(r"[;,|\s]+", value_to_str(cell.get("answer", ""))):
            email = _recipient_address(raw.strip())
            if not email:
                continue
            display, groups = recipients.setdefault(email.casefold(), (email, []))
            for group in all_groups:
                if group not in groups:
                    groups.append(group)
    return recipients


def _resolve_sender(submitter_email: str) -> tuple[str, str]:
    """Return (From, Reply-To). From is always the configured sender; the submitter is only Reply-To."""
    if submitter_email and ("\r" in submitter_email or "\n" in submitter_email):
        raise ValueError("Sender address must not contain line breaks.")
    valid = _valid_address(submitter_email) or ""
    if not valid:
        logger.info("No submitter email; Reply-To omitted.")
    return QUALITY_MATRIX_MAIL_FROM, valid


def _configured_addresses(
    values: Iterable[str], exclude: Iterable[str], kind: str
) -> list[str]:
    """Validated, allowed addresses from config, de-duplicated and free of any existing recipient."""
    existing = {address.casefold() for address in exclude}
    addresses: list[str] = []
    for raw in values:
        email = _recipient_address(raw)
        if not email:
            logger.warning(
                "Skipping %s address %r: invalid or domain is not in "
                "QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS.",
                kind,
                raw,
            )
            continue
        if email.casefold() in existing:
            continue
        existing.add(email.casefold())
        addresses.append(email)
    return addresses


def collect_bcc_addresses(exclude: Iterable[str] = ()) -> list[str]:
    """Validated BCC addresses from config, dropping ones already used as To/Cc and not allowed domains."""
    return _configured_addresses(QUALITY_MATRIX_MAIL_BCC, exclude, "BCC")


def collect_cc_addresses(exclude: Iterable[str] = ()) -> list[str]:
    """Validated Cc addresses from config (the ICMPCS working group), minus any existing recipient."""
    return _configured_addresses(QUALITY_MATRIX_MAIL_CC, exclude, "Cc")


def collect_admin_bcc_addresses(exclude: Iterable[str] = ()) -> list[str]:
    """Active admin emails plus the configured and fixed admin BCCs, minus existing recipients.

    Admins are read from ``Auth/Users.csv`` at send time because the list changes as accounts
    are approved or disabled; a missing or unreadable file only drops the admin addresses.
    ``ALWAYS_ADMIN_BCC`` is fixed so those addresses stay copied even when the deployment env
    overrides QUALITY_MATRIX_MAIL_ADMIN_BCC.
    """
    try:
        admin_emails = collect_admin_addresses(read_generic_csv("Auth/Users.csv"))
    except Exception:
        logger.exception(
            "Could not read admin emails for the submission BCC; using configured addresses only."
        )
        admin_emails = []
    return _configured_addresses(
        [*admin_emails, *QUALITY_MATRIX_MAIL_ADMIN_BCC, *ALWAYS_ADMIN_BCC], exclude, "BCC"
    )


def build_final_submission_message(
    *,
    recipients: dict[str, tuple[str, list[str]]],
    product_name: str,
    prodgroup3: str,
    submitter_username: str,
    submitter_display_name: str,
    submitter_email: str,
    is_revision: bool = False,
    reviewed_to: list[str] | None = None,
    reviewed_cc: list[str] | None = None,
) -> EmailMessage | None:
    """One group message addressed to every recipient, with the configured Cc/BCCs. None when no recipients.

    ``reviewed_to``/``reviewed_cc`` carry the lists approved in the mandatory mail review; they
    replace the derived PdO owner / group list and the configured Cc. The ICMPCS working group
    is always added on Cc, and admin copies always ride Bcc.
    """
    if reviewed_to is not None:
        to_addresses = [address.strip() for address in reviewed_to if address.strip()]
    else:
        to_addresses = [display for display, _module_groups in recipients.values()]
    if not to_addresses:
        return None
    sender, submitter_email = _resolve_sender(submitter_email)
    # A re-submission of an already final product announces itself as an update.
    heading = "New Product Information Update" if is_revision else "New Product Final Submission"
    submitted_clause = (
        "has been finalized and submitted again at:"
        if is_revision
        else "has been finalized and submitted at:"
    )
    subject = " ".join(
        f"{heading} \u2013 {product_name} ({prodgroup3}) for ICMPCS Set up and Quality Matrix review".split()
    )
    submitted_url = f"{QUALITY_MATRIX_PUBLIC_URL}/"
    matrix_url = f"{QUALITY_MATRIX_PUBLIC_URL}/quality-product-matrix"
    text_body = "\n".join(
        [
            "Hi Team,",
            "",
            f"The Product Info for {product_name} (ProdGroup3: {prodgroup3}) {submitted_clause} "
            f"{submitted_url}",
            "",
            "Please:",
            "",
            "1. Go to ICMPCS app for NPI setup : goto/icmpcsapp.",
            f"2. Review quality matrix at: Quality matrix ({matrix_url})",
            "",
            "Thank you.",
        ]
    ) + "\n"
    html_body = (
        "<p>Hi Team,</p>"
        f"<p>The Product Info for {html.escape(product_name)} "
        f"(ProdGroup3: {html.escape(prodgroup3)}) {html.escape(submitted_clause)} "
        f'<a href="{html.escape(submitted_url, quote=True)}">{html.escape(submitted_url)}</a></p>'
        "<p>Please:</p>"
        "<ol>"
        "<li>Go to ICMPCS app for NPI setup : goto/icmpcsapp.</li>"
        f'<li>Review quality matrix at: <a href="{html.escape(matrix_url, quote=True)}">'
        f"Quality matrix</a> ({html.escape(matrix_url)})</li>"
        "</ol>"
        "<p>Thank you.</p>"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(to_addresses)
    reviewed = (
        [address.strip() for address in reviewed_cc if address.strip()]
        if reviewed_cc is not None
        else []
    )
    # The ICMPCS working group always rides Cc on a final-submission mail (fixed, like the
    # admin Bcc): the mail review cannot edit it away and an empty QUALITY_MATRIX_MAIL_CC
    # cannot drop it.
    cc_addresses = _configured_addresses(
        [*reviewed, ICMPCS_GROUP_EMAIL, *QUALITY_MATRIX_MAIL_CC],
        to_addresses,
        "Cc",
    )
    if cc_addresses:
        message["Cc"] = ", ".join(cc_addresses)
    bcc_addresses = collect_bcc_addresses(exclude=[*to_addresses, *cc_addresses])
    bcc_addresses += collect_admin_bcc_addresses(
        exclude=[*to_addresses, *cc_addresses, *bcc_addresses]
    )
    if bcc_addresses:
        message["Bcc"] = ", ".join(bcc_addresses)
    if submitter_email:
        message["Reply-To"] = submitter_email
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def _header_addresses(message: EmailMessage, header: str) -> list[str]:
    addresses: list[str] = []
    for raw in message.get_all(header, []):
        addresses.extend(part.strip() for part in str(raw).split(",") if part.strip())
    return addresses


def _message_recipients(message: EmailMessage) -> list[str]:
    """Envelope recipients (To + Cc + Bcc), de-duplicated and order-preserving."""
    recipients: list[str] = []
    for header in ("To", "Cc", "Bcc"):
        for address in _header_addresses(message, header):
            if address not in recipients:
                recipients.append(address)
    return recipients


def _log_mail(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("plain",)).get_content()
    logger.warning(
        "Quality Matrix mail (log mode, not sent)\nTo: %s\nCc: %s\nBcc: %s\nFrom: %s\nSubject: %s\n\n%s",
        message["To"],
        message["Cc"] or "",
        message["Bcc"] or "",
        message["From"],
        message["Subject"],
        body,
    )
    return "log"


def _deliver_smtp(message: EmailMessage) -> str:
    """Hand one message to the relay, retrying a few times because the VIP members come and go."""
    last_error: Exception | None = None
    for attempt in range(1, SMTP_SEND_ATTEMPTS + 1):
        try:
            with smtplib.SMTP(
                QUALITY_MATRIX_SMTP_HOST, QUALITY_MATRIX_SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS
            ) as smtp:
                if QUALITY_MATRIX_SMTP_STARTTLS:
                    smtp.starttls(context=ssl.create_default_context())
                if QUALITY_MATRIX_SMTP_USERNAME:
                    smtp.login(QUALITY_MATRIX_SMTP_USERNAME, QUALITY_MATRIX_SMTP_PASSWORD)
                smtp.send_message(message, to_addrs=_message_recipients(message))
            return "smtp"
        except (smtplib.SMTPException, OSError) as exc:
            last_error = exc
            logger.warning(
                "SMTP delivery attempt %d/%d to %s:%s failed: %s: %s",
                attempt,
                SMTP_SEND_ATTEMPTS,
                QUALITY_MATRIX_SMTP_HOST,
                QUALITY_MATRIX_SMTP_PORT,
                type(exc).__name__,
                exc,
            )
            if attempt < SMTP_SEND_ATTEMPTS and SMTP_RETRY_DELAY_SECONDS:
                time.sleep(SMTP_RETRY_DELAY_SECONDS)
    assert last_error is not None
    raise last_error


def _log_mail_event(
    *,
    event: str,
    submission_id: str = "",
    message: EmailMessage | None = None,
    transport: str = "",
    status: str,
    error: str = "",
    logged_at: str | None = None,
) -> None:
    """Append one row to Auth/MailLog.csv so a mail attempt is visible in the data. Never raises."""
    try:
        row = {
            "logged_at": logged_at
            or datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
            "event": event,
            "submission_id": submission_id,
            "subject": value_to_str(message["Subject"]) if message is not None else "",
            "to": ", ".join(_header_addresses(message, "To")) if message is not None else "",
            "cc": ", ".join(_header_addresses(message, "Cc")) if message is not None else "",
            "bcc": ", ".join(_header_addresses(message, "Bcc")) if message is not None else "",
            "transport": transport,
            "status": status,
            "error": (error or "")[:MAIL_LOG_MAX_ERROR],
        }
        append_rows_to_csv(MAIL_LOG_FILE, [row], MAIL_LOG_HEADERS)
    except Exception:
        logger.exception("Could not append the mail attempt to %s.", MAIL_LOG_FILE)


def _deliver(message: EmailMessage) -> str:
    """Send one message via the SMTP relay (or log it) and return the transport used."""
    if QUALITY_MATRIX_MAIL_TRANSPORT == "smtp" and QUALITY_MATRIX_SMTP_HOST:
        return _deliver_smtp(message)
    return _log_mail(message)


def notify_final_submission(
    *,
    submission_id: str,
    cells: list[dict[str, str]],
    selected_modules: list[str],
    product_name: str,
    prodgroup3: str,
    submitter_username: str,
    submitter_display_name: str,
    submitter_email: str,
    is_revision: bool = False,
    reviewed_to: list[str] | None = None,
    reviewed_cc: list[str] | None = None,
) -> None:
    """Background-task entry point; logs and swallows every failure."""
    try:
        recipients = collect_notification_recipients(cells, selected_modules)
        message = build_final_submission_message(
            recipients=recipients,
            product_name=product_name,
            prodgroup3=prodgroup3,
            submitter_username=submitter_username,
            submitter_display_name=submitter_display_name,
            submitter_email=submitter_email,
            is_revision=is_revision,
            reviewed_to=reviewed_to,
            reviewed_cc=reviewed_cc,
        )
    except Exception:
        logger.exception("Could not build final-submission notifications for %s.", submission_id)
        _log_mail_event(
            event="final", submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error="could not build the mail",
        )
        return
    if message is None:
        logger.warning(
            "Final-submission notification for %s: no valid PdO owner or product group emails.",
            submission_id,
        )
        _log_mail_event(
            event="final", submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="skipped",
            error="no valid PdO owner or product group emails",
        )
        return
    logger.info(
        "Final-submission notification for %s: %d recipient(s) via %s",
        submission_id,
        len(_message_recipients(message)),
        QUALITY_MATRIX_MAIL_TRANSPORT,
    )
    try:
        transport = _deliver(message)
    except Exception as exc:
        logger.exception("Failed to send final-submission notification for %s.", submission_id)
        _log_mail_event(
            event="final", submission_id=submission_id, message=message,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )
        return
    if transport != "log":
        logger.info(
            "Sent final-submission notification for %s to %s via %s.",
            submission_id,
            message["To"],
            transport,
        )
    _log_mail_event(
        event="final", submission_id=submission_id, message=message, transport=transport,
        status="sent" if transport != "log" else "logged",
    )


def build_final_submission_preview(
    *,
    cells: list[dict[str, str]],
    selected_modules: list[str],
    product_name: str,
    prodgroup3: str,
    submitter_username: str,
    submitter_display_name: str,
    submitter_email: str,
    is_revision: bool = False,
) -> dict[str, object]:
    """Compose the final-submission mail for review: same subject/body/recipients as the send.

    Returns the derived To/Cc (editable in the review), the fixed Bcc copies, and the rendered
    subject and bodies. Nothing is written or sent. ``has_recipients`` is False when the cells
    hold no usable PdO owner or product group address.
    """
    recipients = collect_notification_recipients(cells, selected_modules)
    message = build_final_submission_message(
        recipients=recipients,
        product_name=product_name,
        prodgroup3=prodgroup3,
        submitter_username=submitter_username,
        submitter_display_name=submitter_display_name,
        submitter_email=submitter_email,
        is_revision=is_revision,
    )
    if message is None:
        return {
            "to": [],
            "cc": [],
            "bcc": [],
            "subject": "",
            "body_text": "",
            "body_html": "",
            "has_recipients": False,
        }
    return {
        "to": _header_addresses(message, "To"),
        "cc": _header_addresses(message, "Cc"),
        "bcc": _header_addresses(message, "Bcc"),
        "subject": value_to_str(message["Subject"]),
        "body_text": message.get_body(preferencelist=("plain",)).get_content(),
        "body_html": message.get_body(preferencelist=("html",)).get_content(),
        "has_recipients": True,
    }


def collect_pdo_owner_modules(
    cells: Iterable[dict[str, str]],
) -> dict[str, tuple[str, list[str]]]:
    """Map each PdO owner email (casefolded) to its display address and canonical module keys."""
    recipients: dict[str, tuple[str, list[str]]] = {}
    for cell in cells:
        if value_to_str(cell.get("question_id", "")) != PDO_OWNER_QUESTION_ID:
            continue
        module_key = canonical_module_key(cell.get("module_key", ""))
        if not module_key:
            continue
        for raw in re.split(r"[;,|\s]+", value_to_str(cell.get("answer", ""))):
            email = _recipient_address(raw.strip())
            if not email:
                continue
            display, modules = recipients.setdefault(email.casefold(), (email, []))
            if module_key not in modules:
                modules.append(module_key)
    return recipients


def _product_info_url(submission_id: str, module_key: str) -> str:
    return (
        f"{QUALITY_MATRIX_PUBLIC_URL}/product-info"
        f"?submission={quote(submission_id, safe='')}&module={quote(module_key, safe='')}"
    )


def build_waiting_me_messages(
    *,
    recipients: dict[str, tuple[str, list[str]]],
    submission_id: str,
    product_name: str,
    prodgroup3: str,
    submitter_username: str,
    submitter_email: str,
) -> list[tuple[str, EmailMessage]]:
    sender, reply_to = _resolve_sender(submitter_email)
    submitter = submitter_username.strip() or "A user"
    admin_bcc = collect_admin_bcc_addresses()
    subject = " ".join(
        f"[Quality Matrix] {submitter} needs ME input for {product_name} ({prodgroup3})".split()
    )
    general_url = f"{QUALITY_MATRIX_PUBLIC_URL}/product-info"
    intro = (
        f"{submitter} has submitted the TI part of Product Info for product {product_name} "
        f"(ProdGroup3: {prodgroup3}). Please complete the ME fields for your module(s):"
    )
    footer = "This is an automated message from Quality Matrix."
    if reply_to:
        footer += f" Reply to contact {submitter}."

    messages = []
    for email_address, modules in recipients.values():
        links = [(module, _product_info_url(submission_id, module)) for module in modules]
        text_body = "\n".join(
            [
                "Hello,",
                "",
                intro,
                *(f"- {module}: {url}" for module, url in links),
                "",
                f"Open Product Info: {general_url}",
                "",
                footer,
            ]
        ) + "\n"
        html_items = "".join(
            f'<li><a href="{html.escape(url, quote=True)}">'
            f"Product Info \u2013 {html.escape(module)}</a></li>"
            for module, url in links
        )
        html_footer = "This is an automated message from Quality Matrix."
        if reply_to:
            html_footer += f" Reply to contact <strong>{html.escape(submitter)}</strong>."
        html_body = (
            "<p>Hello,</p>"
            f"<p><strong>{html.escape(submitter)}</strong> has submitted the TI part of "
            f"Product Info for product {html.escape(product_name)} "
            f"(ProdGroup3: {html.escape(prodgroup3)}). Please complete the ME fields "
            "for your module(s):</p>"
            f"<ul>{html_items}</ul>"
            f'<p><a href="{html.escape(general_url, quote=True)}">Open Product Info</a></p>'
            f"<p>{html_footer}</p>"
        )
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = sender
        message["To"] = email_address
        addressed = {email_address.casefold()}
        cc_addresses = []
        if reply_to and reply_to.casefold() not in addressed:
            cc_addresses.append(reply_to)
            addressed.add(reply_to.casefold())
        if cc_addresses:
            message["Cc"] = ", ".join(cc_addresses)
        bcc_addresses = [address for address in admin_bcc if address.casefold() not in addressed]
        if bcc_addresses:
            message["Bcc"] = ", ".join(bcc_addresses)
        if reply_to:
            message["Reply-To"] = reply_to
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")
        messages.append((email_address, message))
    return messages


def notify_waiting_me_submission(
    *,
    submission_id: str,
    cells: list[dict[str, str]],
    product_name: str,
    prodgroup3: str,
    submitter_username: str,
    submitter_email: str,
) -> None:
    """Background-task entry point: emails each PdO owner their ME modules. Never raises."""
    try:
        recipients = collect_pdo_owner_modules(cells)
        if not recipients:
            logger.warning(
                "Waiting-for-ME notification for %s: no valid PdO owner emails; nobody was notified.",
                submission_id,
            )
            _log_mail_event(
                event="waiting_me", submission_id=submission_id,
                transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="skipped",
                error="no valid PdO owner emails",
            )
            return
        messages = build_waiting_me_messages(
            recipients=recipients,
            submission_id=submission_id,
            product_name=product_name,
            prodgroup3=prodgroup3,
            submitter_username=submitter_username,
            submitter_email=submitter_email,
        )
    except Exception:
        logger.exception("Could not build waiting-for-ME notifications for %s.", submission_id)
        _log_mail_event(
            event="waiting_me", submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error="could not build the mail",
        )
        return
    logger.info(
        "Waiting-for-ME notification for %s: %d recipient(s) via %s",
        submission_id,
        len(messages),
        QUALITY_MATRIX_MAIL_TRANSPORT,
    )
    for recipient, message in messages:
        try:
            transport = _deliver(message)
        except Exception as exc:
            logger.exception("Failed to send waiting-for-ME notification for %s.", submission_id)
            _log_mail_event(
                event="waiting_me", submission_id=submission_id, message=message,
                transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
                error=f"{type(exc).__name__}: {exc}",
            )
            continue
        if transport != "log":
            logger.info("Sent waiting-for-ME notification for %s to %s via %s.", submission_id, recipient, transport)
        _log_mail_event(
            event="waiting_me", submission_id=submission_id, message=message, transport=transport,
            status="sent" if transport != "log" else "logged",
        )


def build_me_review_complete_message(
    *,
    submission_id: str,
    product_name: str,
    prodgroup3: str,
    ti_username: str,
    ti_email: str,
    modules: list[dict],
    reviewer_username: str,
) -> EmailMessage | None:
    """Mail the TI submitter that every ME finished; falls back to admins when TI has no email."""
    admin_bcc = collect_admin_bcc_addresses()
    to_address = _recipient_address(ti_email) if ti_email else None
    if to_address:
        to_addresses = [to_address]
        bcc_addresses = [a for a in admin_bcc if a.casefold() != to_address.casefold()]
    else:
        logger.warning(
            "ME review complete for %s: TI submitter %r has no usable email; notifying admins.",
            submission_id,
            ti_username,
        )
        to_addresses, bcc_addresses = admin_bcc, []
    if not to_addresses:
        return None
    url = f"{QUALITY_MATRIX_PUBLIC_URL}/product-info?submission={quote(submission_id, safe='')}"
    subject = " ".join(
        f"[Quality Matrix] ME review complete for {product_name} ({prodgroup3}) "
        "- ready for final submit".split()
    )
    reviewed = [item for item in modules if item["owners"]]
    intro = (
        f"All MEs have reviewed product {product_name} (ProdGroup3: {prodgroup3}). "
        "Please check the answers and submit the ticket as final:"
    )
    footer = "This is an automated message from Quality Matrix."
    text_body = "\n".join(
        [
            f"Hello {ti_username or 'TI'},",
            "",
            intro,
            *(f"- {item['module_key']}: {', '.join(item['owners'])}" for item in reviewed),
            "",
            f"Last review by: {reviewer_username}",
            f"Open the ticket: {url}",
            "",
            footer,
        ]
    ) + "\n"
    html_items = "".join(
        f"<li>{html.escape(item['module_key'])}: {html.escape(', '.join(item['owners']))}</li>"
        for item in reviewed
    )
    html_body = (
        f"<p>Hello {html.escape(ti_username or 'TI')},</p>"
        f"<p>{html.escape(intro)}</p>"
        f"<ul>{html_items}</ul>"
        f"<p>Last review by: {html.escape(reviewer_username)}</p>"
        f'<p><a href="{html.escape(url, quote=True)}">Open the ticket</a></p>'
        f"<p>{footer}</p>"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = QUALITY_MATRIX_MAIL_FROM
    message["To"] = ", ".join(to_addresses)
    if bcc_addresses:
        message["Bcc"] = ", ".join(bcc_addresses)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def notify_me_review_complete(**kwargs) -> None:
    """Background-task entry point for the ready-for-final mail. Never raises."""
    submission_id = kwargs.get("submission_id", "")
    try:
        message = build_me_review_complete_message(**kwargs)
    except Exception:
        logger.exception("Could not build the ME-review-complete mail for %s.", submission_id)
        _log_mail_event(
            event="me_review_complete", submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error="could not build the mail",
        )
        return
    if message is None:
        logger.warning("ME review complete for %s: no TI or admin recipient.", submission_id)
        _log_mail_event(
            event="me_review_complete", submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="skipped",
            error="no TI or admin recipient",
        )
        return
    try:
        transport = _deliver(message)
    except Exception as exc:
        logger.exception("Failed to send the ME-review-complete mail for %s.", submission_id)
        _log_mail_event(
            event="me_review_complete", submission_id=submission_id, message=message,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )
        return
    _log_mail_event(
        event="me_review_complete", submission_id=submission_id, message=message,
        transport=transport, status="sent" if transport != "log" else "logged",
    )



ACCOUNT_REQUEST_SIGNATURE = "Quality Matrix account request"


def collect_admin_addresses(users: Iterable[Mapping[str, str]]) -> list[str]:
    """Emails of every active admin, in file order and de-duplicated.

    An admin with no email, or a domain outside QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS, is
    skipped with a warning so a single unusable row never blocks the notification.
    """
    admins: list[str] = []
    seen: set[str] = set()
    for row in users:
        if normalize_role(row.get("role", "")) != ROLE_ADMIN:
            continue
        if value_to_str(row.get("status", "")).strip().casefold() != "active":
            continue
        email = _recipient_address(value_to_str(row.get("email", "")))
        if not email:
            logger.warning(
                "Admin %s has no usable email; skipping it for account-request notices.",
                value_to_str(row.get("username", "")),
            )
            continue
        if email.casefold() in seen:
            continue
        seen.add(email.casefold())
        admins.append(email)
    return admins


def build_account_request_message(
    *,
    admins: list[str],
    username: str,
    display_name: str,
    requester_email: str,
    requested_at: str,
) -> EmailMessage | None:
    """One alert addressed to every admin, with the requester as Reply-To. None when no admins."""
    if not admins:
        return None
    sender, reply_to = _resolve_sender(requester_email)
    subject = f"{ACCOUNT_REQUEST_SIGNATURE} \u2013 {display_name} ({username})"
    review_url = f"{QUALITY_MATRIX_PUBLIC_URL}/admin/users"
    email_line = requester_email or "not provided"
    text_body = "\n".join(
        [
            "Hi Admin,",
            "",
            f"{display_name} ({username}) has requested a Quality Matrix account.",
            "",
            f"Email: {email_line}",
            f"Requested at: {requested_at}",
            "",
            f"Review pending accounts at: {review_url}",
            "",
            "Thank you.",
        ]
    ) + "\n"
    html_body = (
        "<p>Hi Admin,</p>"
        f"<p>{html.escape(display_name)} ({html.escape(username)}) has requested a "
        "Quality Matrix account.</p>"
        "<ul>"
        f"<li>Email: {html.escape(email_line)}</li>"
        f"<li>Requested at: {html.escape(requested_at)}</li>"
        "</ul>"
        f'<p>Review pending accounts at: <a href="{html.escape(review_url, quote=True)}">'
        f"{html.escape(review_url)}</a></p>"
        "<p>Thank you.</p>"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(admins)
    if reply_to:
        message["Reply-To"] = reply_to
    bcc_addresses = collect_admin_bcc_addresses(exclude=admins)
    if bcc_addresses:
        message["Bcc"] = ", ".join(bcc_addresses)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def notify_account_request(
    *,
    users: Iterable[Mapping[str, str]],
    username: str,
    display_name: str,
    requester_email: str,
    requested_at: str,
) -> None:
    """Background-task entry point: alerts every active admin. Never raises."""
    try:
        admins = collect_admin_addresses(users)
        message = build_account_request_message(
            admins=admins,
            username=username,
            display_name=display_name,
            requester_email=requester_email,
            requested_at=requested_at,
        )
    except Exception:
        logger.exception("Could not build the account-request notification for %s.", username)
        return
    if message is None:
        logger.warning(
            "Account-request notification for %s: no active admin with a usable email.", username
        )
        return
    logger.info(
        "Account-request notification for %s: %d admin recipient(s) via %s",
        username,
        len(admins),
        QUALITY_MATRIX_MAIL_TRANSPORT,
    )
    try:
        transport = _deliver(message)
    except Exception:
        logger.exception("Failed to send the account-request notification for %s.", username)
        return
    if transport != "log":
        logger.info(
            "Sent account-request notification for %s to %s via %s.",
            username,
            message["To"],
            transport,
        )


WATCH_EMAIL_SIGNATURE = "Quality Matrix change watch"


def build_watch_message(
    *, watch: Mapping[str, str], event: Mapping[str, object]
) -> EmailMessage | None:
    """One watch email for one change event; None when the recipient is unusable."""
    recipient = _recipient_address(value_to_str(watch.get("notify_email", "")))
    if not recipient:
        logger.warning(
            "Skipping change-watch %s: recipient %r is not in QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS.",
            value_to_str(watch.get("watch_id", "")),
            value_to_str(watch.get("notify_email", "")),
        )
        return None
    title = change_log.event_title(event)
    subject = f"[{WATCH_EMAIL_SIGNATURE}] {title}"
    lines = change_log.event_summary_lines(event)
    activity_url = f"{QUALITY_MATRIX_PUBLIC_URL}/admin/users?tab=activity"
    recorded_at = value_to_str(event.get("changed_at", ""))
    entity = (
        f"{value_to_str(event.get('entity_type', ''))} "
        f"{value_to_str(event.get('entity_id', ''))}"
    ).strip()
    text_body = "\n".join(
        [
            "A change matching your Quality Matrix watch rule was recorded.",
            "",
            f"Event: {title}",
            f"Recorded at: {recorded_at}",
            f"Entity: {entity}",
            "",
            "Changes:",
            *[f"  - {line}" for line in lines],
            "",
            f"Review the activity at: {activity_url}",
            "",
        ]
    )
    items_html = "".join(f"<li>{html.escape(line)}</li>" for line in lines)
    html_body = (
        "<p>A change matching your Quality Matrix watch rule was recorded.</p>"
        f"<p><strong>{html.escape(title)}</strong><br>"
        f"Recorded at {html.escape(recorded_at)}</p>"
        f"<ul>{items_html}</ul>"
        f'<p>Review the activity at: <a href="{html.escape(activity_url, quote=True)}">'
        f"{html.escape(activity_url)}</a></p>"
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = QUALITY_MATRIX_MAIL_FROM
    message["To"] = recipient
    bcc_addresses = collect_admin_bcc_addresses(exclude=[recipient])
    if bcc_addresses:
        message["Bcc"] = ", ".join(bcc_addresses)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def notify_watch_event(
    *, watch: Mapping[str, str], event: Mapping[str, object]
) -> str | None:
    """Send one change-watch email; returns the transport used, or None. Never raises."""
    try:
        message = build_watch_message(watch=watch, event=event)
    except Exception:
        logger.exception(
            "Could not build the change-watch notification for %s.",
            watch.get("watch_id", ""),
        )
        return None
    if message is None:
        return None
    try:
        transport = _deliver(message)
    except Exception as exc:
        _log_mail_event(
            event="change_watch",
            message=message,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT,
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )
        logger.exception(
            "Failed to send the change-watch notification for %s.",
            watch.get("watch_id", ""),
        )
        return None
    _log_mail_event(
        event="change_watch", message=message, transport=transport, status="sent"
    )
    if transport != "log":
        logger.info(
            "Sent change-watch notification %s to %s via %s.",
            watch.get("watch_id", ""),
            message["To"],
            transport,
        )
    return transport


TIMELINE_DUE_EVENT = "timeline_due"


def build_timeline_due_message(
    *,
    to_addresses: Iterable[str],
    submission_id: str,
    product_name: str,
    prodgroup3: str,
    implementation_stage: str,
    expected_completion_date: str,
    days_remaining: int,
    status: str,
) -> EmailMessage | None:
    """One "expected completion date is due" reminder; None when no recipient is usable."""
    recipients: list[str] = []
    seen: set[str] = set()
    for raw in to_addresses:
        email = _recipient_address(value_to_str(raw))
        if not email or email.casefold() in seen:
            continue
        seen.add(email.casefold())
        recipients.append(email)
    if not recipients:
        return None

    days_phrase = "today" if days_remaining <= 0 else f"in {days_remaining} day(s)"
    subject = (
        f"[Quality Matrix] Implementation timeline due {days_phrase} - "
        f"{product_name or 'Untitled'} ({prodgroup3 or 'n/a'})"
    )
    detail_url = (
        f"{QUALITY_MATRIX_PUBLIC_URL}/product-info?detail={quote(submission_id, safe='')}"
    )
    lines = [
        "The expected completion date of this Quality Matrix submission is due soon.",
        "",
        f"Product: {product_name or '-'}",
        f"ProdGroup3: {prodgroup3 or '-'}",
        f"Implementation stage: {implementation_stage or '-'}",
        f"Expected completion date: {expected_completion_date}",
        f"Days remaining: {days_remaining}",
        f"Status: {status or '-'}",
        "",
        f"Open the submission: {detail_url}",
        "",
    ]
    text_body = "\n".join(lines)
    rows_html = "".join(
        f"<tr><th align=\"left\">{html.escape(label)}</th><td>{html.escape(value or '-')}</td></tr>"
        for label, value in (
            ("Product", product_name),
            ("ProdGroup3", prodgroup3),
            ("Implementation stage", implementation_stage),
            ("Expected completion date", expected_completion_date),
            ("Days remaining", str(days_remaining)),
            ("Status", status),
        )
    )
    html_body = (
        "<p>The expected completion date of this Quality Matrix submission is due soon.</p>"
        f"<table>{rows_html}</table>"
        f'<p><a href="{html.escape(detail_url, quote=True)}">Open the submission</a></p>'
    )

    bcc = collect_bcc_addresses(exclude=recipients)
    bcc += collect_admin_bcc_addresses(exclude=[*recipients, *bcc])

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = QUALITY_MATRIX_MAIL_FROM
    message["To"] = ", ".join(recipients)
    if bcc:
        message["Bcc"] = ", ".join(bcc)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def notify_timeline_due(
    *,
    submission_id: str,
    cells: list[dict[str, str]],
    selected_modules: list[str],
    product_name: str,
    prodgroup3: str,
    implementation_stage: str,
    expected_completion_date: str,
    days_remaining: int,
    status: str,
    submitter_email: str = "",
    logged_at: str | None = None,
) -> str:
    """Send one expected-completion-date reminder; returns the MailLog status. Never raises."""
    try:
        recipients = collect_notification_recipients(cells, selected_modules)
        to_addresses = [display for display, _groups in recipients.values()]
        if submitter_email:
            to_addresses.append(submitter_email)
        message = build_timeline_due_message(
            to_addresses=to_addresses,
            submission_id=submission_id,
            product_name=product_name,
            prodgroup3=prodgroup3,
            implementation_stage=implementation_stage,
            expected_completion_date=expected_completion_date,
            days_remaining=days_remaining,
            status=status,
        )
    except Exception:
        logger.exception("Could not build the timeline due reminder for %s.", submission_id)
        _log_mail_event(
            event=TIMELINE_DUE_EVENT, submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error="could not build the mail", logged_at=logged_at,
        )
        return "failed"
    if message is None:
        logger.warning("Timeline due reminder for %s: no valid recipients.", submission_id)
        _log_mail_event(
            event=TIMELINE_DUE_EVENT, submission_id=submission_id,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="skipped",
            error="no valid recipients", logged_at=logged_at,
        )
        return "skipped"
    try:
        transport = _deliver(message)
    except Exception as exc:
        logger.exception("Failed to send the timeline due reminder for %s.", submission_id)
        _log_mail_event(
            event=TIMELINE_DUE_EVENT, submission_id=submission_id, message=message,
            transport=QUALITY_MATRIX_MAIL_TRANSPORT, status="failed",
            error=f"{type(exc).__name__}: {exc}", logged_at=logged_at,
        )
        return "failed"
    result = "sent" if transport != "log" else "logged"
    _log_mail_event(
        event=TIMELINE_DUE_EVENT, submission_id=submission_id, message=message,
        transport=transport, status=result, logged_at=logged_at,
    )
    return result


def _send_test(recipient: str) -> int:
    message = EmailMessage()
    message["Subject"] = "[Quality Matrix] Mail transport test"
    message["From"] = QUALITY_MATRIX_MAIL_FROM
    message["To"] = recipient
    message.set_content("This is a test message from the Quality Matrix backend. No action is needed.\n")
    host = f"{QUALITY_MATRIX_SMTP_HOST}:{QUALITY_MATRIX_SMTP_PORT}" if QUALITY_MATRIX_SMTP_HOST else "(none)"
    print(f"Transport: {QUALITY_MATRIX_MAIL_TRANSPORT}")
    print(f"SMTP host:port: {host}")
    try:
        transport = _deliver(message)
    except Exception as exc:
        print(f"Result: FAILED to send to {recipient}: {type(exc).__name__}: {exc}")
        return 1
    if transport == "log":
        print(f"Result: NOT sent to {recipient}; transport is log (see log output above).")
        return 1
    print(f"Result: sent to {recipient} via {transport}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send a Quality Matrix test email through the configured transport.")
    parser.add_argument("--test-to", required=True, metavar="EMAIL", help="recipient address")
    args = parser.parse_args(argv)
    recipient = _valid_address(args.test_to)
    if not recipient:
        print(f"Result: invalid recipient address: {args.test_to}")
        return 1
    return _send_test(recipient)


if __name__ == "__main__":
    sys.exit(main())
