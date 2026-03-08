# Spec: Authentication and New User Creation

## Overview

OAuth-based authentication (Google, Facebook) via authlib + JWT. Replaces the hardcoded `PLACEHOLDER_USER_ID` with real user accounts. New users self-register via OAuth, land on an empty dashboard, and are guided into the setup wizard.

Resolves compliance debt: CD-001 (no auth), CD-008 (hardcoded user identity).

## Tech Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Auth library | authlib (Starlette OAuth client) | Native FastAPI/Starlette integration, no frontend auth library needed |
| Token format | JWT (PyJWT) | Stateless, self-hosted friendly, no session store required |
| Token delivery | Authorization code exchange | Backend redirects SPA with a short-lived code; SPA exchanges it for JWT via API call. Token never in URL. |
| Token storage | localStorage | SPA with no SSR. Acceptable for self-hosted dashboard. |
| Refresh tokens | Deferred | Re-login on expiry is acceptable for MVP. |
| RBAC | Column scaffolded, not enforced | `role` StrEnum on User model. No enforcement logic yet. |
| Dev/test auth | Gmail/Facebook `+` aliases | `you+test1@gmail.com` creates distinct users via real OAuth flow |

---

## Data Models

### New: `User`

```python
# app/models/user.py

class UserRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"

class User(SQLModel, table=True):
    __tablename__ = "user"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(unique=True, index=True)
    name: str = Field(default="")
    avatar_url: str = Field(default="")
    role: UserRole = Field(default=UserRole.OWNER, sa_type=AutoString())
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
```

**Notes**:
- `email` is unique — used for cross-provider account linking.
- `role` defaults to `owner`. No enforcement logic in this feature.
- `avatar_url` populated from OAuth profile (Google `picture`, Facebook `picture.data.url`).
- No password field — OAuth only.

### New: `OAuthAccount`

```python
# app/models/user.py

class OAuthProvider(StrEnum):
    GOOGLE = "google"
    FACEBOOK = "facebook"

class OAuthAccount(SQLModel, table=True):
    __tablename__ = "oauth_account"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    provider: OAuthProvider = Field(sa_type=AutoString())
    provider_account_id: str
    email: str = Field(default="")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
```

**Constraints**:
- Unique: `(provider, provider_account_id)` — one identity per provider.
- A user can have multiple OAuthAccounts (Google + Facebook linked via email).

### New: `AuthCode`

Short-lived authorization code for the SPA token exchange.

```python
# app/models/user.py

class AuthCode(SQLModel, table=True):
    __tablename__ = "auth_code"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    code: str = Field(unique=True, index=True)
    expires_at: datetime
    used: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
```

**Notes**:
- Code is a `secrets.token_urlsafe(32)` — 43-character URL-safe string.
- TTL: 60 seconds. Single-use. Marked `used=True` on exchange.
- Expired/used codes rejected with 400.

### Migration: FK constraints on existing tables

Add foreign key constraints from existing `user_id` columns to `user.id`:
- `voipms_account.user_id` → `user.id`
- `phone.user_id` → `user.id`
- `wizard_session.user_id` → `user.id`

