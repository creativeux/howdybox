# Plan: Invite a Family Member

## Persona Notes

### Architect
The biggest impact of this feature is introducing the **Account** entity. Today, `user_id` is the tenant key everywhere — `VoipmsAccount`, `Phone`, `WizardSession`, `DiagnosticSnapshot` all hang off `user_id`. This feature requires a pivot from user-scoped to account-scoped tenancy. That migration is the hardest part of this feature and must be done carefully.

### Product Manager
This is a high-value quality-of-life feature. Two-parent households are the norm, and locking management to one login is a real friction point. The scope is deliberately narrow: equal-access parents, no roles, no permissions. Email notifications deferred — the invitation is just a database record for now, fulfilled on registration.

### QA Engineer
Key risk areas: race conditions on concurrent invitation fulfillment, edge cases around removing the last parent, session invalidation when a parent is removed, and the auto-link-on-registration hook (must be atomic). The conflict case (invited user already belongs to another account) needs clear error handling.

---

## High-Level Approach

### Phase 1: Introduce the Account Entity (Data Model Migration)

This is the foundational change. Everything else depends on it.

**What changes:**
- New `Account` table — represents a household. Has an `id` and basic metadata (`name`, `created_at`).
- New `AccountMembership` join table — links `User` ↔ `Account` (many-to-many, but MVP restricts users to one account).
- Existing `user_id` foreign keys on `VoipmsAccount`, `Phone`, `WizardSession`, `DiagnosticSnapshot` migrate to `account_id`.
- The existing `User.role` field (OWNER/MEMBER) moves to `AccountMembership` or is dropped entirely since all parents are equal in this iteration.

**Migration strategy:**
1. Add `Account` and `AccountMembership` tables.
2. Add `account_id` columns to existing tables (nullable initially).
3. Data migration: for every existing user, create an `Account`, create an `AccountMembership`, and backfill `account_id` on their owned records.
4. Make `account_id` columns non-nullable; drop `user_id` columns from tables that migrated.
5. Update all queries from `WHERE user_id = ?` to `WHERE account_id = ?`.

**Architect concern**: This is a breaking schema change. It must be a single, well-tested Alembic migration with both upgrade and downgrade paths. All service-layer code that currently resolves tenant scope via `user_id` must be updated to resolve via `account_id` (looked up from the authenticated user's membership).

### Phase 2: Invitation + Auto-Linking

**New model:**
- `AccountInvitation` table — `id`, `account_id`, `invited_by_user_id`, `email`, `status` (pending/fulfilled/cancelled), `fulfilled_at`, `cancelled_at`, `created_at`.

No tokens, no expiry, no email delivery. Just a record of intent.

**New endpoints (Service → Repository pattern):**
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/account/invitations` | Create invitation by email |
| GET | `/api/account/invitations` | List pending/fulfilled invitations |
| DELETE | `/api/account/invitations/{id}` | Cancel a pending invitation |

**Invitation flow:**
1. Parent enters email → backend checks if a user with that email exists.
2. **User exists + no account**: immediately create `AccountMembership`, mark invitation as fulfilled.
3. **User exists + has account**: return error ("This user already belongs to another account.").
4. **User exists + same account**: return message ("This user is already a member of your account.").
5. **User doesn't exist**: create `AccountInvitation` with status `pending`.

**Auto-link on registration:**
- During user registration (sign-up or first OAuth login), check for pending `AccountInvitation` records matching the new user's email.
- If found: create `Account` membership, mark invitation as fulfilled.
- If not found: create a new `Account` for the user (they're a solo household).

**QA concerns:**
- Race condition: user registers at the same moment an invitation is created for their email. The auto-link check and invitation creation must handle this gracefully (idempotent).
- An invitation for an email that is already pending should be a no-op or return a clear message.

### Phase 3: Member Management

**New endpoints:**
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/account/members` | List account members |
| DELETE | `/api/account/members/{user_id}` | Remove a member |

**Business rules:**
- Any parent can remove any other parent (equal access).
- Cannot remove the last parent on an account (409 Conflict).
- Removing a parent: delete `AccountMembership`, revoke their refresh tokens.

**QA concerns:**
- Race condition: two parents simultaneously removing each other. The "last parent" check must be atomic (SELECT ... FOR UPDATE or equivalent).
- Session invalidation: removed parent's refresh tokens should be revoked. On next API call, they get a 401.

### Phase 4: Frontend

**New pages/components:**
- **Account Settings page** (`/settings/account`) — shows members list, pending invitations, invite form.

**State management:**
- `useAccountMembers()` hook — fetches members via TanStack Query.
- `useAccountInvitations()` hook — fetches invitations via TanStack Query.
- `useInviteActions()` hook — mutations for create, cancel.

---

## New Database Tables Summary

```
Account
├── id: UUID (PK)
├── name: str (e.g., "The Smith Family")
├── created_at: datetime

AccountMembership
├── id: UUID (PK)
├── account_id: UUID (FK → Account)
├── user_id: UUID (FK → User)
├── joined_at: datetime
├── UNIQUE(account_id, user_id)

AccountInvitation
├── id: UUID (PK)
├── account_id: UUID (FK → Account)
├── invited_by_user_id: UUID (FK → User)
├── email: str (indexed)
├── status: str (pending | fulfilled | cancelled)
├── fulfilled_at: datetime | None
├── cancelled_at: datetime | None
├── created_at: datetime
```

## Dependencies

- **Phase 1 (Account entity)** must land before Phases 2-4. It's the biggest risk and should be its own PR.

## Risks

| Risk | Mitigation |
|------|------------|
| Account migration breaks existing queries | Comprehensive test coverage before migration; staged rollout (add columns → backfill → swap → drop) |
| Race condition on auto-link during registration | Atomic check-and-link in a single transaction |
| Race condition on last-parent removal | Database-level atomic check (row locking) |

## Implementation Order

1. **Account entity + migration** (Phase 1) — standalone PR, high risk
2. **Invitation + auto-linking** (Phase 2) — depends on Phase 1
3. **Member management** (Phase 3) — depends on Phase 1, can parallel with Phase 2
4. **Frontend** (Phase 4) — depends on Phases 2 + 3
