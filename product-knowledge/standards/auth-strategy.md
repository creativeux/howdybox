---
scope: [backend, frontend, api]
severity: must
keywords: [auth, jwt, oauth, cookie, refresh, token, login, session, password, rate-limit, session_response, register_member, password-reset, smtp, email, email-confirmation, email_verified_at]
---
# Authentication Strategy

## Standard

HowdyBox uses a dual-token cookie-based authentication system with OAuth and email/password login. All tokens are stored in httpOnly cookies — the frontend never handles raw tokens.

## Token Architecture

### Access Token (JWT)
- **Lifetime**: 60 minutes
- **Algorithm**: HS256 (single shared secret via `JWT_SECRET`)
- **Storage**: httpOnly cookie (`access_token`), path `/`, SameSite=Lax
- **Payload**: `sub` (user UUID), `exp`, `iat`
- **Validation**: `get_current_user_id` FastAPI dependency reads from cookie, returns `uuid.UUID`

### Refresh Token
- **Lifetime**: 7 days
- **Format**: `secrets.token_urlsafe(64)` — raw token in cookie, SHA-256 hash in DB
- **Storage**: httpOnly cookie (`refresh_token`), path `/auth`, SameSite=Lax
- **Rotation**: Every use — old token revoked, new token issued
- **Revocation**: Logout revokes all refresh tokens for the user

The path restriction on the refresh cookie (`/auth`) ensures it is only sent with auth-related requests, not every API call.

## Login Flows

### OAuth (Google, Facebook)
1. `GET /auth/login/{provider}` → redirect to provider
2. Provider callback → `GET /auth/callback/{provider}` → find-or-create user
3. Backend generates a short-lived auth code (URL-safe, 5-minute TTL)
4. Redirect to `{frontend_url}/auth/callback?code={code}`
5. Frontend exchanges code → `POST /auth/token` → access + refresh cookies set

A Google callback is refused unless `userinfo.email_verified` is literally `true` → redirect to `{frontend_url}/login?error=email_unverified` before `oauth_login` runs (no sign-in, auto-link or invitation fulfilment, for new **and** already-linked users). Under `invitation_only` an invited address is the only way in, so it must be one the person proves they control. Facebook's login reports no equivalent flag (CD-021).

OAuth auto-linking only applies to OAuth-created accounts. If a user registered with email/password, a new OAuth login with the same email is rejected (account takeover prevention).

A **new** OAuth user reaches the registration-policy choke point (below). Refused → redirect to `{frontend_url}/login?error=registration_closed`; no `user`, `oauth_account` or `auth_code` row is committed. Known OAuth users and the `email_taken` refusal are unaffected (they run before the choke point).

### Email/Password
1. `POST /auth/register` — creates user, returns access + refresh cookies
2. `POST /auth/login` — validates credentials, returns access + refresh cookies

Gated by `password_auth_enabled` setting (403 if disabled).

`POST /auth/register` checks, in order: `password_auth_enabled` (403) → registration policy (403 `{"detail": "Sign-up is by invitation only. Use the email address you were invited with."}`, counted by the 5/minute limit) → existing email (409).

### Registration policy
- `REGISTRATION_POLICY` (`Settings.registration_policy`): `open` (default) or `invitation_only`. Any other value fails start-up.
- Under `invitation_only` a new user may sign up only with a pending invitation for the normalized email — except **bootstrap**: when no user exists other than the one being created, anyone may (`UserRepository.has_any_user(excluding=new_user_id)`; the new row is already flushed at the choke point).
- Two checks, one rule: an early check in `_register` before any write (`AuthService._registration_allowed`), and a choke point in `_link_user_to_account`'s new-household branch — the only place core creates a household for a new user — raising `RegistrationClosedError` when `has_any_user(excluding=user_id)` (that branch has no invitation, so only bootstrap allows it). Only `PENDING` invitations count.
- `GET /auth/config` reports `registration_open` (policy `open`, or no user yet), independently of `password_auth_enabled`.
- `AuthService.register_member` (extension seam) is not subject to the policy.

### Token Refresh
- `POST /auth/refresh` — reads refresh cookie, rotates token pair, returns new cookies

### Password Reset
One-time links to choose a new password; only for people who have a password (`sign_in_methods` includes `password`).

