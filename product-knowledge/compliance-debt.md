# Compliance Debt Register

Tracks architectural decisions that defer compliance requirements. Each entry must include a remediation plan.

---

## CD-001: No authentication on API endpoints
- **Status**: Resolved
- **Phase**: Boilerplate scaffold → Auth & User Management (PR #8)
- **What**: API endpoints are unauthenticated during initial scaffold. No RBAC, no session management.
- **Resolution**: JWT-based auth implemented with FastAPI authlib. All API endpoints now require authentication via Bearer token. User model includes role field (owner/member). OAuth (Google, Facebook) and email/password registration supported.

## CD-002: VoIP.ms credentials in plaintext .env
- **Status**: Partially resolved
- **Phase**: Boilerplate scaffold → Env var removal chore
- **What**: VoIP.ms API credentials were stored in `.env` file, loaded via Pydantic BaseSettings. No secrets manager integration.
- **Resolution**: Credentials now stored per-user in the DB, encrypted with Fernet. `ENCRYPTION_KEY` is still in `.env`.
- **Remaining**: For hosted deployment, migrate `ENCRYPTION_KEY` to a secrets manager (AWS Secrets Manager, Vault, or platform-native like Railway/Fly secrets). `.env` remains acceptable for self-hosted/local dev.
- **Affects**: SOC 2 (secret management), NIST (SC family)
- **Priority**: P2 — must fix before hosted/paid service

## CD-003: No structured logging or audit trail
- **Status**: Open
- **Phase**: Boilerplate scaffold
- **What**: No logging framework configured. No audit trail for API access or data changes.
- **Why**: Not in scope for boilerplate — adds complexity before there's behavior to log.
- **Affects**: SOC 2 (monitoring/logging), NIST (AU family), FERPA (access records)
- **Remediation**: Add structured logging (structlog or similar) with explicit PII exclusion. Add audit middleware to FastAPI that logs access events without sensitive data. Design log retention policy.
- **Priority**: P1 — must fix before any real user data

## CD-004: No data encryption at rest
- **Status**: Open
- **Phase**: Boilerplate scaffold
- **What**: PostgreSQL stores data without field-level encryption. Docker volume is not encrypted.
- **Why**: Unnecessary complexity for scaffold phase with no real data.
- **Affects**: SOC 2 (encryption), NIST (SC-28), FERPA (data protection), COPPA (children's data)
- **Remediation**: Enable PostgreSQL TDE or use application-level encryption for PII fields (contact names, phone numbers, call logs). For hosted: use managed Postgres with encryption at rest enabled.
- **Priority**: P2 — must fix before real user data in hosted environment

## CD-005: No data retention or deletion policy
- **Status**: Open
- **Phase**: Boilerplate scaffold
- **What**: No mechanism for data expiry, user data export, or account deletion.
- **Why**: Deferred from the scaffold; call data is now stored (diagnostic snapshots, see CD-020), so this is no longer theoretical.
- **Affects**: COPPA (parental deletion rights), FERPA (access/amendment rights), SOC 2 (data lifecycle)
- **Remediation**: Design retention policies for call logs, contacts, and account data. Implement hard-delete capability for account removal. Add data export endpoint.
- **Priority**: P2 — must fix before paid users

## CD-006: Phone schedules lack timezone field
- **Status**: Mostly Resolved (backend) — frontend selector pending
- **Phase**: Parental controls (v1) → fixed in `specs/2026-06-27_bugfix_scheduleTimezone/`
- **What**: Phone schedules stored active_start/active_end as naive times, pushed to VoIP.ms with no timezone. VoIP.ms evaluates Time Conditions in US Eastern, so non-Eastern lines were enforced at the wrong wall-clock time (a Mountain line went to voicemail at 6:30 PM local). `_is_in_active_window` also used naive server time.
- **Why**: MVP assumed the server is colocated with the phone. This never held in production (Railway/UTC server, Mountain phone, VoIP.ms/Eastern enforcement).
- **Affects**: COPPA (accurate parental controls enforcement)
- **Resolution (2026-06-27)**: Added per-line `timezone` field to `ParentalControls`. Schedule windows are converted from the line's IANA zone → US Eastern (`app/schedule_timezone.py`, `VOIPMS_REFERENCE_TZ`) before pushing time conditions. `_is_in_active_window` is now timezone-aware and overnight-capable. Overnight hours are pushed to VoIP.ms since 2026-12-07 (split into evening and morning ranges). Migration backfills the original production line to `America/Denver`.
- **Remaining**: Management timezone selector shipped (2026-06-28, `specs/2026-06-28_feature_timezoneAndTrustedCallers/`). Onboarding capture deferred (needs `Phone.timezone` applied at enable-time). New lines default to `America/New_York` until set. Non-DST zones (e.g. Arizona) need a scheduled re-push at DST transitions (separate ticket).
- **Priority**: P2 — frontend selector should land before a multi-timezone user base

## CD-007: Hand-written TypeScript API types not yet generated via orval
- **Status**: Open
- **Phase**: Parental controls (v1)
- **What**: TypeScript types in `frontend/src/types/` are hand-written to match Pydantic models instead of being auto-generated from the OpenAPI spec via orval.
- **Why**: orval codegen pipeline not yet set up. Hand-written types were faster for initial feature development.
- **Affects**: Type drift risk between backend and frontend
- **Remediation**: Configure orval to generate TypeScript types and request functions from FastAPI's OpenAPI spec. Replace hand-written types with generated ones. Add `pnpm run generate-api` to CI.
- **Priority**: P2 — should fix before adding more API endpoints

## CD-008: Hardcoded placeholder user identity for credential lookup
- **Status**: Resolved
- **Phase**: Env var removal chore → Auth & User Management (PR #8)
- **What**: All routers use `PLACEHOLDER_USER_ID` (a hardcoded UUID) to look up VoIP.ms credentials from the DB.
- **Resolution**: `PLACEHOLDER_USER_ID` replaced with `get_current_user_id` dependency that extracts user ID from JWT token. All routers now use the authenticated user's identity.

## CD-009: No token revocation mechanism
- **Status**: Resolved
- **Phase**: Auth & User Management (PR #8) → PR #8 review fixes
- **What**: JWTs were valid for 24 hours with no server-side revocation mechanism.
- **Resolution**: Access tokens reduced to 60 minutes. Refresh token rotation implemented (7-day, SHA-256 hashed in DB, rotated on each use). Logout revokes all refresh tokens for the user. See `product-knowledge/standards/auth-strategy.md`.
- **Remaining**: Access tokens are still stateless (no server-side blacklist). The 60-minute window is acceptable for MVP. For stricter revocation, a Redis-backed token blacklist could be added later.

## CD-010: No rate limiting on authentication endpoints
- **Status**: Resolved
- **Phase**: Auth & User Management (PR #8) → PR #8 review fixes
- **What**: Auth endpoints had no rate limiting.
- **Resolution**: slowapi (in-memory store) applied: `/auth/login` 5/min, `/auth/register` 5/min, `/auth/token` 10/min per IP. Returns 429 after threshold.
- **Remaining**: In-memory store resets on server restart and doesn't share state across workers. For hosted deployment, switch to Redis-backed store.

## CD-011: JWT stored in localStorage (XSS exposure)
- **Status**: Resolved
- **Phase**: Auth & User Management (PR #8) → httpOnly cookie migration
- **What**: JWT tokens were stored in `localStorage`, which is accessible to any JavaScript on the page.
- **Resolution**: JWT is now stored in an httpOnly, SameSite=Lax cookie set by the backend. The frontend never sees or manages the token. `Secure` flag is controlled by `SECURE_COOKIES` env var (enabled in production). CSRF is mitigated by SameSite=Lax (blocks cross-origin POST from third-party sites).

## CD-012: No audit logging for authentication events
- **Status**: Open
- **Phase**: Auth & User Management (PR #8)
- **What**: Login attempts (successful and failed), account creation, OAuth linking, and logout generate no audit trail. Related to CD-003 but specifically for auth events.
- **Why**: Structured logging (CD-003) not yet implemented.
- **Affects**: SOC 2 (monitoring), NIST (AU family), FERPA (access records), COPPA (access monitoring)
- **Remediation**: When structured logging (CD-003) is implemented, add explicit auth event logging: login success/failure (without credentials), registration, OAuth linking, token refresh, logout.
- **Priority**: P1 — must fix before any deployment with real user data

## CD-013: No password reset or change flow
- **Status**: Partially resolved
- **Phase**: Auth & User Management (PR #8) → password reset (`feature/password-reset`)
- **What**: Users who register with email/password had no way to reset a forgotten password or change their current password.
- **Resolution**: Password reset shipped: "Forgot password?" emails a one-hour link when SMTP is configured (off by default), and any household member can make a 24-hour one-time link for another member in Settings > Family. Tokens are hashed, single-use and rate-limited. See `standards/auth-strategy.md` § Password Reset.
- **Remaining**: No authenticated `/auth/change-password` for a signed-in person who knows their password (they can ask a family member for a link today). Add it, rate-limited, invalidating outstanding reset tokens and refresh tokens like a reset does.
- **Affects**: NIST (IA family — credential management), SOC 2 (access control)
- **Priority**: P2 — must fix before public launch with password auth enabled

## CD-014: Test-stack deprecation (httpx/Starlette TestClient) and CI/local dependency drift
- **Status**: Open
- **Phase**: Test-suite hardening (PR #17)
- **What**: The backend test run emits a `StarletteDeprecationWarning` at import of `fastapi.testclient`: "Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead." It is library-level (not our code) and benign — the suite passes (654 tests). Notably it appears **in CI but not locally**: the local venv resolves starlette 0.52.1 / fastapi 0.135.1 / httpx 0.28.1 (no warning), while CI resolves a newer starlette that emits it. Root cause is that Python deps are not pinned to a lockfile, so CI and local environments diverge.
- **Why**: Test-only warning with no functional or user-data impact; the real fix (httpx2 migration) is a dependency change that doesn't belong in a test-validity PR.
- **Affects**: Reproducibility (CI vs local parity), future test-stack breakage when Starlette drops the `httpx`-backed TestClient.
- **Remediation**: (1) Pin backend dependencies via a lockfile (uv/poetry) so CI and local resolve identically. (2) When migrating, evaluate `httpx2` (or whatever Starlette's TestClient then requires) and update accordingly. Stopgap if log noise becomes a problem: a targeted `filterwarnings` ignore in pytest config — but prefer pinning so the signal isn't masked.
- **Priority**: P3 — cleanup; no functional impact, but the dependency pinning (1) is worth doing before the warning becomes a hard break.

## CD-015: VoIP.ms credentials / raw upstream errors could reach logs and clients
- **Status**: Resolved (2026-06-28, `fix/voipms-error-leaks`)
- **Phase**: Recombobulate 2026-06-28 (`specs/2026-06-28_recombobulate/`)
- **What**: Three leak paths in the VoIP.ms integration. (1) Credentials are sent as GET query params; on an HTTP error `httpx.HTTPStatusError` stringifies the full request URL — including `api_password` — and routers logged that exception (`logger.error(..., exc)`). (2) The wizard `no_provision` branch interpolated the raw upstream error message into the client-facing 422 detail, contradicting its own adjacent comment. (3) The non-success DEBUG log dumped the entire response dict (sub-account names, DIDs, voicemail emails).
- **Why**: Latent — VoIP.ms returns HTTP 200 + JSON status for API errors, so `raise_for_status` rarely fires; the wizard branch and DEBUG log were the live paths.
- **Affects**: SOC 2 (confidentiality), NIST (credential handling), COPPA/FERPA (PII minimization in logs)
- **Remediation (done)**: `_call` now converts `HTTPStatusError` to a credential-free `VoipMsError` at the source (`from None`); the wizard branch logs the detail server-side and returns a generic message; the DEBUG log records only the status code. Regression test `test_http_error_does_not_leak_credentials` asserts the secret never appears in the raised error.
- **Priority**: P1 — resolved.

## CD-016: Single global encryption key for all tenants' provider credentials
- **Status**: Open
- **Phase**: Open-core managed service (`specs/2026-07-11_feature_openCoreManagedService/`, WS5)
- **What**: Every `provider_account.encrypted_credentials` row is encrypted with the one deployment-wide Fernet `ENCRYPTION_KEY`. There are no per-tenant (per-account) keys, so a leak of that key exposes every account's stored credentials at once, and one household's credentials cannot be revoked cryptographically on their own.
- **Why**: Acceptable for self-hosted deployments, which hold one household. Per-tenant keys (envelope encryption with a KMS) add infrastructure that the open-core work does not need.
- **Affects**: SOC 2 (encryption, key management), NIST (SC-12, SC-28), COPPA (protection of data about children)
- **Remediation**: Envelope encryption: a data key per account, wrapped by a key held in a managed KMS/secrets manager; key rotation and re-wrap procedure. Builds on CD-002 (move `ENCRYPTION_KEY` out of `.env`). Note this does **not** mitigate CD-018: delegated rows under shared tenancy hold no secret.
- **Priority**: P2 — deferred; priority raised by the managed-service launch (must fix before a hosted multi-tenant deployment holds per-household credentials)

## CD-017: No managed-service DPA, terms of service, or privacy policy
- **Status**: Open
- **Phase**: Open-core managed service (`specs/2026-07-11_feature_openCoreManagedService/`, WS5)
- **What**: A managed deployment makes HowdyBox the provider account holder and the operator holding households' telephony configuration and call metadata for phones used by children. There is no data processing agreement, terms of service, or privacy policy covering that role, and the privacy commitments in `MISSION.md` (no call audio, minimal metadata retention, data export) are not yet written down as binding terms.
- **Why**: Legal documents belong to the managed-service launch, which is tracked outside this repository.
- **Affects**: COPPA (parental notice, consent, access and deletion), FERPA (scope statement), SOC 2 (privacy criteria)
- **Remediation**: Draft, legally review, and publish a DPA, ToS, and privacy policy as part of the managed-service launch work (private repository). They must match the two-track stance in `MISSION.md` and the COPPA/FERPA posture in `philosophies/compliance-awareness.md`, and depend on CD-005 (retention, deletion, export) being implemented.
- **Priority**: P1 — must exist before the managed service accepts any household

## CD-018: Shared provider credential reaches every household under shared tenancy
- **Status**: Open (partially mitigated by design)
- **Phase**: Open-core managed service (`specs/2026-07-11_feature_openCoreManagedService/`, WS5/WS6; added to the spec 2026-11-29)
- **What**: Under `shared` provider tenancy one provider API credential serves the whole deployment, so it reaches every household's telephony configuration (DIDs, filters, time conditions, sub-accounts) and call metadata. The provider enforces no boundary between households; HowdyBox is the only isolation boundary. Per-tenant encryption keys (CD-016) do not mitigate this: `delegated` credential rows hold no secret, only a resolver name and the household's scope.
- **Why**: A reseller-style provider account has one API credential by construction.
- **Affects**: SOC 2 (logical access, least privilege), NIST (AC-6, IA-5, AU family), COPPA (protection of data about children)
- **Mitigations in scope of the spec**: WS1 (account-scoped per-DID tables, ownership hard-fail) and WS6 (provider-scope checks on every provider read and write) as the isolation boundary; the deployment credential held outside the database (environment or secret store), rotated in one place.
- **Remediation (deferred)**: A documented rotation procedure for the deployment credential, and an access audit trail recording each use of it (which account, which operation), building on CD-003.
- **Priority**: P1 — rotation procedure and audit trail must exist before a shared-tenancy deployment holds real households

## CD-019: Unscoped time-condition read under shared tenancy
- **Status**: Open (accepted, bounded)
- **Phase**: Open-core managed service (`specs/2026-07-11_feature_openCoreManagedService/`, WS6 "Known limits"; added to the spec 2026-11-29)
- **What**: The provider's time-condition listing (`getTimeConditions`) cannot be scoped to one household, so under shared tenancy each use reads the whole deployment's time conditions and HowdyBox filters them to the household afterwards. Other households' entries are held in memory for that request only, never returned and never logged.
- **Why**: Provider API limitation; no scoped alternative exists.
- **Affects**: Data minimization (COPPA, SOC 2 privacy criteria); also a cost that grows with the number of households.
- **Remediation**: Keep the WS6 filter as the boundary (with tests that other households' entries never reach a response or log). Future: caching, or a provider-side scoped alternative if one becomes available.
- **Priority**: P3 — bounded by the WS6 filter; revisit as household count grows

## CD-020: Diagnostic snapshots keep raw call records indefinitely
- **Status**: Open
- **Phase**: VoIP diagnostic tool (`specs/2026-03-05_feature_voipDiagnostic/`); logged 2026-11-30 from the PR #41 review
- **What**: `DiagnosticSnapshot.raw_data` (`backend/app/models/snapshot.py`) stores the provider responses captured for a snapshot, including inbound call records (`cdr_inbound`: caller numbers, times, durations), in Postgres with no expiry. Allowed contacts (names and numbers) are also stored for as long as the household keeps them.
- **Why**: Snapshots are useful for debugging line problems after the fact; no retention rule was set when the tool was built.
- **Affects**: COPPA (data minimization, retention limits for data about children), SOC 2 (data lifecycle)
- **Remediation**: Set a retention period for snapshots (or drop call records from stored snapshots) and enforce it with a scheduled cleanup; include snapshots in the CD-005 export and deletion design.
- **Priority**: P1 before a managed launch; P2 for self-host

## CD-021: Invitation acceptance does not verify ownership of the email address
- **Status**: Open
- **Phase**: Invitation onboarding seams (`specs/2026-11-30_feature_invitationOnboardingSeams/`, S1); logged 2026-11-30
- **What**: Whoever registers or signs in with an address that has a pending invitation joins that household, under either registration policy; under `invitation_only` the invitation is also the only way in. Core never proves the person controls the address itself. Google sign-in is refused unless Google reports the address as verified (`email_verified`), so it proves control for Google; Facebook's login reports no equivalent flag, and the password path proves nothing. The household holds call metadata and contacts about minors.
- **Why**: Core sends no email by default; email verification is a separate, deferred spec. (Since the password-reset work, core can confirm an address when SMTP is set up, `user.email_verified_at`, but invitations don't require it yet.)
- **Affects**: COPPA (verifiable parental consent, access to children's data), SOC 2 (access control), NIST (IA family)
- **Remediation**: The email-verification spec (deferred by the invitation onboarding seams spec): a single-use, time-limited token sent to the invited address and required before the membership is created.
- **Priority**: P1 before any `invitation_only` deployment that onboards households the operator does not know; P2 for a single-family self-host

## CD-022: Adapter settings (including the line password) can be read again after setup
- **Status**: Open (accepted)
- **Phase**: Family app redesign, PR 3 (`GET /api/v1/phones/{did}/adapter-settings`); logged 2026-12-06
- **What**: A household member can read the values the phone's adapter needs, including the line (SIP) password, at any time. Before this, the password was shown only during setup. It is decrypted per request, returned only for a phone the caller's household owns (404 otherwise), and never logged.
- **Why**: A household that resets or replaces its adapter needs the values again; without this the only path is running setup a second time.
- **Affects**: SOC 2 (access control, credential handling), NIST (IA family). Every member of the household can read it; there are no roles.
- **Remediation**: Record each read in the access audit trail (CD-003) once it exists; consider restricting to an owner role if roles are added; consider rotating the line password on demand instead of redisplaying it.
- **Priority**: P3 for a single-family self-host; P2 before a managed launch

## CD-023: A password reset does not end other signed-in sessions at once
- **Status**: Open
- **Phase**: Password reset (`feature/password-reset`)
- **What**: Completing a reset revokes every refresh token for the person, but access tokens already issued are stateless JWTs and stay valid until they expire (up to 60 minutes). There is no session version/epoch to bump. Someone signed in elsewhere (the reason a person may be resetting) keeps access for up to an hour.
- **Why**: No session-epoch mechanism exists (CD-009 "Remaining"); building one was out of scope for the reset feature.
- **Affects**: NIST (IA-5, AC-12), SOC 2 (access control)
- **Remediation**: Add `user.session_epoch` (int), put it in the access token, check it in `get_current_user_id`, and bump it on password reset/change and on "sign out everywhere". Alternatively shorten access tokens.
- **Priority**: P2 — before paid users

## CD-024: Password-reset rate limits are in memory
- **Status**: Open
- **Phase**: Password reset (`feature/password-reset`)
- **What**: The per-IP (slowapi) and per-address (`password_reset_email_limit`) limits on "Forgot password?" live in process memory: they reset on restart and are not shared across workers or replicas, so the real ceiling is limit × processes. Same store as CD-010. The per-address limit (3 an hour) also lets anyone who knows a confirmed address send it up to about 72 reset emails a day, or use up its hourly allowance so the person's own request sends nothing; both are usual for this kind of limit. (Per-IP limits key on the visitor's real address since v1.5.5: nginx passes it from `TRUSTED_EDGE_CIDRS` and uvicorn trusts it from `FORWARDED_ALLOW_IPS`; see DEPLOY.md.)
- **Why**: Consistent with the existing auth rate limits; no shared store (Redis) yet.
- **Affects**: SOC 2 (abuse prevention); email-sending reputation for the deployment
- **Remediation**: Move both limiters to a shared store when CD-010 does; consider a per-address limit on reset emails sent per day as well as per hour.
- **Priority**: P3

## CD-025: Member-made reset links rely on trust between household members
- **Status**: Open
- **Phase**: Password reset security review (`feature/password-reset`)
- **What**: Any member with a password can make a reset link for any other password member of the same household, after re-entering their own password. There are no roles (every member has the same rights; see CD-001's single role), so one adult can take over another adult's account. The target is told by email only when email is set up **and** their address is confirmed; otherwise the link is made silently. Members who sign in only with Google/Facebook cannot make links, because core has no recent-sign-in signal to re-authenticate them (refreshing renews the access token's `iat`). Existing users start with unconfirmed addresses, so until they confirm, "Forgot password?" sends them nothing and notices don't reach them.
- **Why**: A household is a small, trusted group, and a member-made link is the only recovery path when email isn't configured. Roles and a sign-in-time claim are larger changes.
- **Affects**: SOC 2 (access control, change notification), NIST (IA-5, AC-2)
- **Remediation**: Add roles (an owner/guardian role allowed to issue links, or a per-household setting); add an `auth_time` claim set at sign-in (kept across refresh) so provider-only members can re-authenticate by signing in again; record link issuance in the audit log once CD-012 lands; prompt existing users to confirm their address.
- **Priority**: P2 — before a managed service onboards households it doesn't know
- **Note for email change**: there is no way to change a user's email today. Whoever adds one must clear `email_verified_at` and end that user's outstanding `email_confirmation` tokens in the same change, because confirmation tokens are tied to the user, not to an address.

