# Plan: Authentication and New User Creation

## Tech Decision

**authlib** (Starlette OAuth client) + **JWT sessions** issued by FastAPI. No frontend auth library — the SPA stores the JWT and sends it via `Authorization: Bearer` header.

## Data Model

### New: `User` table

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK, default uuid4 |
| `email` | str | Unique, from OAuth profile |
| `name` | str | nullable, from OAuth profile |
| `avatar_url` | str | nullable, from OAuth profile |
| `created_at` | datetime | UTC |
| `updated_at` | datetime | UTC |

### New: `OAuthAccount` table

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `user_id` | UUID | FK → User |
| `provider` | str | "google" or "facebook" |
| `provider_account_id` | str | Provider's user ID |
| `email` | str | Email from this provider |
| `created_at` | datetime | UTC |

- **Unique constraint**: `(provider, provider_account_id)` — one OAuth identity per provider.
- **One user can have multiple OAuth accounts** (link Google + Facebook to same user via email match).

### Existing tables: no schema changes

`VoipmsAccount`, `Phone`, and `WizardSession` already use a `user_id: UUID` column. Once `User` exists, add FK constraints via migration.

## Architecture

### Backend

```
app/
  models/user.py          — User, OAuthAccount (SQLModel)
  routers/auth.py         — /auth/login/{provider}, /auth/callback/{provider}, /auth/logout, /auth/me
  services/auth.py        — AuthService: user lookup/creation, JWT issuance
  repositories/user.py    — UserRepository: CRUD for User + OAuthAccount
  dependencies.py         — get_current_user() dependency (replaces PLACEHOLDER_USER_ID)
  oauth.py                — authlib OAuth client setup (Google, Facebook registration)
```

**Layering** (follows existing pattern):
- **Router** (`auth.py`) — HTTP endpoints, calls AuthService
- **Service** (`auth.py`) — orchestrates OAuth token exchange, user creation, JWT issuance
- **Repository** (`user.py`) — DB queries for User and OAuthAccount

### Frontend

```
frontend/src/
  contexts/AuthContext.tsx   — current user state, login/logout methods, token storage
  hooks/useAuth.ts           — public API for components (useAuth hook)
  pages/LoginPage.tsx        — "Sign in with Google / Facebook" buttons
  components/ProtectedRoute.tsx — redirects to login if unauthenticated
  api/client.ts              — add Authorization header interceptor
```

## Auth Flow (Detailed)

### Login / Registration

```
Browser                    FastAPI                     Google/Facebook
  │                          │                              │
  │  GET /auth/login/google  │                              │
  │ ──────────────────────►  │                              │
  │                          │  redirect to OAuth provider  │
  │  ◄─────────────────────  │ ────────────────────────────►│
  │                          │                              │
  │  (user consents)         │                              │
  │  ◄──────────────────────────────────────────────────────│
  │  GET /auth/callback/google?code=...                     │
  │ ──────────────────────►  │                              │
  │                          │  exchange code for token     │
  │                          │ ────────────────────────────►│
  │                          │  ◄────────────────────────── │
  │                          │  (userinfo: email, name)     │
  │                          │                              │
  │                          │  find or create User         │
  │                          │  issue JWT                   │
  │  redirect to /?token=... │                              │
  │  ◄─────────────────────  │                              │
  │                          │                              │
  │  SPA stores JWT          │                              │
  │  GET /auth/me            │                              │
  │ ──────────────────────►  │                              │
  │  { user }                │                              │
  │  ◄─────────────────────  │                              │
```

### Token Strategy

- **JWT** signed with a server-side secret (`JWT_SECRET` env var).
- Short-lived access token (e.g., 24 hours for self-hosted — single-user, low risk).
- Stored in `localStorage` (SPA — no SSR, no cookie-based sessions needed).
- Refresh tokens deferred — for self-hosted MVP, re-login on expiry is acceptable.

### User Creation Logic

