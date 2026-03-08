# Compliance Debt Register

Tracks architectural decisions that defer compliance requirements. Each entry must include a remediation plan.

---

## CD-001: No authentication on API endpoints
- **Status**: Open
- **Phase**: Boilerplate scaffold
- **What**: API endpoints are unauthenticated during initial scaffold. No RBAC, no session management.
- **Why**: Auth is out of scope for boilerplate — need to validate the stack first.
- **Affects**: SOC 2 (access control), NIST (AC family), COPPA (parental verification)
- **Remediation**: Implement auth (Auth.js or FastAPI authlib) before any real user data flows through the system. Design RBAC with at least parent/admin roles from the start.
- **Priority**: P1 — must fix before any deployment with real data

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
- **Why**: No data to retain or delete yet.
- **Affects**: COPPA (parental deletion rights), FERPA (access/amendment rights), SOC 2 (data lifecycle)
- **Remediation**: Design retention policies for call logs, contacts, and account data. Implement hard-delete capability for account removal. Add data export endpoint.
- **Priority**: P2 — must fix before paid users

## CD-006: Phone schedules lack timezone field
- **Status**: Open
- **Phase**: Parental controls (v1)
- **What**: Phone schedules store active_start/active_end as naive times. The `_is_in_active_window` check uses server local time, which assumes the server is colocated with the phone.
- **Why**: Timezone selection adds UI complexity and requires per-DID storage. Server local time is acceptable for MVP self-hosted deployments.
- **Affects**: COPPA (accurate parental controls enforcement)
- **Remediation**: Add a `timezone` field to `ParentalControls` model scoped to the phone's physical location (not the server or the user's browser). Convert schedule times to the DID's timezone before comparison. Expose timezone selector in the frontend.
- **Priority**: P2 — should fix before multi-timezone user base

## CD-007: Hand-written TypeScript API types not yet generated via orval
- **Status**: Open
- **Phase**: Parental controls (v1)
- **What**: TypeScript types in `frontend/src/types/` are hand-written to match Pydantic models instead of being auto-generated from the OpenAPI spec via orval.
- **Why**: orval codegen pipeline not yet set up. Hand-written types were faster for initial feature development.
- **Affects**: Type drift risk between backend and frontend
- **Remediation**: Configure orval to generate TypeScript types and request functions from FastAPI's OpenAPI spec. Replace hand-written types with generated ones. Add `pnpm run generate-api` to CI.
- **Priority**: P2 — should fix before adding more API endpoints

## CD-008: Hardcoded placeholder user identity for credential lookup
- **Status**: Open
- **Phase**: Env var removal chore
- **What**: All routers use `PLACEHOLDER_USER_ID` (a hardcoded UUID) to look up VoIP.ms credentials from the DB. This means every API request implicitly assumes a single user identity, with no actual authentication.
- **Why**: Auth (CD-001) is not yet implemented. The env var removal required per-user credential lookup, so a placeholder was introduced as a bridge.
- **Affects**: SOC 2 (access control, identity), NIST (AC/IA families), COPPA (parental verification)
- **Remediation**: When auth is implemented (CD-001), replace `PLACEHOLDER_USER_ID` with the authenticated user's ID from the session/token. Remove the constant from `dependencies.py`.
- **Priority**: P1 — must fix before any deployment with real data (blocked by CD-001)