- **Email** — `POST /auth/password-reset/request {email}` → always `202`, empty body, whatever the address. The lookup, token and send run in a background task after the response (`send_email_reset_detached`), so the answer and its timing say nothing about the address. **Only a confirmed address (`user.email_verified_at`) is ever emailed**; an unknown or unconfirmed address gets nothing, with the same `202`. A provider-only person with a confirmed address is emailed how they sign in instead of a link. `404` when no email sender is available (`GET /auth/config` → `password_reset_email: false`); `403` when password auth is off. Link lifetime **1 hour**.
- **Member link** — `POST /api/account/members/{user_id}/password-reset-link {password}` → `201 {url, expires_at}`. The issuer re-enters **their own current password** (`403 "We couldn't confirm your password."` when wrong, and no link; 5 checks per 15 minutes per issuer → `429`). A member with no password (Google/Facebook only) cannot issue (`403`, says so): there is no recent-sign-in signal to use instead (refreshing renews `iat`). Another member of the same household only, never yourself (`400`), never outside the household (`404`), `409` for a provider-only target. Shown once; HowdyBox doesn't send it. Lifetime **24 hours** (it is handed over in person or by message, so it gets a day).
- **Notices** — when email is available and the target's address is confirmed, they are emailed when a link is made for them and when a link changes their password ("If this wasn't you, …"). Services queue them on `PasswordResetService.notices`; routers send them in background tasks after commit; an extension calls `send_notices()` after committing.
- **Extension seam** — `PasswordResetService.issue_link(account_id, user_id, *, source=EXTENSION, issued_by_user_id=None, ttl=24h)` makes the same link for an extension acting for a household (e.g. an operator console). Flushes only; the caller commits, then calls `send_notices()`. Take `account_id` from your own authorised context and authenticate whoever asks first (core's re-authentication applies only to the member endpoint).
- **Use** — the public page `/reset-password#token=…` (token in the fragment, so it never reaches a server log or a Referer) calls `POST /auth/password-reset/check {token}` → `{email}` (for the password manager's username field), then `POST /auth/password-reset/complete {token, password}` (registration's password rules) → session via `session_response`. Invalid, used and expired links get one generic `400`; both refuse with `403` when password auth is off. The page removes `#token=` from the address bar (`history.replaceState`) once read.
- **Tokens** — `secrets.token_urlsafe(32)`; only the SHA-256 hash is stored (`account_token`, one table for both kinds, with a `purpose`: `password_reset` | `email_confirmation`; every lookup filters by purpose, so neither kind can stand in for the other). Consumed atomically (`UPDATE … WHERE used_at IS NULL AND expires_at > now RETURNING`). Using one ends every other outstanding token for the person and revokes all their refresh tokens; access tokens already issued live out their 60 minutes (CD-009, CD-023). Leaving or being removed from a household ends the links made for and by that person. Used/expired rows are deleted whenever a new link is made.
- **Email sender** — `app.email`: `SMTP_TLS=none` with `SMTP_USERNAME`/`SMTP_PASSWORD` fails start-up (plain-text credentials). an extension's `register_email_sender(sender)` wins; else SMTP (`app.clients.smtp`) when `SMTP_HOST` and `SMTP_FROM` are set; else none. Off by default. A sender never logs the recipient, content or credentials and raises `EmailDeliveryError`.
- **Email templates** — every core email is an `OutgoingEmail` with plain-text `subject`/`body` (what SMTP sends) plus `template` (`EmailTemplate`: `confirm-email`, `password-reset`, `sign-in-method`, `reset-link-made`, `password-changed`) and `template_model` (`dict[str, str]`), so a registered sender can render its own design, such as provider-stored templates. Every model has `product_name` and `site_url`; each template's further keys are in `EMAIL_TEMPLATE_FIELDS` (`action_url`, `expires_in`, `login_url`, `provider_name`, `issuer_name`, which is empty when no member name is known). The names are a stable contract: renaming one breaks templates stored under it. Values are plain strings; a link may hold a one-time token, so a sender never logs the model. Core adds no provider: anything beyond these keys (a support address, say) is the sender's to add.

### Email Confirmation
Proves a person receives mail at their address; only confirmed addresses get password-reset email. Only when email is available: with no sender nothing is sent, shown or required.

- `user.email_verified_at` (nullable; existing users start unconfirmed). `/auth/me` → `email_verified`.
- At registration (`/auth/register`) a confirmation link is sent in a background task. A signed-in person asks for another with `POST /auth/email/confirmation` → `202` (`404` without email, `409` already confirmed, `429` after 3/hour). Settings > Your account shows the state and the button (only when email is set up and the person has a password).
- `/confirm-email#token=…` (public) confirms as the page opens: `POST /auth/email/confirm {token}` → `204`. A mail scanner that opens links may use the link first; that still proves the mail arrived, so a used or expired link whose person's address is already confirmed also gets `204` (the page shows success, not a dead link). `400` for an unknown link, or a used/expired one while the address is unconfirmed. The page tells a refused link (`400`) from a failed request (offers "Try again"). Lifetime **24 hours**, single use. Password-reset links still need the person to act (they choose a password), so a scanner can't use one.
- Google sign-in confirms the address when Google asserts `email_verified` and it equals the user's own address (`AuthService.oauth_login(..., email_verified=True)`). Facebook asserts nothing (CD-021), so it doesn't.
- `AuthService.register_member` (extension seam) sends nothing; an extension that wants confirmation calls `EmailConfirmationService.prepare_confirmation` and sends the notice.

## Security Controls

### Rate Limiting
- `/auth/login`: 5 requests/minute per IP (slowapi, in-memory)
- `/auth/register`: 5 requests/minute per IP
- `/auth/token`: 10 requests/minute per IP
- `/auth/password-reset/request`: 5/minute and 20/hour per IP, plus 3 emails/hour per address (`password_reset_email_limit`, silent: the answer doesn't change)
- `/auth/password-reset/check`: 10/minute; `/auth/password-reset/complete`: 5/minute per IP
- `/api/account/members/{id}/password-reset-link`: 5/minute per IP, plus 5 password checks per 15 minutes per issuer
- `/auth/email/confirmation`: 5/minute per IP, plus 3 emails/hour per person; `/auth/email/confirm`: 10/minute

A `422` on any `/auth/` path omits each error's `input`, so a rejected password, token or address is never echoed back.

### Auth Code Exchange (TOCTOU-safe)
Auth codes are consumed atomically via `UPDATE ... WHERE used = false AND expires_at > now RETURNING *`. No separate read-then-write.

### Password Rules
- Minimum 8 characters, at least 3 distinct characters
- Maximum 72 bytes (bcrypt limit enforced via Pydantic `max_length=72`)
- Hashed with bcrypt via `passlib`

### Email Normalization
All email comparisons use `email.strip().lower()` applied at the repository layer.

### Cookie Security
- `httponly`: Always true (prevents XSS token theft)
- `samesite`: Lax (CSRF protection — blocks cross-origin POST)
- `secure`: Defaults to `True`; set `SECURE_COOKIES=false` for local dev (HTTP)

## Rules

- The frontend must never read, store, or transmit raw tokens — cookies are managed entirely by the browser and backend
- All authenticated endpoints must use `get_current_user_id` dependency
- Resource queries must filter by `user_id` to prevent IDOR (e.g., snapshots, credentials)
- OAuth exception handling must be specific (`OAuthError`, `httpx.HTTPError`) — never bare `except Exception`
- `IntegrityError` on user creation must raise `EmailAlreadyRegisteredError`, not propagate as 500
- Password users are created only by `AuthService._create_password_user` (shared by `_register` and `register_member`): the insert runs in `session.begin_nested()`, so a lost duplicate-email race rolls back only its savepoint. It logs no email address — the user id at most, and never the `IntegrityError` text
- `app.auth_session.session_response(user_id, refresh_token)` is the one way to build a session response (body + both cookies). Core's `/auth/register`, `/auth/login`, `/auth/token` and `/auth/refresh` use it; an extension never sets auth cookies itself
- `AuthService.register_member(account_id, email, password, name)` creates a password user straight into an existing household for an extension, flushing only (the extension commits). It raises `PasswordAuthDisabledError` first when `PASSWORD_AUTH_ENABLED` is false

## File Map

| File | Responsibility |
|------|----------------|
| `app/jwt.py` | Access token create/decode |
| `app/cookie.py` | Cookie set/clear helpers |
| `app/auth_session.py` | `session_response` — the session body + cookies every session-issuing route returns |
| `app/dependencies.py` | `get_current_user_id` dependency |
| `app/oauth.py` | authlib OAuth client setup |
| `app/rate_limit.py` | slowapi limiter instance; `KeyedRateLimit` for body values (per-address reset limit) |
| `app/email.py` | Email-sender seam (`register_email_sender`, `active_email_sender`), `template_model()` |
| `app/models/email.py` | `OutgoingEmail`, `EmailTemplate`, `EMAIL_TEMPLATE_FIELDS`, `Notice`, `EmailDeliveryError` |
| `app/clients/smtp.py` | SMTP sender built from `SMTP_*` settings |
| `app/models/account_token.py` | `AccountToken` (one-time tokens) and `TokenPurpose` |
| `app/models/password_reset.py` | Reset TTLs, request/response models, errors |
| `app/models/email_confirmation.py` | Confirmation TTL, request model, errors |
| `app/repositories/account_token.py` | Token storage (hash only), purpose-scoped lookups, atomic consume, invalidation |
| `app/services/password_reset.py` | Email reset, member links (re-authenticated), extension seam, notices, completing a reset |
| `app/services/email_confirmation.py` | Confirmation links and confirming an address |
| `app/models/user.py` | `User`, `AuthCode`, `RefreshToken`, `OAuthAccount` models |
| `app/repositories/user.py` | DB operations, email normalization, atomic auth code consumption |
| `app/services/auth.py` | Business logic orchestration |
| `app/routers/auth.py` | HTTP endpoints |
