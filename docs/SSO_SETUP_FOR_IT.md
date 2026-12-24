# Quality Matrix Microsoft SSO Setup (for IT)

## Prerequisites

- Code with Microsoft Entra ID SSO (`hackathon-backend/app/services/sso.py`). Older builds have no SSO button and ignore the `ENTRA_*` variables.
- IT: permission to create an app registration in the company Entra ID tenant, and to publish the site over HTTPS.
- Owner: Docker and Docker Compose on the host, and a shell in the folder that contains `docker-compose.yaml`.

## 1. Purpose

Quality Matrix (web app at http://quality-matrix-vnat.intel.com) currently signs users in with a local username and password. This change adds a "Sign in with Microsoft" button on the login page. Users sign in with their company Microsoft account (Entra ID, OpenID Connect authorization code flow with PKCE, confidential client, single tenant).

IT only registers the app and returns three values (section 3). IT does not change anything in the app. The owner does the rest (section 4).

## 2. Request to IT (paste this)

> Please create a new Microsoft Entra ID app registration for the web application "Quality Matrix". Do not reuse the existing "VCTIM Inspection Automation System" registration.
>
> | # | Setting | Value |
> |---|---------|-------|
> | 1 | Name | `Quality Matrix` |
> | 2 | Supported account types | Single tenant (this organizational directory only) |
> | 3 | Platform | **Web** (not Mobile and desktop, not SPA) |
> | 4 | Redirect URI (production) | `https://quality-matrix-vnat.intel.com/api/auth/sso/callback` |
> | 5 | Redirect URI (dev, optional) | `http://localhost:8005/api/auth/sso/callback` |
> | 6 | Implicit grant | None. Leave "Access tokens" and "ID tokens" unchecked. |
> | 7 | API permissions (delegated, Microsoft Graph) | `openid`, `profile`, `email`, `offline_access` (requested automatically by the sign-in library) and `User.Read` (default for new registrations; the app does not call Graph). Grant admin consent if the tenant requires it. |
> | 8 | Token configuration (optional claims, ID token) | Add `email`, `upn` and `acct` |
> | 9 | Client secret | Create one. Choose the expiry and tell us the date. |
> | 10 | Front-channel logout URL | Leave empty |
>
> The application runs behind the host `quality-matrix-vnat.intel.com`. Please also provide a valid HTTPS certificate and TLS termination for that host. Entra ID rejects `http://` redirect URIs except `localhost`, so the SSO redirect URI must be `https://`.
>
> Please send back the three values in section 3 through a secure channel. Do not send the client secret by email or chat.

Notes for IT:

- The app is a server-side (confidential) web client. The secret stays in the backend container and never reaches the browser.
- The app reads only the sign-in identity (object id `oid`, tenant id `tid`, `email`, `name`, `preferred_username`). It does not call Microsoft Graph and does not read other user data.
- `acct` in the ID token is required to link existing local accounts by email; without it every new Microsoft sign-in creates a pending request instead.
- No outbound call from Microsoft to the app is needed. Only the user's browser is redirected to the callback URI.

## 3. Values IT returns

| # | Value | Where it is in the portal | Goes into |
|---|-------|---------------------------|-----------|
| 1 | Directory (tenant) ID | App registration > Overview | `ENTRA_TENANT_ID` |
| 2 | Application (client) ID | App registration > Overview | `ENTRA_CLIENT_ID` |
| 3 | Client secret **value** (not the secret ID) and its expiry date | Certificates & secrets | `ENTRA_CLIENT_SECRET` |

Send them through a secure channel (password manager share or an approved secret-sharing tool). Never by email, chat, or ticket text. The secret value is shown only once when it is created.

## 4. Owner steps

1. Check the network from inside the backend container (the container must be running). The container must reach `login.microsoftonline.com` over HTTPS, through `HTTPS_PROXY` if the host needs a proxy.

   ```
   docker exec hackathon-backend python -c "import urllib.request as u; print(u.urlopen('https://login.microsoftonline.com/common/.well-known/openid-configuration', timeout=10).status)"
   ```

   Expected output: `200`. Do not add `login.microsoftonline.com` or `.microsoftonline.com` to `NO_PROXY`.

2. Edit `.env.production` (root, next to `docker-compose.yaml`; not in git). Placeholders only here; use the values from IT:

   ```
   ENTRA_TENANT_ID=<directory-tenant-id>
   ENTRA_CLIENT_ID=<application-client-id>
   ENTRA_CLIENT_SECRET=<client-secret-value>
   ENTRA_REDIRECT_URI=https://quality-matrix-vnat.intel.com/api/auth/sso/callback
   QUALITY_MATRIX_SSO_ENABLED=auto
   QUALITY_MATRIX_AUTH_SECRET=<at-least-32-random-characters>
   COOKIE_SECURE=true
   QUALITY_MATRIX_PUBLIC_URL=https://quality-matrix-vnat.intel.com
   FRONTEND_ALLOWED_ORIGINS=https://quality-matrix-vnat.intel.com,http://localhost:8005
   ```

   - SSO turns on only when all four `ENTRA_*` values are set **and** `QUALITY_MATRIX_AUTH_SECRET` is set explicitly (at least 32 characters). An unset secret keeps SSO off.
   - `QUALITY_MATRIX_SSO_ENABLED` is `auto` (default), `true` (warn at startup if SSO could not turn on), or `false` (force off).
   - `ENTRA_REDIRECT_URI` must match the registered URI exactly, character for character. A non-https URI (except `localhost`) logs a warning at startup.
   - On Linux, restrict the file: `chmod 600 .env.production`.

3. Apply. `docker-compose.yaml` passes `.env.production` to the backend through `env_file`, so no compose change is needed.

   ```
   docker compose --env-file .env.production up -d --build
   ```

4. Verify.
   - `curl https://quality-matrix-vnat.intel.com/api/auth/sso/config` returns `{"enabled":true}`.
   - Open `/login`: the "Sign in with Microsoft" button shows above the form.
   - Sign in with a test account. A new person lands on `/login?sso_error=sso_request_created` and an admin gets a notification. An existing member account with the same email is linked and signed in.
   - Check `hackathon-backend/data/Auth/Users.csv` (or the Users tab as admin): the row has an `entra_oid` value and an empty `password_hash` for a linked account.

5. Rotate the secret before it expires (set a calendar reminder 30 days earlier).
   1. IT creates a second secret in the same registration and sends the new value securely.
   2. Replace `ENTRA_CLIENT_SECRET` in `.env.production`.
   3. `docker compose --env-file .env.production up -d --force-recreate hackathon-backend`
   4. Check sign-in works, then ask IT to delete the old secret.

## 5. How accounts map

| Situation | Result |
|-----------|--------|
| The Microsoft identity (`oid`) is already linked to a row | Signs in as that row (if `active`). |
| An `active` local account has the same email and no linked identity, the Microsoft sign-in is a member account (`acct = 0`, not an Entra guest/external identity), and the email is in an allowed mail domain | The row is linked and its password is **cleared**: the account becomes Microsoft-only. |
| No match | A `pending` account request is created and admins are notified. An admin approves it with a role, as for any request. |
| Entra guest / external identities | Never linked to an existing account; a pending request is created. |
| The local `guest` account and the bootstrap admin username | Never matched or created by SSO. They keep password login. |
| Accounts that are not linked | Keep password login. |

The `entra_oid` column in `Users.csv` is hidden from API output.

## 6. Troubleshooting

Messages on the Microsoft page start with `AADSTS`. App messages show on `/login?sso_error=<code>`.

| Symptom | Cause | Fix |
|---------|-------|-----|
| `AADSTS50011` redirect URI mismatch | `ENTRA_REDIRECT_URI` differs from the registered URI (scheme, host, path, or trailing slash) | Make both identical. Ask IT to register the URI if it is missing. |
| `AADSTS700016` application not found in the tenant | Wrong `ENTRA_CLIENT_ID` or `ENTRA_TENANT_ID` | Re-copy both from the Overview page. |
| `AADSTS7000215` invalid client secret | Wrong value (secret ID copied instead of value), or the secret expired | Use the secret **value**. Rotate it (section 4, step 5). |
| `sso_state_invalid` | The `qm_sso_flow` cookie was blocked or lost, the site runs on http with `COOKIE_SECURE=true`, the flow took over 10 minutes, or two tabs started SSO at once (the first tab fails) | Use HTTPS on the real host, close extra tabs, and try again. |
| Button does not show, `/api/auth/sso/config` returns `{"enabled":false}` | A `ENTRA_*` value is empty, `QUALITY_MATRIX_AUTH_SECRET` is not set, or `QUALITY_MATRIX_SSO_ENABLED=false` | Fix `.env.production`, recreate the backend. Check `docker logs hackathon-backend 2>&1 \| grep -i sso`. |
| `sso_failed` | Token exchange failed (bad secret, tenant mismatch, or no outbound access to Microsoft) | Check the backend log and the network step (section 4, step 1). |
| `sso_disabled` | SSO is off in the backend | See the button row above. |
| `sso_ambiguous_email` | The email matches more than one local row, or a row bound to another Microsoft identity | Ask an admin to fix the rows in the Users tab. |
| Existing users get `sso_request_created` instead of being linked | `acct` or `email` optional claim is missing | Ask IT to add them (section 2 row 8); an admin can also reject the duplicate pending row. |
| `account_pending` / `account_disabled` | The row is waiting for approval, or an admin disabled it | An admin approves or re-enables the row. |

## 7. Security and limits

- Secrets live only in `.env.production` on the Docker host. It is ignored by git (`.env.*`). Never commit it.
- If the client secret is exposed, ask IT to create a new one, update `.env.production`, recreate the container, and delete the old secret.
- Logout clears only the Quality Matrix cookie. The Microsoft session stays, but the app always asks to choose an account (`prompt=select_account`).
- Disabling a user in Entra does not end an existing Quality Matrix session until its token expires (`QUALITY_MATRIX_TOKEN_TTL_HOURS`, default 12). An admin can disable the user in the Users tab to block new sign-ins at once.
- The backend port 8004 is published by `docker-compose.yaml` (existing behavior). Restrict it with the host firewall if only the frontend should be reachable.

## 8. Rollback

Set `QUALITY_MATRIX_SSO_ENABLED=false` in `.env.production` and recreate the backend:

```
docker compose --env-file .env.production up -d --force-recreate hackathon-backend
```

The button disappears. Unlinked accounts and guests keep password login. A linked account has no password (it was cleared) and the app has no admin password reset, so linked users cannot sign in while SSO is off. Re-enable SSO to restore their access.

## 9. Contact

App owner: Anh Minh Phan (anh.minh.phan@intel.com)
