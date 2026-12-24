"""Tests for Microsoft Entra ID SSO (/auth/sso/*) with a fake MSAL application."""

import csv
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault(
    "QUALITY_MATRIX_AUTH_SECRET", "test-auth-secret-at-least-thirty-two-characters"
)

TENANT_ID = "11111111-1111-1111-1111-111111111111"
CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-client-secret"
REDIRECT_URI = "https://matrix.test/auth/sso/callback"
ADMIN_USERNAME = "rootadmin"
ADMIN_PASSWORD = "root-admin-password"


class FakeMsalApp:
    """Stands in for msal.ConfidentialClientApplication."""

    def __init__(self):
        self.result = {"error": "invalid_grant"}
        self.flow_calls = []
        self.exchange_calls = []

    def initiate_auth_code_flow(self, *, scopes, redirect_uri, response_mode, prompt):
        self.flow_calls.append(
            {
                "scopes": scopes,
                "redirect_uri": redirect_uri,
                "response_mode": response_mode,
                "prompt": prompt,
            }
        )
        return {
            "state": "state-123",
            "nonce": "nonce-123",
            "code_verifier": "verifier-123",
            "redirect_uri": redirect_uri,
            "scope": "openid profile email",
            "auth_uri": (
                f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/authorize"
                "?client_id=test-client-id&state=state-123"
            ),
        }

    def acquire_token_by_auth_code_flow(self, flow, params):
        self.exchange_calls.append((flow, params))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _claims(oid="oid-1", email="user@intel.com", name="Test User", **extra):
    claims = {
        "tid": TENANT_ID,
        "oid": oid,
        "acct": 0,
        "email": email,
        "preferred_username": email,
        "name": name,
    }
    claims.update(extra)
    return claims


def _user_row(username, *, role="viewer", status="active", email="", password_hash="", entra_oid=""):
    return {
        "username": username,
        "display_name": username.title(),
        "email": email,
        "password_hash": password_hash,
        "role": role,
        "status": status,
        "created_at": "2026-01-01T00:00:00Z",
        "decided_by": "",
        "decided_at": "",
        "entra_oid": entra_oid,
    }


