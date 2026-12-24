"""Microsoft Entra ID single sign-on (OIDC auth-code + PKCE, confidential client, single tenant).

The backend is stateless between /auth/sso/start and /auth/sso/callback: the MSAL auth-code
flow (state, nonce, PKCE verifier) travels to the browser inside an HMAC-signed, short-lived
``flow_token`` and comes back with the redirect parameters. Success issues the same signed
token as password login (``app.auth.issue_token``).
"""

import base64
import hashlib
import hmac
import json
import logging
import re
import threading
import time

from fastapi import HTTPException

from app import auth, config
from app.io.concurrency import locked_files
from app.io.csv_excel import value_to_str
from app.services.change_log import FieldChange, new_request_id, record_changes

logger = logging.getLogger(__name__)

FLOW_TTL_SECONDS = 600
_FLOW_KEY_LABEL = b"entra-sso-flow-v1"
_SAFE_NEXT = re.compile(r"/(?![/\\])[A-Za-z0-9\-._~/?=&%#]*")
_USERNAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789._-")

_app_lock = threading.Lock()
_app_cache: dict[str, object] = {}


class SsoError(Exception):
    """Sign-in could not complete. ``code`` is the public error code.

    ``notify`` carries notify_account_request kwargs when a pending account was just created,
    so the router can alert admins after the user-store lock is released.
    """

    def __init__(self, code: str, notify: dict | None = None):
        super().__init__(code)
        self.code = code
        self.notify = notify


# --- MSAL client -----------------------------------------------------------------------------


def _get_app():
    settings = (
        config.ENTRA_TENANT_ID,
        config.ENTRA_CLIENT_ID,
        config.ENTRA_CLIENT_SECRET,
    )
    with _app_lock:
        cached = _app_cache.get("app")
        if cached is not None and _app_cache.get("settings") == settings:
            return cached
        import msal  # imported lazily so the backend runs without SSO configured

        client = msal.ConfidentialClientApplication(
            config.ENTRA_CLIENT_ID,
            client_credential=config.ENTRA_CLIENT_SECRET,
            authority=f"https://login.microsoftonline.com/{config.ENTRA_TENANT_ID}",
            timeout=10,
        )
        _app_cache.update(app=client, settings=settings)
        return client


# --- Signed flow token -----------------------------------------------------------------------


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text.encode("ascii") + b"=" * (-len(text) % 4))


def _flow_key() -> bytes:
    return hmac.new(auth.TOKEN_SECRET, _FLOW_KEY_LABEL, hashlib.sha256).digest()


def _sign_flow(flow: dict, next_path: str) -> str:
    payload = json.dumps(
        {"flow": flow, "next": next_path, "exp": int(time.time()) + FLOW_TTL_SECONDS},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    encoded = _b64e(payload)
    signature = hmac.new(_flow_key(), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64e(signature)}"


def _verify_flow(flow_token: str) -> tuple[dict, str]:
    try:
        encoded, signature_text = str(flow_token).split(".", 1)
        expected = hmac.new(_flow_key(), encoded.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64d(signature_text), expected):
            raise ValueError("bad signature")
        data = json.loads(_b64d(encoded))
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("flow"), dict)
            or int(data.get("exp", 0)) <= int(time.time())
        ):
            raise ValueError("expired or malformed")
        return data["flow"], safe_next(str(data.get("next", "/")))
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        raise SsoError("sso_state_invalid") from None


def safe_next(value: object) -> str:
    """Same-origin relative path only; anything else (or an API path) becomes '/'."""
    text = value if isinstance(value, str) else ""
    if (
        not text
        or len(text) > 512
        or text.startswith("/api")
        or not _SAFE_NEXT.fullmatch(text)
    ):
        return "/"
    return text


def start(next_path: str | None) -> dict[str, str]:
    try:
        flow = _get_app().initiate_auth_code_flow(
            scopes=["email"],
            redirect_uri=config.ENTRA_REDIRECT_URI,
            response_mode="query",
            prompt="select_account",
        )
    except Exception as exc:
        logger.warning(
            "Entra SSO start failed: %s: %s", type(exc).__name__, str(exc)[:200]
        )
        raise SsoError("sso_failed") from None
    auth_url = flow.pop("auth_uri", "") if isinstance(flow, dict) else ""
    if not auth_url:
        logger.warning("Entra SSO start failed: no auth_uri")
        raise SsoError("sso_failed")
    return {"auth_url": auth_url, "flow_token": _sign_flow(flow, safe_next(next_path))}


# --- Account mapping -------------------------------------------------------------------------


def _reserved_usernames() -> frozenset[str]:
    names = {auth.GUEST_USERNAME}
    admin_name = auth.normalize_username(config.QUALITY_MATRIX_ADMIN_USERNAME)
    if admin_name:
        names.add(admin_name)
    return frozenset(names)


