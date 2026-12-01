---
scope: [backend, frontend, api]
severity: must
keywords: [auth, jwt, oauth, cookie, refresh, token, login, session, password, rate-limit, session_response, register_member]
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

## Security Controls

### Rate Limiting
- `/auth/login`: 5 requests/minute per IP (slowapi, in-memory)
- `/auth/register`: 5 requests/minute per IP
- `/auth/token`: 10 requests/minute per IP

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
| `app/rate_limit.py` | slowapi limiter instance |
| `app/models/user.py` | `User`, `AuthCode`, `RefreshToken`, `OAuthAccount` models |
| `app/repositories/user.py` | DB operations, email normalization, atomic auth code consumption |
| `app/services/auth.py` | Business logic orchestration |
| `app/routers/auth.py` | HTTP endpoints |
