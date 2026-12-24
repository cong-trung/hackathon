"""Environment loading and app-wide settings."""

import logging
import os
import secrets
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env_file(BACKEND_ROOT / ".env.production")

DATA_DIR = Path(os.getenv("QUALITY_MATRIX_DATA_DIR", "data"))
# Review evidence files land in one folder per product; defaults to the team share.
EVIDENCE_DIR = Path(
    os.getenv(
        "QUALITY_MATRIX_EVIDENCE_DIR",
        r"\\VNATSHFS.intel.com\VNATAnalysis$\MAOATM\VN\Applications\TE\Quality\Matrix-Evidence",
    )
)
QUALITY_MATRIX_AUTH_SECRET = os.getenv("QUALITY_MATRIX_AUTH_SECRET", "").strip()
if QUALITY_MATRIX_AUTH_SECRET and len(QUALITY_MATRIX_AUTH_SECRET) < 32:
    raise ValueError(
        "QUALITY_MATRIX_AUTH_SECRET must be at least 32 characters when set."
    )
# True only when the operator supplied the secret; the random fallback below does not count.
AUTH_SECRET_EXPLICIT = bool(QUALITY_MATRIX_AUTH_SECRET)
if not QUALITY_MATRIX_AUTH_SECRET:
    QUALITY_MATRIX_AUTH_SECRET = secrets.token_urlsafe(48)
    logging.getLogger(__name__).warning(
        "QUALITY_MATRIX_AUTH_SECRET is unset; authentication tokens will reset on restart."
    )
try:
    QUALITY_MATRIX_TOKEN_TTL_HOURS = max(
        1, int(os.getenv("QUALITY_MATRIX_TOKEN_TTL_HOURS", "12"))
    )
except ValueError:
    QUALITY_MATRIX_TOKEN_TTL_HOURS = 12
QUALITY_MATRIX_ADMIN_USERNAME = os.getenv("QUALITY_MATRIX_ADMIN_USERNAME", "").strip()
QUALITY_MATRIX_ADMIN_PASSWORD = os.getenv("QUALITY_MATRIX_ADMIN_PASSWORD", "")

# Microsoft Entra ID single sign-on (OIDC auth-code + PKCE, confidential client, single tenant).
ENTRA_TENANT_ID = os.getenv("ENTRA_TENANT_ID", "").strip()
ENTRA_CLIENT_ID = os.getenv("ENTRA_CLIENT_ID", "").strip()
ENTRA_CLIENT_SECRET = os.getenv("ENTRA_CLIENT_SECRET", "").strip()
ENTRA_REDIRECT_URI = os.getenv("ENTRA_REDIRECT_URI", "").strip()
_sso_mode = os.getenv("QUALITY_MATRIX_SSO_ENABLED", "auto").strip().lower() or "auto"
if _sso_mode not in {"auto", "true", "false"}:
    logging.getLogger(__name__).warning(
        "Unknown QUALITY_MATRIX_SSO_ENABLED=%r; using auto.", _sso_mode
    )
    _sso_mode = "auto"
QUALITY_MATRIX_SSO_MODE = _sso_mode
_sso_configured = all(
    (ENTRA_TENANT_ID, ENTRA_CLIENT_ID, ENTRA_CLIENT_SECRET, ENTRA_REDIRECT_URI)
)
SSO_ENABLED = (
    _sso_configured and QUALITY_MATRIX_SSO_MODE != "false" and AUTH_SECRET_EXPLICIT
)
if QUALITY_MATRIX_SSO_MODE == "true" and not SSO_ENABLED:
    logging.getLogger(__name__).warning(
        "QUALITY_MATRIX_SSO_ENABLED=true but SSO is disabled: set ENTRA_TENANT_ID, "
        "ENTRA_CLIENT_ID, ENTRA_CLIENT_SECRET, ENTRA_REDIRECT_URI and QUALITY_MATRIX_AUTH_SECRET."
    )
elif SSO_ENABLED:
    from urllib.parse import urlsplit as _urlsplit

    _redirect = _urlsplit(ENTRA_REDIRECT_URI)
    if _redirect.scheme != "https" and _redirect.hostname not in {"localhost", "127.0.0.1"}:
        logging.getLogger(__name__).warning(
            "ENTRA_REDIRECT_URI is not https; Entra ID requires https outside localhost."
        )
