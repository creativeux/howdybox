# Implementation Tasks: Authentication and New User Creation

## Phase 1: Backend Models + Migration

- [ ] **1.1** Create `backend/app/models/user.py` — `User`, `OAuthAccount`, `AuthCode` models + `UserRole`, `OAuthProvider` enums + request/response schemas (`TokenExchangeRequest`, `TokenResponse`, `UserResponse`)
- [ ] **1.2** Create Alembic migration — `user`, `oauth_account`, `auth_code` tables + FK constraints on `voipms_account.user_id`, `phone.user_id`, `wizard_session.user_id`

## Phase 2: Backend Auth Infrastructure

- [ ] **2.1** Add new settings to `backend/app/config.py` — `jwt_secret`, `session_secret`, `google_client_id`, `google_client_secret`, `facebook_client_id`, `facebook_client_secret`, `frontend_url`
- [ ] **2.2** Create `backend/app/jwt.py` — `create_access_token()`, `decode_access_token()`
- [ ] **2.3** Create `backend/app/oauth.py` — authlib OAuth client setup for Google + Facebook
- [ ] **2.4** Create `backend/app/repositories/user.py` — `UserRepository` CRUD
- [ ] **2.5** Create `backend/app/services/auth.py` — `AuthService` (authenticate, create_auth_code, exchange_auth_code, get_user_profile)
- [ ] **2.6** Install new Python dependencies — `authlib`, `PyJWT`, `itsdangerous`

## Phase 3: Backend Auth Router + Middleware

- [ ] **3.1** Create `backend/app/routers/auth.py` — `/auth/login/{provider}`, `/auth/callback/{provider}`, `/auth/token`, `/auth/me`, `/auth/logout`
- [ ] **3.2** Update `backend/app/dependencies.py` — replace `PLACEHOLDER_USER_ID` with `get_current_user_id()` dependency
- [ ] **3.3** Update `backend/app/main.py` — add `SessionMiddleware`, register auth router, update CORS if needed
- [ ] **3.4** Update all existing routers to use `get_current_user_id` dependency:
  - `balance.py` — 1 endpoint
  - `cdr.py` — 1 endpoint
  - `parental_controls.py` — context managers + account endpoints (2 context managers)
  - `diagnostics.py` — 6 endpoints
  - `wizard.py` — all endpoints via context manager param

## Phase 4: Backend Tests

- [ ] **4.1** Write tests for `UserRepository`
- [ ] **4.2** Write tests for `AuthService` — authenticate (new user, existing user, cross-provider linking), auth code exchange (valid, expired, used, nonexistent)
- [ ] **4.3** Write tests for `get_current_user_id` dependency — valid JWT, expired, malformed, missing
- [ ] **4.4** Write integration tests for auth endpoints — login redirect, token exchange, /auth/me, protected endpoint 401

## Phase 5: Frontend Auth

- [ ] **5.1** Create `frontend/src/contexts/auth-context-value.ts` — `AuthContextValue` interface + context
- [ ] **5.2** Create `frontend/src/contexts/AuthContext.tsx` — `AuthProvider` component
- [ ] **5.3** Create `frontend/src/hooks/useAuth.ts` — public hook
- [ ] **5.4** Create `frontend/src/pages/LoginPage.tsx` — Google + Facebook OAuth buttons
- [ ] **5.5** Create `frontend/src/pages/AuthCallbackPage.tsx` — code exchange + token storage
- [ ] **5.6** Create `frontend/src/components/ProtectedRoute.tsx` — auth guard

## Phase 6: Frontend Integration

- [ ] **6.1** Update `frontend/src/api/client.ts` — Bearer header + 401 redirect
- [ ] **6.2** Update `frontend/src/App.tsx` — new routes, AuthProvider wrapping, ProtectedRoute, NavBar restructure

## Phase 7: Frontend Tests

- [ ] **7.1** Write tests for `AuthContext` / `useAuth`
- [ ] **7.2** Write tests for `AuthCallbackPage`
- [ ] **7.3** Write tests for `ProtectedRoute`
- [ ] **7.4** Write tests for `apiFetch` auth header + 401 handling

## Phase 8: Quality Gate

- [ ] **8.1** Run backend lint + format + tests
- [ ] **8.2** Run frontend lint + format + typecheck + tests