def _write_users_file(path, rows, headers):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _read_users_file(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


class SsoEnv:
    def __init__(self, client, fake, data_dir, user_file, admin_row, auth_module):
        self.client = client
        self.fake = fake
        self.data_dir = data_dir
        self.user_file = user_file
        self.admin_row = admin_row
        self.auth = auth_module

    def write_users(self, *rows):
        _write_users_file(
            self.user_file, (self.admin_row, *rows), self.auth.USER_HEADERS
        )

    def read_users(self):
        return _read_users_file(self.user_file)


@pytest.fixture
def env(monkeypatch):
    temp_root = Path(tempfile.mkdtemp(prefix="thematrix-sso-tests-"))
    data_dir = temp_root / "data"
    (data_dir / "Auth").mkdir(parents=True, exist_ok=True)
    user_file = data_dir / "Auth" / "Users.csv"

    # Point DATA_DIR at the temp dir before first import so even a standalone run is isolated.
    monkeypatch.setenv("QUALITY_MATRIX_DATA_DIR", str(data_dir))

    import app.auth as auth
    import app.config as config
    import app.io.concurrency as concurrency
    import app.io.generic_csv as generic_csv
    import app.routers.auth as auth_router
    import app.services.sso as sso
    from app.main import app

    fake = FakeMsalApp()

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(concurrency, "DATA_DIR", data_dir)
    monkeypatch.setattr(generic_csv, "DATA_DIR", data_dir)
    monkeypatch.setattr(auth, "USER_FILE", user_file)
    monkeypatch.setattr(auth, "AUDIT_FILE", data_dir / "Auth" / "AuditLog.csv")
    monkeypatch.setattr(auth_router, "USER_FILE", user_file, raising=False)

    monkeypatch.setattr(config, "SSO_ENABLED", True)
    monkeypatch.setattr(config, "ENTRA_TENANT_ID", TENANT_ID)
    monkeypatch.setattr(config, "ENTRA_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "ENTRA_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setattr(config, "ENTRA_REDIRECT_URI", REDIRECT_URI)
    monkeypatch.setattr(config, "QUALITY_MATRIX_ADMIN_USERNAME", ADMIN_USERNAME)
    monkeypatch.setattr(
        sso,
        "_app_cache",
        {"app": fake, "settings": (TENANT_ID, CLIENT_ID, CLIENT_SECRET)},
    )

    with auth_router._LOGIN_FAILURES_LOCK:
        auth_router._LOGIN_FAILURES.clear()

    admin_row = _user_row(
        ADMIN_USERNAME,
        role="admin",
        email="rootadmin@intel.com",
        password_hash=auth.hash_password(ADMIN_PASSWORD),
    )
    sso_env = SsoEnv(TestClient(app), fake, data_dir, user_file, admin_row, auth)
    sso_env.write_users()
    yield sso_env
    sso_env.client.close()
    shutil.rmtree(temp_root, ignore_errors=True)


def _login(client, username, password):
    return client.post(
        "/auth/login", json={"username": username, "password": password}
    )


def _start(client, next_path="/"):
    response = client.get("/auth/sso/start", params={"next": next_path})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["auth_url"].startswith("https://login.microsoftonline.com/")
    assert body["flow_token"]
    return body["flow_token"]


def _callback(client, flow_token, params=None):
    return client.post(
        "/auth/sso/callback",
        json={
            "flow_token": flow_token,
            "params": params or {"code": "auth-code-123", "state": "state-123"},
        },
    )


def test_start_disabled_returns_404_sso_disabled(env, monkeypatch):
    import app.config as config

    monkeypatch.setattr(config, "SSO_ENABLED", False)
    assert env.client.get("/auth/sso/config").json() == {"enabled": False}
    response = env.client.get("/auth/sso/start")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "sso_disabled"


def test_unknown_member_creates_pending_request_once(env):
    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-new", email="new.person@intel.com", name="New Person"
        )
    }
    flow_token = _start(env.client)

    first = _callback(env.client, flow_token)
    assert first.status_code == 403
    assert first.json()["detail"]["code"] == "sso_request_created"

    created = [row for row in env.read_users() if row["entra_oid"] == "oid-new"]
    assert len(created) == 1
    assert created[0]["status"] == "pending"
    assert created[0]["role"] == "viewer"
    assert created[0]["email"] == "new.person@intel.com"
    assert created[0]["password_hash"] == ""

    second = _callback(env.client, flow_token)
    assert second.status_code == 403
    assert second.json()["detail"]["code"] == "account_pending"
    again = [row for row in env.read_users() if row["entra_oid"] == "oid-new"]
    assert len(again) == 1
    assert again[0]["username"] == created[0]["username"]