**Migration strategy**: Single Alembic migration creates `user`, `oauth_account`, `auth_code` tables, then adds FK constraints. No data migration needed (existing data uses `PLACEHOLDER_USER_ID` which won't exist as a real user — test data can be re-seeded).

---

## API Endpoints

### Auth Router (`/auth`)

All auth endpoints are **unauthenticated** (no JWT required).

#### `GET /auth/login/{provider}`

Initiates OAuth flow. Redirects browser to Google/Facebook authorization page.

**Path params**: `provider` — `"google"` or `"facebook"` (validated against `OAuthProvider` enum)

**Query params**: None

**Response**: 302 redirect to OAuth provider's authorization URL.

**authlib handles**: state parameter (CSRF), PKCE (if supported), scope, redirect_uri.

---

#### `GET /auth/callback/{provider}`

OAuth callback. Exchanges authorization code with provider, finds or creates user, issues a short-lived auth code, redirects to SPA.

**Path params**: `provider` — `"google"` or `"facebook"`

**Query params**: `code`, `state` (set by OAuth provider)

**Logic**:
1. Call `oauth.{provider}.authorize_access_token(request)` — exchanges code for tokens.
2. Extract userinfo: `email`, `name`, `picture`, `sub` (provider account ID).
3. Call `AuthService.authenticate(provider, provider_account_id, email, name, avatar_url)`.
4. Generate auth code (60s TTL), store in `auth_code` table.
5. Redirect to `{FRONTEND_URL}/auth/callback?code={auth_code}`.

**Error handling**:
- OAuth provider error (user denied consent) → redirect to `{FRONTEND_URL}/login?error=oauth_denied`.
- Provider returns no email (Facebook with email permission denied) → redirect to `{FRONTEND_URL}/login?error=email_required`.

---

#### `POST /auth/token`

Exchanges auth code for JWT. Called by the SPA after OAuth redirect.

**Request body**:
```python
class TokenExchangeRequest(BaseModel):
    code: str
```

**Response**:
```python
class TokenResponse(BaseModel):
    access_token: str
    token_type: str  # "bearer"
    expires_in: int  # seconds
```

**Logic**:
1. Look up `AuthCode` by `code`.
2. Validate: not expired, not used.
3. Mark as used.
4. Load user by `auth_code.user_id`.
5. Issue JWT with claims: `{"sub": str(user.id), "email": user.email, "exp": now + 24h}`.
6. Return `TokenResponse`.

**Errors**:
- Invalid/expired/used code → 400 `{"detail": "Invalid or expired authorization code"}`.

---

#### `GET /auth/me`

Returns the current authenticated user's profile. **Requires JWT.**

**Response**:
```python
class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str
    role: UserRole
    has_voipms_credentials: bool
    created_at: str  # ISO 8601
```

**Notes**:
- `has_voipms_credentials` — True if a `VoipmsAccount` exists for this user. Used by the frontend to determine wizard step flow.

---

#### `POST /auth/logout`

Clears the session. **Requires JWT.**

For JWT-based auth, this is a no-op on the backend (JWT is stateless). The frontend clears the token from localStorage. Endpoint exists for:
1. Future use (token blocklist if refresh tokens are added).
2. Semantic correctness — the SPA calls `POST /auth/logout` on sign-out.

**Response**: 204 No Content.

---

### Protected Endpoints

All existing endpoints (wizard, balance, CDR, parental controls, diagnostics) become protected. The `get_current_user` dependency extracts the user from the JWT and replaces `PLACEHOLDER_USER_ID`.

**Exception**: `GET /health` remains unauthenticated.

---

## Backend Architecture

### File Structure (new files)

```
backend/app/
  models/user.py          — User, OAuthAccount, AuthCode, UserRole, OAuthProvider
  routers/auth.py         — auth endpoints
  services/auth.py        — AuthService
  repositories/user.py    — UserRepository
  oauth.py                — authlib OAuth client setup
  jwt.py                  — JWT encode/decode helpers
```

### `oauth.py` — OAuth Client Setup

```python
from authlib.integrations.starlette_client import OAuth
from app.config import settings

oauth = OAuth()

oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

oauth.register(
    name="facebook",
    client_id=settings.facebook_client_id,
    client_secret=settings.facebook_client_secret,
    authorize_url="https://www.facebook.com/v19.0/dialog/oauth",
    access_token_url="https://graph.facebook.com/v19.0/oauth/access_token",
    api_base_url="https://graph.facebook.com/v19.0/",
    client_kwargs={"scope": "email public_profile"},
)
```

### `jwt.py` — Token Helpers

```python
import jwt  # PyJWT
from datetime import UTC, datetime, timedelta
from app.config import settings

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

def create_access_token(user_id: uuid.UUID, email: str) -> str:
    payload = {
        "sub": str(user_id),
        "email": email,
        "exp": datetime.now(UTC) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS),
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)

def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
```

### `repositories/user.py` — UserRepository

```python
class UserRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, user_id: uuid.UUID) -> User | None: ...
    def get_by_email(self, email: str) -> User | None: ...
    def create(self, email: str, name: str, avatar_url: str) -> User: ...

    def get_oauth_account(
        self, provider: OAuthProvider, provider_account_id: str
    ) -> OAuthAccount | None: ...

    def create_oauth_account(
        self, user_id: uuid.UUID, provider: OAuthProvider,
        provider_account_id: str, email: str,
    ) -> OAuthAccount: ...

    def create_auth_code(self, user_id: uuid.UUID) -> AuthCode: ...
    def get_auth_code(self, code: str) -> AuthCode | None: ...
    def mark_auth_code_used(self, auth_code: AuthCode) -> None: ...
```

### `services/auth.py` — AuthService

```python
class AuthService:
    def __init__(self, session: Session):
        self.repo = UserRepository(session)
        self.voipms_repo = VoipmsAccountRepository(session)

    def authenticate(
        self, provider: OAuthProvider, provider_account_id: str,
        email: str, name: str, avatar_url: str,
    ) -> User:
        """Find or create user from OAuth profile."""
        # 1. Check OAuthAccount by (provider, provider_account_id)
        oauth_account = self.repo.get_oauth_account(provider, provider_account_id)
        if oauth_account:
            return self.repo.get_by_id(oauth_account.user_id)

        # 2. Check User by email (cross-provider linking)
        user = self.repo.get_by_email(email)
        if not user:
            user = self.repo.create(email, name, avatar_url)

        # 3. Link OAuth account to user
        self.repo.create_oauth_account(user.id, provider, provider_account_id, email)
        return user

    def create_auth_code(self, user_id: uuid.UUID) -> str:
        """Generate a short-lived auth code for token exchange."""
        auth_code = self.repo.create_auth_code(user_id)
        return auth_code.code

    def exchange_auth_code(self, code: str) -> User:
        """Validate and consume auth code, return user."""
        auth_code = self.repo.get_auth_code(code)
        if not auth_code or auth_code.used or auth_code.expires_at < datetime.now(UTC):
            raise InvalidAuthCodeError()
        self.repo.mark_auth_code_used(auth_code)
        return self.repo.get_by_id(auth_code.user_id)

    def get_user_profile(self, user_id: uuid.UUID) -> UserResponse:
        """Return user profile with VoIP.ms credential status."""
        user = self.repo.get_by_id(user_id)
        if not user:
            raise UserNotFoundError()
        has_creds = self.voipms_repo.get_by_user(user_id) is not None
        return UserResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url,
            role=user.role,
            has_voipms_credentials=has_creds,
            created_at=user.created_at.isoformat(),
        )
```

### `dependencies.py` — Updated

```python
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

security = HTTPBearer()

def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> uuid.UUID:
    """Extract user_id from JWT. Replaces PLACEHOLDER_USER_ID."""
    try:
        payload = decode_access_token(credentials.credentials)
        return uuid.UUID(payload["sub"])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
```

**All existing routers** change from:
```python
client = get_voipms_client(session, PLACEHOLDER_USER_ID)
```
to:
```python
async def endpoint(
    session: Session = Depends(get_session),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    client = get_voipms_client(session, user_id)
```

### Session Middleware

authlib requires Starlette `SessionMiddleware` for OAuth state (CSRF protection during the redirect flow). This is server-side session state for the OAuth handshake only — not for user sessions.

```python
# app/main.py
from starlette.middleware.sessions import SessionMiddleware

app.add_middleware(SessionMiddleware, secret_key=settings.session_secret)
```

Requires new env var: `SESSION_SECRET` (used only for OAuth state, not user sessions).

---

## Frontend Architecture

### File Structure (new files)

```
frontend/src/
  contexts/AuthContext.tsx     — auth state + methods
  hooks/useAuth.ts             — public hook for components
  pages/LoginPage.tsx          — login UI
  pages/AuthCallbackPage.tsx   — handles OAuth redirect, exchanges code
  components/ProtectedRoute.tsx — auth guard wrapper
```

### Token Flow (Frontend)

```
1. User clicks "Sign in with Google"
   → window.location = /auth/login/google

2. OAuth dance happens (browser ↔ Google ↔ backend)

3. Backend redirects to: /auth/callback?code=abc123
   → AuthCallbackPage reads `code` from URL params
   → Calls POST /auth/token { code: "abc123" }
   → Receives { access_token, token_type, expires_in }
   → Stores access_token in localStorage
   → Redirects to /

4. On every page load:
   → AuthContext reads token from localStorage
   → Calls GET /auth/me to validate + get user profile
   → If 401 → clears token, redirects to /login
```

### `AuthContext.tsx`

```typescript
interface AuthContextValue {
  user: UserResponse | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (provider: "google" | "facebook") => void;
  logout: () => void;
}
```

- `login(provider)` — sets `window.location.href` to `/auth/login/{provider}`.
- `logout()` — calls `POST /auth/logout`, clears localStorage, redirects to `/login`.
- On mount: reads token, calls `/auth/me`. If fails → unauthenticated.

### `AuthCallbackPage.tsx`

```typescript
// Route: /auth/callback
// Reads ?code= from URL, exchanges for token, redirects to /

function AuthCallbackPage() {
  // 1. Read code from URL search params
  // 2. POST /auth/token { code }
  // 3. Store access_token in localStorage
  // 4. Navigate to /
  // Error: if code missing or exchange fails → navigate to /login?error=auth_failed
}
```

### `ProtectedRoute.tsx`

```typescript
function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) return <LoadingSpinner />;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
```

### `LoginPage.tsx`

- Two buttons: "Sign in with Google", "Sign in with Facebook".
- Reads `?error=` from URL to show error messages (oauth_denied, email_required, auth_failed).
- No form fields — OAuth only.

### Updated `App.tsx` Routes

```tsx
<BrowserRouter>
  <AuthProvider>
    <Routes>
      {/* Public routes */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/auth/callback" element={<AuthCallbackPage />} />

      {/* Protected routes */}
      <Route element={<ProtectedRoute><PhoneProvider><AppLayout /></PhoneProvider></ProtectedRoute>}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/calls" element={<CallLog />} />
        <Route path="/diagnostic" element={<Diagnostic />} />
        <Route path="/controls" element={<ParentalControls />} />
        <Route path="/setup" element={<SetupWizard />} />
      </Route>
    </Routes>
  </AuthProvider>
</BrowserRouter>
```

**Notes**:
- `AuthProvider` wraps everything.
- `PhoneProvider` only wraps protected routes (no phone context needed on login page).
- `NavBar` moves inside `AppLayout` (only shown when authenticated).

### Updated `api/client.ts`

```typescript
export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const token = localStorage.getItem("howdybox_token");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...init?.headers as Record<string, string>,
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (response.status === 401) {
    localStorage.removeItem("howdybox_token");
    window.location.href = "/login";
    throw new ApiError(401, "Session expired");
  }

  // ... rest of existing error handling
}
```

---

## Dashboard Empty State

When a user has no phones, the Phone Status card shows:

```
┌─────────────────────────────────┐
│  📞  Phone Status               │
│                                 │
│  No phones configured yet.      │
│                                 │
│  [ Add a phone to begin → ]     │
│                                 │
└─────────────────────────────────┘
```

- CTA links to `/setup` (the wizard).
- The wizard's step list is built dynamically: if `has_voipms_credentials` is false (from `/auth/me`), include `ACCOUNT_CONNECTION` step. If true, skip it.

---

## Wizard Integration

The existing wizard spec defines step ordering in `get_steps(path)`. The change:

```python
def get_steps(path: WizardPath, has_voipms_credentials: bool) -> list[WizardStep]:
    if path == WizardPath.FULL:
        steps = list(FULL_STEPS)
    else:
        steps = list(HAS_HARDWARE_STEPS)

    if has_voipms_credentials:
        steps.remove(WizardStep.ACCOUNT_CONNECTION)

    return steps
```

The wizard service checks for existing `VoipmsAccount` when determining steps. This is a minor change to `WizardService.start()` and `WizardService.get_status()`.

---

## Environment Variables (New)

| Variable | Required | Description |
|----------|----------|-------------|
| `JWT_SECRET` | Yes | Secret for signing JWTs. Must be strong (32+ chars). |
| `SESSION_SECRET` | Yes | Secret for Starlette session middleware (OAuth state only). |
| `GOOGLE_CLIENT_ID` | Yes* | Google OAuth client ID. |
| `GOOGLE_CLIENT_SECRET` | Yes* | Google OAuth client secret. |
| `FACEBOOK_CLIENT_ID` | Yes* | Facebook OAuth app ID. |
| `FACEBOOK_CLIENT_SECRET` | Yes* | Facebook OAuth app secret. |
| `FRONTEND_URL` | Yes | SPA base URL for OAuth redirects (e.g., `http://localhost:5173`). |

*Required for each enabled provider. App should start without OAuth configured but auth endpoints return 503 if provider credentials are missing.

---

## Dev/Test Strategy

Use Gmail/Facebook `+` aliases to create distinct test accounts via the real OAuth flow:
- `you+test1@gmail.com`, `you+test2@gmail.com`, etc.
- Each creates a separate `User` record (distinct email).
- All emails land in your real inbox.

A CLI seed command can be added later if needed for CI automation.

---

## Error Handling

| Scenario | HTTP Status | Response |
|----------|-------------|----------|
| Invalid provider in URL | 422 | Validation error |
| OAuth denied by user | Redirect | `/login?error=oauth_denied` |
| Provider returns no email | Redirect | `/login?error=email_required` |
| Invalid/expired auth code | 400 | `{"detail": "Invalid or expired authorization code"}` |
| Missing/invalid JWT | 401 | `{"detail": "Invalid or expired token"}` |
| Expired JWT | 401 | `{"detail": "Invalid or expired token"}` |
| OAuth provider misconfigured | 503 | `{"detail": "Authentication provider not configured"}` |

---

## Security Considerations

1. **Auth code is single-use, 60s TTL** — prevents replay attacks.
2. **JWT secret must be strong** — document minimum 32 chars, recommend `openssl rand -hex 32`.
3. **OAuth state parameter** — authlib handles CSRF via session middleware.
4. **No PII in JWT** — only `sub` (user_id) and `email`. No name, no avatar.
5. **401 responses are generic** — don't leak whether token is expired vs. invalid.
6. **Health endpoint remains public** — no auth required for `/health`.
7. **CORS** — must allow `FRONTEND_URL` origin for the token exchange request.

---

## Implementation Order

| Phase | What | Depends On |
|-------|------|------------|
| 1 | `User`, `OAuthAccount`, `AuthCode` models + Alembic migration | — |
| 2 | `jwt.py`, `oauth.py`, `repositories/user.py` | Phase 1 |
| 3 | `services/auth.py`, `routers/auth.py` | Phase 2 |
| 4 | `dependencies.py` — `get_current_user_id()` | Phase 3 |
| 5 | Update all existing routers to use `get_current_user_id` | Phase 4 |
| 6 | Session middleware in `main.py` | Phase 3 |
| 7 | Frontend: `AuthContext`, `useAuth`, `LoginPage`, `AuthCallbackPage`, `ProtectedRoute` | Phase 5 |
| 8 | Frontend: update `App.tsx` routes, `api/client.ts` interceptor | Phase 7 |
| 9 | Dashboard empty state + wizard conditional step | Phase 8 |

---

## Test Plan

### Backend

- **Unit**: `AuthService.authenticate` — new user creation, existing user login, cross-provider linking via email.
- **Unit**: `AuthService.exchange_auth_code` — valid code, expired code, used code, nonexistent code.
- **Unit**: `get_current_user_id` dependency — valid JWT, expired JWT, malformed JWT, missing header.
- **Unit**: `UserRepository` — CRUD operations, unique constraint on email, unique constraint on (provider, provider_account_id).
- **Integration**: Full OAuth callback → auth code → token exchange → `/auth/me` flow (mock OAuth provider).
- **Integration**: Protected endpoint returns 401 without token, 200 with valid token.

### Frontend

- **Unit**: `AuthContext` — login redirects to correct URL, logout clears token.
- **Unit**: `AuthCallbackPage` — exchanges code, handles errors.
- **Unit**: `ProtectedRoute` — renders children when authenticated, redirects when not.
- **Unit**: `apiFetch` — adds auth header when token exists, redirects on 401.
- **Integration**: Login → callback → dashboard flow.