def _clean(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _valid_email(value: object) -> str:
    text = _clean(value)
    if not text:
        return ""
    try:
        return auth.validate_email(text)
    except HTTPException:
        return ""


def _is_member_account(claims: dict) -> bool:
    acct = claims.get("acct")
    is_member = (isinstance(acct, int) and not isinstance(acct, bool) and acct == 0) or acct == "0"
    if not is_member:
        return False
    idp = _clean(claims.get("idp"))
    if idp and idp != _clean(claims.get("iss")):
        return False
    return not any(
        "#EXT#" in _clean(claims.get(key)).upper()
        for key in ("preferred_username", "upn")
    )


def _username_base(email: str, preferred: str) -> str:
    source = email.split("@", 1)[0] if email else preferred.split("@", 1)[0]
    base = "".join(
        char if char in _USERNAME_CHARS else "-" for char in source.strip().lower()
    )[:32]
    base = base.lstrip("-._") or "user"
    return base.ljust(3, "0")


def _unique_username(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    counter = 2
    while True:
        suffix = str(counter)
        candidate = base[: 32 - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
        counter += 1


def _status_error(row: dict[str, str]) -> SsoError:
    return SsoError("account_pending" if row.get("status") == "pending" else "account_disabled")


def _map_account(claims: dict, oid: str) -> tuple[dict[str, str], SsoError | None]:
    """Resolve (or create) the local row for this Entra identity.

    Returns (row, error). error is None only for an active account that may sign in.
    Runs entirely under one Users.csv lock so link/create cannot race a concurrent sign-in.
    """
    reserved = _reserved_usernames()
    email = _valid_email(claims.get("email"))
    preferred = _clean(claims.get("preferred_username"))
    with locked_files(auth.USER_FILE):
        rows = auth._read_csv(auth.USER_FILE, auth.USER_HEADERS)
        candidates = [
            row
            for row in rows
            if auth.normalize_username(row.get("username", "")) not in reserved
        ]

        # (a) Already linked to this Entra object id.
        row = next((r for r in candidates if _clean(r.get("entra_oid")) == oid), None)
        if row is not None:
            return row, None if row.get("status") == "active" else _status_error(row)

        # (b) Match an existing local account by verified-looking email (member accounts only).
        if email and _is_member_account(claims) and config.is_allowed_email_domain(email):
            matches = [
                r
                for r in candidates
                if value_to_str(r.get("email", "")).strip().casefold() == email.casefold()
            ]
            if len(matches) > 1:
                raise SsoError("sso_ambiguous_email")
            if matches:
                row = matches[0]
                if _clean(row.get("entra_oid")):
                    # Bound to a different Entra identity: never hand it over.
                    raise SsoError("sso_ambiguous_email")
                if row.get("status") != "active":
                    return row, _status_error(row)
                row["entra_oid"] = oid
                row["password_hash"] = ""  # the account becomes Microsoft-only
                auth._write_users(rows)
                record_changes(
                    username=row["username"],
                    role=auth.normalize_role(row.get("role")),
                    entity_type="user",
                    entity_id=row["username"],
                    ticket_label=row["username"],
                    action="sso_link",
                    request_id=new_request_id(),
                    changes=[FieldChange("entra_oid", action="sso_link")],
                )
                return row, None

        # (c) Unknown identity: file a pending account request for an admin to approve.
        taken = {auth.normalize_username(r.get("username", "")) for r in rows} | set(reserved)
        username = _unique_username(_username_base(email, preferred), taken)
        try:
            display_name = auth.validate_display_name(_clean(claims.get("name")))
        except HTTPException:
            display_name = username
        row_email = email or _valid_email(preferred)
        if row_email and not (email or config.is_allowed_email_domain(row_email)):
            row_email = ""
        if row_email and any(
            value_to_str(r.get("email", "")).strip().casefold() == row_email.casefold()
            for r in rows
        ):
            row_email = ""
        row = {
            "username": username,
            "display_name": display_name,
            "email": row_email,
            "password_hash": "",
            "role": auth.ROLE_VIEWER,
            "status": "pending",
            "created_at": auth.timestamp_now(),
            "decided_by": "",
            "decided_at": "",
            "entra_oid": oid,
        }
        rows.append(row)
        auth._write_users(rows)
        notify = {
            "users": [dict(r) for r in rows],
            "username": row["username"],
            "display_name": row["display_name"],
            "requester_email": row["email"],
            "requested_at": row["created_at"],
        }
    return row, SsoError("sso_request_created", notify=notify)


def complete(flow_token: str, params: dict[str, str]) -> dict:
    """Finish the redirect: validate state, exchange the code, map the account, issue a token.

    Raises SsoError with one of: sso_state_invalid, sso_failed, sso_ambiguous_email,
    sso_request_created, account_pending, account_disabled.
    """
    flow, next_path = _verify_flow(flow_token)
    try:
        result = _get_app().acquire_token_by_auth_code_flow(flow, params)
    except Exception as exc:  # msal raises ValueError on state mismatch, requests errors, ...
        logger.warning("Entra SSO exchange failed: %s", type(exc).__name__)
        raise SsoError("sso_failed") from None
    if not isinstance(result, dict) or "error" in result:
        logger.warning(
            "Entra SSO rejected: %s",
            result.get("error", "unknown") if isinstance(result, dict) else "unknown",
        )
        raise SsoError("sso_failed")
    claims = result.get("id_token_claims")
    if not isinstance(claims, dict):
        raise SsoError("sso_failed")
    tid = _clean(claims.get("tid"))
    oid = _clean(claims.get("oid"))
    if not oid or tid.casefold() != config.ENTRA_TENANT_ID.casefold():
        logger.warning("Entra SSO rejected: tenant or object id claim mismatch")
        raise SsoError("sso_failed")

    row, error = _map_account(claims, oid)
    if error is not None:
        raise error
    token, expires_at = auth.issue_token(row["username"])
    return {
        "token": token,
        "expires_at": expires_at,
        "user": auth.public_user(row),
        "next": next_path,
    }