def test_active_email_match_links_account_and_disables_password_login(env):
    alice_password = "alice-local-password"
    alice = _user_row(
        "alice",
        email="alice@intel.com",
        password_hash=env.auth.hash_password(alice_password),
    )
    env.write_users(alice)
    assert _login(env.client, "alice", alice_password).status_code == 200

    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-alice", email="alice@intel.com", name="Alice Intel"
        )
    }
    response = _callback(env.client, _start(env.client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["username"] == "alice"
    assert body["next"] == "/"
    assert body["expires_at"]

    row = next(r for r in env.read_users() if r["username"] == "alice")
    assert row["entra_oid"] == "oid-alice"
    assert row["password_hash"] == ""

    relogin = _login(env.client, "alice", alice_password)
    assert relogin.status_code == 401
    assert relogin.json()["detail"]["code"] == "invalid_credentials"

    me = env.client.get(
        "/auth/me", headers={"Authorization": f"Bearer {body['token']}"}
    )
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "alice"


def test_linked_oid_login_hides_sensitive_fields(env):
    env.write_users(
        _user_row("linked1", email="linked@intel.com", entra_oid="oid-linked")
    )
    env.fake.result = {
        "id_token_claims": _claims(oid="oid-linked", email="linked@intel.com")
    }
    response = _callback(env.client, _start(env.client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["username"] == "linked1"
    assert "entra_oid" not in body["user"]
    assert "password_hash" not in body["user"]

    me = env.client.get(
        "/auth/me", headers={"Authorization": f"Bearer {body['token']}"}
    )
    assert me.status_code == 200
    assert "entra_oid" not in me.text
    assert "password_hash" not in me.text

    admin = _login(env.client, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert admin.status_code == 200
    users = env.client.get(
        "/auth/users",
        headers={"Authorization": f"Bearer {admin.json()['token']}"},
    )
    assert users.status_code == 200
    assert any(user["username"] == "linked1" for user in users.json()["users"])
    assert "entra_oid" not in users.text
    assert "password_hash" not in users.text


def test_invalid_flow_msal_error_and_wrong_tenant_are_rejected(env):
    flow_token = _start(env.client)
    payload, signature = flow_token.split(".", 1)
    tampered = _callback(env.client, f"{payload}x.{signature}")
    assert tampered.status_code == 400
    assert tampered.json()["detail"]["code"] == "sso_state_invalid"

    env.fake.result = {"error": "invalid_grant", "error_description": "expired"}
    failed = _callback(env.client, _start(env.client))
    assert failed.status_code == 400
    assert failed.json()["detail"]["code"] == "sso_failed"

    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-wrong-tenant",
            tid="22222222-2222-2222-2222-222222222222",
        )
    }
    wrong_tenant = _callback(env.client, _start(env.client))
    assert wrong_tenant.status_code == 400
    assert wrong_tenant.json()["detail"]["code"] == "sso_failed"

    env.fake.result = ValueError("state mismatch")
    raised = _callback(env.client, _start(env.client))
    assert raised.status_code == 400
    assert raised.json()["detail"]["code"] == "sso_failed"


@pytest.mark.parametrize(
    "claims_extra",
    [
        {"acct": 1},
        {"preferred_username": "victim_intel.com#EXT#@contoso.onmicrosoft.com"},
    ],
)
def test_guest_or_external_identity_never_links_existing_account(env, claims_extra):
    victim_password = "victim-local-password"
    victim = _user_row(
        "victim",
        email="victim@intel.com",
        password_hash=env.auth.hash_password(victim_password),
    )
    env.write_users(victim)

    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-guest", email="victim@intel.com", **claims_extra
        )
    }
    response = _callback(env.client, _start(env.client))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "sso_request_created"

    rows = env.read_users()
    victim_row = next(r for r in rows if r["username"] == "victim")
    assert victim_row["entra_oid"] == ""
    assert victim_row["password_hash"] == victim["password_hash"]
    assert _login(env.client, "victim", victim_password).status_code == 200

    linked = [r for r in rows if r["entra_oid"] == "oid-guest"]
    assert len(linked) == 1
    assert linked[0]["username"] != "victim"
    assert linked[0]["status"] == "pending"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("/product-info", "/product-info"),
        ("/product-info?tab=2", "/product-info?tab=2"),
        ("//evil.com", "/"),
        ("/\\evil.com", "/"),
        ("/\t/evil.com", "/"),
        ("/\\t/evil.com", "/"),
        ("/api/x", "/"),
        ("/api", "/"),
        ("https://evil.com", "/"),
        ("", "/"),
    ],
)
def test_safe_next(env, raw, expected):
    from app.services import sso

    assert sso.safe_next(raw) == expected


def test_next_round_trips_through_flow(env):
    env.write_users(
        _user_row("linked1", email="linked@intel.com", entra_oid="oid-linked")
    )
    env.fake.result = {
        "id_token_claims": _claims(oid="oid-linked", email="linked@intel.com")
    }
    good = _callback(env.client, _start(env.client, next_path="/product-info"))
    assert good.status_code == 200, good.text
    assert good.json()["next"] == "/product-info"

    bad = _callback(env.client, _start(env.client, next_path="//evil.com"))
    assert bad.status_code == 200, bad.text
    assert bad.json()["next"] == "/"


def test_missing_acct_claim_does_not_link_existing_account(env):
    alice_password = "alice-local-password"
    alice = _user_row(
        "alice",
        email="alice@intel.com",
        password_hash=env.auth.hash_password(alice_password),
    )
    env.write_users(alice)
    claims = _claims(oid="oid-no-acct", email="alice@intel.com")
    claims.pop("acct")
    env.fake.result = {"id_token_claims": claims}

    response = _callback(env.client, _start(env.client))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "sso_request_created"

    rows = env.read_users()
    row = next(r for r in rows if r["username"] == "alice")
    assert row["entra_oid"] == ""
    assert row["password_hash"] == alice["password_hash"]
    assert _login(env.client, "alice", alice_password).status_code == 200
    pending = [r for r in rows if r["entra_oid"] == "oid-no-acct"]
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"
    assert pending[0]["username"] != "alice"