ALLOWED_ORIGINS = [
    x.strip()
    for x in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000"
    ).split(",")
]
QUALITY_MATRIX_TRUSTED_PROXIES = frozenset(
    value.strip()
    for value in os.getenv("QUALITY_MATRIX_TRUSTED_PROXIES", "127.0.0.1,::1").split(",")
    if value.strip()
)
QUALITY_MATRIX_PUBLIC_URL = os.getenv(
    "QUALITY_MATRIX_PUBLIC_URL", "http://localhost:5173"
).strip().rstrip("/")
QUALITY_MATRIX_MAIL_ENABLED = os.getenv("QUALITY_MATRIX_MAIL_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
QUALITY_MATRIX_MAIL_FROM = os.getenv("QUALITY_MATRIX_MAIL_FROM", "ba-chu-YP@intel.com").strip()
# Comma-separated addresses always BCC'd on final-submission mail, on top of the To recipients.
QUALITY_MATRIX_MAIL_BCC = tuple(
    address.strip()
    for address in os.getenv("QUALITY_MATRIX_MAIL_BCC", "anh.minh.phan@intel.com").split(",")
    if address.strip()
)
# Only recipients in these domains receive notifications (comma-separated, case-insensitive).
# Always Cc'd on final-submission mail; the ICMPCS working group checks the NPI set up.
QUALITY_MATRIX_MAIL_CC = tuple(
    address.strip()
    for address in os.getenv(
        "QUALITY_MATRIX_MAIL_CC", "vnat.ted.icm.pcs.wg@intel.com"
    ).split(",")
    if address.strip()
)
# Always BCC'd on submission mail, on top of the email of every active admin account. BCC keeps
# the admin copies hidden, so the submitter can never edit or drop them.
QUALITY_MATRIX_MAIL_ADMIN_BCC = tuple(
    address.strip()
    for address in os.getenv(
        "QUALITY_MATRIX_MAIL_ADMIN_BCC",
        "cong.trung.nguyen@intel.com,hoang.viet.dang@intel.com",
    ).split(",")
    if address.strip()
)
QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS = frozenset(
    domain.strip().lower().lstrip("@")
    for domain in os.getenv("QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS", "intel.com").split(",")
    if domain.strip()
)

# Daily "expected completion date" (QS timeline) reminders: one mail per due ticket per day
# while the date is within QUALITY_MATRIX_DUE_REMINDER_DAYS days (0 = due today).
QUALITY_MATRIX_DUE_REMINDER_ENABLED = os.getenv(
    "QUALITY_MATRIX_DUE_REMINDER_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
try:
    QUALITY_MATRIX_DUE_REMINDER_DAYS = max(
        0, int(os.getenv("QUALITY_MATRIX_DUE_REMINDER_DAYS", "7"))
    )
except ValueError:
    QUALITY_MATRIX_DUE_REMINDER_DAYS = 7
try:
    QUALITY_MATRIX_DUE_REMINDER_CHECK_INTERVAL_SECONDS = max(
        60, int(os.getenv("QUALITY_MATRIX_DUE_REMINDER_CHECK_INTERVAL_SECONDS", "3600"))
    )
except ValueError:
    QUALITY_MATRIX_DUE_REMINDER_CHECK_INTERVAL_SECONDS = 3600
QUALITY_MATRIX_DUE_REMINDER_STATUSES = frozenset(
    part.strip().lower()
    for part in os.getenv(
        "QUALITY_MATRIX_DUE_REMINDER_STATUSES", "draft,waiting_me,final"
    ).split(",")
    if part.strip()
)


def is_allowed_email_domain(address: str) -> bool:
    """True when the address domain equals or is a subdomain of an allowed mail domain."""
    domain = address.rsplit("@", 1)[-1].casefold()
    return any(
        domain == allowed or domain.endswith(f".{allowed}")
        for allowed in QUALITY_MATRIX_MAIL_ALLOWED_DOMAINS
    )


QUALITY_MATRIX_SMTP_HOST = os.getenv("QUALITY_MATRIX_SMTP_HOST", "").strip()
try:
    QUALITY_MATRIX_SMTP_PORT = int(os.getenv("QUALITY_MATRIX_SMTP_PORT", "25"))
except ValueError:
    QUALITY_MATRIX_SMTP_PORT = 25
QUALITY_MATRIX_SMTP_STARTTLS = os.getenv("QUALITY_MATRIX_SMTP_STARTTLS", "false").strip().lower() in {"1", "true", "yes", "on"}
QUALITY_MATRIX_SMTP_USERNAME = os.getenv("QUALITY_MATRIX_SMTP_USERNAME", "").strip()
QUALITY_MATRIX_SMTP_PASSWORD = os.getenv("QUALITY_MATRIX_SMTP_PASSWORD", "")

# SMTP only: notifications must never leave through a personal Outlook mailbox, not even on a
# local/dev box. With no relay configured the message is logged instead of sent.
_MAIL_TRANSPORTS = frozenset({"smtp", "log"})
_mail_transport_env = os.getenv("QUALITY_MATRIX_MAIL_TRANSPORT", "").strip().lower()
if _mail_transport_env == "outlook":
    logging.getLogger(__name__).warning(
        "QUALITY_MATRIX_MAIL_TRANSPORT=outlook is no longer supported; using SMTP."
    )
    _mail_transport_env = ""
elif _mail_transport_env and _mail_transport_env not in _MAIL_TRANSPORTS:
    logging.getLogger(__name__).warning(
        "Unknown QUALITY_MATRIX_MAIL_TRANSPORT=%r; using the default transport.",
        _mail_transport_env,
    )
    _mail_transport_env = ""
if not QUALITY_MATRIX_MAIL_ENABLED:
    QUALITY_MATRIX_MAIL_TRANSPORT = "log"
elif _mail_transport_env:
    QUALITY_MATRIX_MAIL_TRANSPORT = _mail_transport_env
elif QUALITY_MATRIX_SMTP_HOST:
    QUALITY_MATRIX_MAIL_TRANSPORT = "smtp"
else:
    QUALITY_MATRIX_MAIL_TRANSPORT = "log"
if QUALITY_MATRIX_MAIL_TRANSPORT == "smtp" and not QUALITY_MATRIX_SMTP_HOST:
    logging.getLogger(__name__).warning(
        "QUALITY_MATRIX_MAIL_TRANSPORT=smtp but QUALITY_MATRIX_SMTP_HOST is empty; emails will be logged only."
    )
