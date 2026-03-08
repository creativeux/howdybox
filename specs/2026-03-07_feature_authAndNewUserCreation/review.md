# Spec Review: Authentication and New User Creation

## Persona Reviews

### Architect

**Verdict**: Approved with notes.

**Architecture fit**:
- Follows Service → Repository → Client layering correctly. Auth router → AuthService → UserRepository.
- `get_current_user_id` as a FastAPI `Depends()` is the correct pattern — consistent with existing `get_session`.
- `oauth.py` and `jwt.py` are utility modules, not part of the layered architecture. This is appropriate — they're infrastructure, not business logic.

**Data model impact**:
- Two new tables (`user`, `oauth_account`) + one ephemeral table (`auth_code`).
- FK constraints added to three existing tables — clean migration path.
- `AuthCode` table will accumulate rows. Need a cleanup strategy (cron or on-write pruning of expired codes). **Action**: Add a note about periodic cleanup in implementation.

**Dependencies**:
- New packages: `authlib`, `PyJWT`, `itsdangerous` (for Starlette sessions).
- All well-maintained, widely used. No concern.

**Consistency**:
- All existing patterns preserved. No new paradigms introduced.

---

### Product Manager

**Verdict**: Approved.

**User value**: Auth is foundational — not directly user-facing value, but blocks all real deployment. CD-001 is the highest-priority compliance item.

**Scope check**:
- Scope is well-contained: OAuth login, user creation, token management, dependency swap.
- RBAC is scaffolded (column only), not enforced — good scope discipline.
- No account settings page in this feature — VoIP.ms credential changes deferred to a separate settings feature. **Clarification**: The spec mentions "VoIP.ms credentials can be changed later from account settings" but doesn't spec that page. Acceptable — it's out of scope for this feature.

**MVP alignment**: Auth was listed as v2.0 in ROADMAP.md but is a P1 compliance blocker. Pulling it forward is the right call.

**Success measurable**: Yes — all 8 success criteria in requirements.md are binary and testable.

---

### QA Engineer

**Verdict**: Approved with test gaps to address.

**Edge cases covered**:
- Cross-provider email linking ✓
- Missing email from Facebook ✓
- Expired/used auth codes ✓
- JWT expiry mid-session ✓

**Additional edge cases to test**:
1. **Race condition**: Two tabs complete OAuth simultaneously for the same new user → both try to create User with same email. The unique constraint on `email` handles this, but the service should catch `IntegrityError` and retry as a lookup.
2. **OAuth account already linked to different user**: User A signs up with Google (email A). User B signs up with Facebook (email A). User B then tries to link Google (same Google account as User A). Should reject — `(provider, provider_account_id)` unique constraint handles this, but error message should be clear.
3. **Token in localStorage after logout**: Verify that `apiFetch` 401 handler actually clears the token and redirects, not loops.
4. **Concurrent requests during token exchange**: AuthCallbackPage should prevent double-submission of the auth code.
5. **Browser back button after login**: Pressing back from dashboard shouldn't re-trigger the auth callback.

**Test coverage**: Test plan covers unit and integration. Missing:
- E2E test: full OAuth flow with mocked provider (Playwright or similar).
- Load test: concurrent auth code exchanges (not needed for MVP, but flag for hosted service).

---

## Standards Gate (Pre-Implementation)

### backend-layered-architecture (severity: must)

| Check | Status | Notes |
|-------|--------|-------|
| Router calls only Service | ✅ Pass | `auth.py` router calls `AuthService` only |
| No client response models in router schemas | ✅ Pass | OAuth provider responses stay in `services/auth.py`, never in router responses |
| Each layer independently testable | ✅ Pass | `UserRepository`, `AuthService` take `Session` as constructor arg |
| External API shapes don't leak past repository | ✅ Pass | OAuth userinfo is translated to domain types in the service layer |

**Note**: Auth doesn't follow the full 3-layer pattern (no external "Client" for OAuth) because authlib is infrastructure, not a business domain client. This is acceptable — the standard targets external API integrations like VoIP.ms, not auth middleware.

### frontend-state-management (severity: must)

| Check | Status | Notes |
|-------|--------|-------|
| Auth state in React Context | ✅ Pass | `AuthContext` for client session state |
| Components consume only custom hooks | ✅ Pass | `useAuth()` is the public API |
| No Redux/Zustand | ✅ Pass | N/A |
| One context per concern | ✅ Pass | `AuthContext` is separate from `PhoneContext` |
| Components never import from `src/api/` directly | ✅ Pass | Auth hooks use `apiFetch` via `useAuth` |

### type-flow (severity: must)

| Check | Status | Notes |
|-------|--------|-------|
| Pydantic response models for all endpoints | ✅ Pass | `TokenResponse`, `UserResponse` defined |
| No hand-written TS API types | ✅ Pass | Types generated from OpenAPI via orval |
| No `Dict[str, Any]` | ✅ Pass | All types explicit |
| Enums as StrEnum | ✅ Pass | `UserRole`, `OAuthProvider` are StrEnum |
| Dates as ISO 8601 | ✅ Pass | `created_at` serialized as `.isoformat()` |

### quality-gate (severity: must)

| Check | Status | Notes |
|-------|--------|-------|
| Ruff lint passes | ⏳ Pending | Verified at implementation |
| Ruff format passes | ⏳ Pending | Verified at implementation |
| pytest passes | ⏳ Pending | Verified at implementation |
| ESLint passes | ⏳ Pending | Verified at implementation |
| Prettier passes | ⏳ Pending | Verified at implementation |
| TypeScript typecheck passes | ⏳ Pending | Verified at implementation |
| Frontend tests pass | ⏳ Pending | Verified at implementation |

**Standards gate result**: All applicable standards pass at spec level. Quality gate deferred to implementation.