def test_mismatched_idp_claim_does_not_link_existing_account(env):
    alice_password = "alice-local-password"
    alice = _user_row(
        "alice",
        email="alice@intel.com",
        password_hash=env.auth.hash_password(alice_password),
    )
    env.write_users(alice)
    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-idp",
            email="alice@intel.com",
            iss=f"https://login.microsoftonline.com/{TENANT_ID}/v2.0",
            idp="https://sts.windows.net/22222222-2222-2222-2222-222222222222/",
        )
    }

    response = _callback(env.client, _start(env.client))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "sso_request_created"

    row = next(r for r in env.read_users() if r["username"] == "alice")
    assert row["entra_oid"] == ""
    assert row["password_hash"] == alice["password_hash"]


def test_ambiguous_email_blocks_linking(env):
    password_hash = env.auth.hash_password("shared-password")
    env.write_users(
        _user_row("one", email="shared@intel.com", password_hash=password_hash),
        _user_row("two", email="shared@intel.com", password_hash=password_hash),
    )
    env.fake.result = {
        "id_token_claims": _claims(oid="oid-amb", email="shared@intel.com")
    }

    response = _callback(env.client, _start(env.client))
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "sso_ambiguous_email"

    rows = env.read_users()
    for name in ("one", "two"):
        row = next(r for r in rows if r["username"] == name)
        assert row["entra_oid"] == ""
        assert row["password_hash"] == password_hash
    assert not any(r["entra_oid"] == "oid-amb" for r in rows)


def test_email_bound_to_other_identity_blocks_linking(env):
    password_hash = env.auth.hash_password("bound-password")
    env.write_users(
        _user_row(
            "bound",
            email="bound@intel.com",
            password_hash=password_hash,
            entra_oid="oid-other",
        )
    )
    env.fake.result = {
        "id_token_claims": _claims(oid="oid-new", email="bound@intel.com")
    }

    response = _callback(env.client, _start(env.client))
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "sso_ambiguous_email"

    row = next(r for r in env.read_users() if r["username"] == "bound")
    assert row["entra_oid"] == "oid-other"
    assert row["password_hash"] == password_hash


def test_legacy_users_file_without_entra_oid_is_upgraded_on_link(env):
    legacy_headers = [h for h in env.auth.USER_HEADERS if h != "entra_oid"]
    alice = _user_row(
        "alice",
        email="alice@intel.com",
        role="ti",
        password_hash=env.auth.hash_password("legacy-password"),
    )
    _write_users_file(env.user_file, (env.admin_row, alice), legacy_headers)
    with env.user_file.open(encoding="utf-8-sig", newline="") as source:
        assert "entra_oid" not in next(csv.reader(source))

    env.fake.result = {
        "id_token_claims": _claims(oid="oid-legacy", email="alice@intel.com")
    }
    response = _callback(env.client, _start(env.client))
    assert response.status_code == 200, response.text
    assert response.json()["user"]["username"] == "alice"

    with env.user_file.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        fieldnames = reader.fieldnames
        rows = list(reader)
    assert "entra_oid" in fieldnames
    row = next(r for r in rows if r["username"] == "alice")
    assert row["entra_oid"] == "oid-legacy"
    assert row["password_hash"] == ""
    assert row["email"] == "alice@intel.com"
    assert row["display_name"] == alice["display_name"]
    assert row["role"] == "ti"
    assert row["status"] == "active"
    assert row["created_at"] == alice["created_at"]


def test_start_failure_returns_400_sso_failed(env, monkeypatch):
    def boom(**kwargs):
        raise ValueError("misconfigured redirect")

    monkeypatch.setattr(env.fake, "initiate_auth_code_flow", boom)
    response = env.client.get("/auth/sso/start", params={"next": "/"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "sso_failed"


def test_start_requests_email_scope(env):
    _start(env.client)
    call = env.fake.flow_calls[-1]
    assert call["scopes"] == ["email"]
    assert call["response_mode"] == "query"
    assert call["prompt"] == "select_account"


@pytest.mark.parametrize(
    "local_part",
    ["+tag", "...hidden", "_svc"],
)
def test_generated_username_strips_leading_punctuation(env, local_part):
    email = f"{local_part}@intel.com"
    env.fake.result = {
        "id_token_claims": _claims(
            oid="oid-strip",
            email=email,
            preferred_username=email,
            name="",
        )
    }

    response = _callback(env.client, _start(env.client))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "sso_request_created"

    row = next(r for r in env.read_users() if r["entra_oid"] == "oid-strip")
    assert row["username"][0] not in "-._"
    assert row["display_name"] == row["username"]