On OAuth callback:
1. Extract `provider`, `provider_account_id`, `email`, `name` from OAuth userinfo.
2. Look up `OAuthAccount` by `(provider, provider_account_id)`.
3. If found → return existing user, issue JWT.
4. If not found → look up `User` by email.
   - If user exists → link new OAuthAccount to existing user (allows Google + Facebook on same email).
   - If no user → create User + OAuthAccount.
5. Issue JWT with `user_id` claim.

## API Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/auth/login/{provider}` | No | Redirect to OAuth provider |
| GET | `/auth/callback/{provider}` | No | OAuth callback, issues JWT |
| POST | `/auth/logout` | Yes | Invalidate session (frontend clears token) |
| GET | `/auth/me` | Yes | Return current user profile |

## Frontend Changes

### LoginPage

- Two buttons: "Sign in with Google", "Sign in with Facebook".
- Each links to `GET /auth/login/{provider}`.
- After OAuth redirect back, SPA reads token from URL, stores in `localStorage`, redirects to dashboard.

### AuthContext

- Reads JWT from `localStorage` on mount.
- Calls `/auth/me` to validate token and get user profile.
- Provides `user`, `isAuthenticated`, `isLoading`, `login(provider)`, `logout()`.

### ProtectedRoute

- Wraps dashboard routes.
- If not authenticated → redirect to `/login`.

### Dashboard Empty State

- Phone Status card: if user has no phones, show "Add a phone to begin" CTA.
- CTA links to the setup wizard.
- Wizard step 2 (VoIP.ms credentials) is conditional — shown only if `VoipmsAccount` doesn't exist for the user.

### API Client

- `apiFetch` adds `Authorization: Bearer {token}` header to all requests.
- On 401 response → clear token, redirect to login.

## Migration Plan

1. Add `User` and `OAuthAccount` tables (Alembic migration).
2. Add FK constraints from `VoipmsAccount.user_id`, `Phone.user_id`, `WizardSession.user_id` → `User.id`.
3. Remove `PLACEHOLDER_USER_ID` from `dependencies.py` — replace with `get_current_user()` dependency that decodes JWT.
4. Update all router endpoints to use the new dependency.

## Environment Variables (New)

| Variable | Description |
|----------|-------------|
| `JWT_SECRET` | Secret key for signing JWTs |
| `GOOGLE_CLIENT_ID` | Google OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth client secret |
| `FACEBOOK_CLIENT_ID` | Facebook OAuth app ID |
| `FACEBOOK_CLIENT_SECRET` | Facebook OAuth app secret |
| `OAUTH_REDIRECT_BASE_URL` | Base URL for OAuth callbacks (e.g., `http://localhost:8000`) |

## Wizard Integration

The existing wizard spec (`specs/2026-03-06_feature_guidedSetupWizard/`) defines step 2 as "Account Connection" (VoIP.ms credentials). This plan makes that step **conditional**:

- **No VoipmsAccount for user** → include step 2.
- **VoipmsAccount exists** → skip step 2, allow credential changes from account settings.

This requires a minor change to the wizard's step resolution logic — check for existing `VoipmsAccount` when determining the step list.

## Implementation Order

1. **Backend models + migration** — User, OAuthAccount tables, FK constraints
2. **Backend auth** — oauth.py setup, auth router, auth service, user repository
3. **Backend dependency swap** — replace PLACEHOLDER_USER_ID with get_current_user()
4. **Frontend auth** — AuthContext, LoginPage, ProtectedRoute, API client interceptor
5. **Dashboard empty state** — Phone Status card CTA
6. **Wizard conditional step** — skip VoIP.ms credentials if already provided

## QA Considerations

- **Edge case**: User signs in with Google, then later with Facebook using the same email → accounts should link, not duplicate.
- **Edge case**: OAuth provider returns no email (Facebook can do this if email permission denied) → reject with clear error message.
- **Edge case**: JWT expired mid-session → 401 → redirect to login, not a broken UI state.
- **Edge case**: Multiple browser tabs → token should be consistent (localStorage handles this).
- **Security**: JWT secret must be strong (generated, not hardcoded). Document in setup guide.
- **Security**: OAuth state parameter (CSRF protection) — authlib handles this via session middleware.
- **Testing**: Dev seed command to create test users without OAuth flow.
