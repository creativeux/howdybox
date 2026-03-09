# Spec: Invite a Family Member

## Overview

Introduce the `Account` entity as the household-level tenant, pivot all resource ownership from `user_id` to `account_id`, and add an invitation system that links family members to a shared account.

---

## Phase 1: Account Entity + Migration

### New Models

#### `Account` (table: `account`)

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | UUID | PK, default uuid4 | |
| name | str | not null | Default: `"{user.name}'s Account"` on auto-creation |
| created_at | datetime | not null, default now(UTC) | |

#### `AccountMembership` (table: `account_membership`)

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | UUID | PK, default uuid4 | |
| account_id | UUID | FK → account.id, indexed | |
| user_id | UUID | FK → user.id, indexed, unique | unique enforces one-account-per-user MVP constraint |
| joined_at | datetime | not null, default now(UTC) | |
| | | UNIQUE(account_id, user_id) | composite unique for data integrity |

#### File: `backend/app/models/account.py`

```python
class Account(SQLModel, table=True):
    __tablename__ = "account"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AccountMembership(SQLModel, table=True):
    __tablename__ = "account_membership"
    __table_args__ = (
        UniqueConstraint("account_id", "user_id"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="account.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", unique=True, index=True)
    joined_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
```

### Schema Migrations

**Tables gaining `account_id`:**

| Table | Current tenant key | New tenant key | Notes |
|-------|-------------------|----------------|-------|
| `voipms_account` | `user_id` (unique) | `account_id` (unique) | Shared household credentials |
| `phone` | `user_id` | `account_id` | Phones belong to household |
| `diagnostic_snapshot` | `user_id` (optional) | `account_id` (optional) | Keep `user_id` too — records who ran it |

**Tables staying `user_id`:**

| Table | Reason |
|-------|--------|
| `user` | Identity table — no tenant key needed |
| `oauth_account` | Per-user auth identity |
| `auth_code` | Per-user auth flow |
| `refresh_token` | Per-user session |
| `wizard_session` | Per-user activity (output goes to account) |
| `parental_controls` | Keyed by DID, not user — no change |
| `allowed_contact` | Keyed by DID — no change |
| `phone_schedule` | Keyed by DID — no change |

### Alembic Migration Strategy

Single migration, 5 steps:

1. **Create tables**: `account`, `account_membership`.
2. **Add nullable columns**: `account_id` on `voipms_account`, `phone`, `diagnostic_snapshot`.
3. **Data migration** (in `op.execute` SQL):
   - For each row in `user`: INSERT into `account` (id=new UUID, name=`user.name || "'s Account"`).
   - INSERT into `account_membership` (account_id=new account, user_id=user.id).
   - UPDATE `voipms_account` SET account_id = (SELECT account_id FROM account_membership WHERE user_id = voipms_account.user_id).
   - UPDATE `phone` SET account_id = (SELECT account_id FROM account_membership WHERE user_id = phone.user_id).
   - UPDATE `diagnostic_snapshot` SET account_id = (SELECT account_id FROM account_membership WHERE user_id = diagnostic_snapshot.user_id).
4. **Make non-nullable**: ALTER `voipms_account.account_id` NOT NULL, `phone.account_id` NOT NULL. (`diagnostic_snapshot.account_id` stays nullable for legacy snapshots.)
5. **Drop old columns**: DROP `voipms_account.user_id`, `phone.user_id`. Add UNIQUE constraint on `voipms_account.account_id`. (`diagnostic_snapshot` keeps `user_id` to track who ran it.)

**Downgrade**: reverse — recreate `user_id` columns, backfill from `account_membership`, drop `account`/`account_membership`.

### `User.role` Field

Drop `UserRole` enum and `User.role` column. All parents are equal; there's no owner/member distinction at the user level. If roles are needed later, they go on `AccountMembership`.

Migration step: DROP column `user.role`.

### New Dependency: `get_current_account_id`

**File**: `backend/app/dependencies.py`

```python
async def get_current_account_id(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> uuid.UUID:
    """Resolve the authenticated user's account. Returns account_id."""
    membership = await session.exec(
        select(AccountMembership).where(AccountMembership.user_id == user_id)
    )
    result = membership.first()
    if not result:
        raise HTTPException(403, "User is not a member of any account")
    return result.account_id
```

JWT stays `sub=user_id`. Account is resolved via DB lookup. This keeps auth simple and avoids token invalidation issues when account membership changes.

### Repository Changes

All repositories that currently take `user_id` for tenant scoping switch to `account_id`:

#### `voipms_account.py`
| Method | Before | After |
|--------|--------|-------|
| `get_by_user(user_id)` | `WHERE user_id = ?` | Rename to `get_by_account(account_id)`, `WHERE account_id = ?` |
| `create(user_id, ...)` | `user_id` column | `create(account_id, ...)`, `account_id` column |
| `update_credentials(user_id, ...)` | `WHERE user_id = ?` | `update_credentials(account_id, ...)`, `WHERE account_id = ?` |

#### `phone.py`
| Method | Before | After |
|--------|--------|-------|
| `get_by_user(user_id)` | `WHERE user_id = ?` | Rename to `get_by_account(account_id)`, `WHERE account_id = ?` |
| `get_by_did(did, user_id)` | `WHERE did = ? AND user_id = ?` | `get_by_did(did, account_id)`, `WHERE did = ? AND account_id = ?` |
| `create(user_id, ...)` | `user_id` column | `create(account_id, ...)`, `account_id` column |

#### `wizard.py` (repository)
No change — WizardSession stays user-scoped. But `WizardService` methods that create Phone or access VoipmsAccount will resolve account_id.

#### `snapshot.py` (repository)
| Method | Before | After |
|--------|--------|-------|
| `list_snapshots(did, user_id)` | `WHERE user_id = ?` | `list_snapshots(did, account_id)`, `WHERE account_id = ?` |
| `get_report(snapshot_id, user_id)` | `WHERE user_id = ?` | `get_report(snapshot_id, account_id)`, `WHERE account_id = ?` |
| `capture(..., user_id)` | Sets `user_id` | `capture(..., account_id, user_id)` — sets both |

### Service Changes

Services that accept `user_id` for tenant scoping switch to `account_id`. Auth-related services keep `user_id`.

#### `wizard.py` (service)
- All methods currently take `user_id`. They continue to take `user_id` for WizardSession scoping.
- Add `account_id` parameter to methods that create/read account-scoped resources (Phone, VoipmsAccount).
- `_get_client(user_id)` → `_get_client(account_id)` (VoipmsAccount is now per-account).
- `_build_status(ws, user_id)` → `_build_status(ws, user_id, account_id)` (phones are per-account).

#### `snapshot.py` (service)
- `capture(account, did, user_id)` → `capture(account, did, account_id, user_id)`.
- `list_snapshots(did, user_id)` → `list_snapshots(did, account_id)`.
- `get_report(snapshot_id, user_id)` → `get_report(snapshot_id, account_id)`.

#### `auth.py` (service)
- `get_user_profile(user_id)` — add account info to the response (account name, account_id).
- Registration flows updated (see Phase 2).

#### Services using `get_voipms_client`
`get_voipms_client(session, user_id)` → `get_voipms_client(session, account_id)`. This affects routers for: balance, cdr, diagnostics, remediation, parental_controls.

### Router Changes

Routers that inject `user_id = Depends(get_current_user_id)` for tenant scoping switch to `account_id = Depends(get_current_account_id)`. Some routers need both (e.g., wizard needs user_id for session + account_id for resources).

| Router | Current | After |
|--------|---------|-------|
| `wizard.py` | `user_id` only | `user_id` + `account_id` |
| `balance.py` | `user_id` → `get_voipms_client` | `account_id` → `get_voipms_client` |
| `cdr.py` | `user_id` → `get_voipms_client` | `account_id` → `get_voipms_client` |
| `diagnostics.py` | `user_id` | `account_id` + `user_id` (for snapshot authorship) |
| `parental_controls.py` | `user_id` → `get_voipms_client` | `account_id` → `get_voipms_client` |
| `auth.py` | `user_id` only | No change (auth is per-user) |
| `health.py` | None | No change |

### Response Model Changes

#### `UserResponse`
Remove `role` field. Add `account_id` and `account_name`.

```python
class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str
    has_voipms_credentials: bool
    account_id: str
    account_name: str
    created_at: str
```

---

## Phase 2: Invitation + Auto-Linking

### New Model

#### `AccountInvitation` (table: `account_invitation`)

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| id | UUID | PK, default uuid4 | |
| account_id | UUID | FK → account.id, indexed | |
| invited_by_user_id | UUID | FK → user.id | |
| email | str | indexed | Normalized (strip + lower) |
| status | InvitationStatus | not null, default PENDING | |
| fulfilled_at | datetime \| None | | Set when user is linked |
| cancelled_at | datetime \| None | | Set when cancelled |
| created_at | datetime | not null, default now(UTC) | |

```python
class InvitationStatus(StrEnum):
    PENDING = "pending"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"


class AccountInvitation(SQLModel, table=True):
    __tablename__ = "account_invitation"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    account_id: uuid.UUID = Field(foreign_key="account.id", index=True)
    invited_by_user_id: uuid.UUID = Field(foreign_key="user.id")
    email: str = Field(index=True)
    status: InvitationStatus = Field(
        default=InvitationStatus.PENDING, sa_type=AutoString()
    )
    fulfilled_at: datetime | None = Field(default=None)
    cancelled_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
```

### New Repository: `backend/app/repositories/account.py`

```python
class AccountRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # --- Account ---
    async def create_account(self, name: str) -> Account: ...
    async def get_account(self, account_id: UUID) -> Account | None: ...

    # --- Membership ---
    async def get_membership_by_user(self, user_id: UUID) -> AccountMembership | None: ...
    async def get_members(self, account_id: UUID) -> list[AccountMembership]: ...
    async def create_membership(self, account_id: UUID, user_id: UUID) -> AccountMembership: ...
    async def remove_membership(self, account_id: UUID, user_id: UUID) -> None: ...
    async def count_members(self, account_id: UUID) -> int: ...

    # --- Invitations ---
    async def create_invitation(
        self, account_id: UUID, invited_by: UUID, email: str
    ) -> AccountInvitation: ...
    async def get_pending_invitations(self, account_id: UUID) -> list[AccountInvitation]: ...
    async def get_all_invitations(self, account_id: UUID) -> list[AccountInvitation]: ...
    async def get_pending_invitation_by_email(self, email: str) -> AccountInvitation | None: ...
    async def get_pending_invitation_by_email_and_account(
        self, email: str, account_id: UUID
    ) -> AccountInvitation | None: ...
    async def get_invitation(self, invitation_id: UUID) -> AccountInvitation | None: ...
    async def fulfill_invitation(self, invitation_id: UUID) -> None: ...
    async def cancel_invitation(self, invitation_id: UUID) -> None: ...
    async def count_pending_invitations(self, account_id: UUID) -> int: ...
```

### New Service: `backend/app/services/account.py`

Rename existing `account.py` (VoIP.ms account-level queries) to `voipms_account.py` to avoid collision. The new `account.py` handles household account logic.

```python
class AccountService:
    def __init__(self, repo: AccountRepository, user_repo: UserRepository):
        self.repo = repo
        self.user_repo = user_repo

    async def create_account_for_user(self, user_id: UUID, user_name: str) -> Account:
        """Create a new account and link the user to it. Used during registration."""
        account = await self.repo.create_account(name=f"{user_name}'s Account")
        await self.repo.create_membership(account.id, user_id)
        return account

    async def invite_member(
        self, account_id: UUID, invited_by: UUID, email: str
    ) -> InviteResult:
        """Invite a family member by email."""
        email = email.strip().lower()

        # Rate limit: max 10 pending invitations per account
        pending_count = await self.repo.count_pending_invitations(account_id)
        if pending_count >= 10:
            raise TooManyInvitationsError()

        # Check if already a member
        existing_user = await self.user_repo.get_by_email(email)
        if existing_user:
            existing_membership = await self.repo.get_membership_by_user(
                existing_user.id
            )
            if existing_membership:
                if existing_membership.account_id == account_id:
                    raise AlreadyMemberError()
                else:
                    raise UserBelongsToAnotherAccountError()

            # User exists, no account — link immediately
            invitation = await self.repo.create_invitation(
                account_id, invited_by, email
            )
            await self.repo.create_membership(account_id, existing_user.id)
            await self.repo.fulfill_invitation(invitation.id)
            return InviteResult(status="fulfilled", email=email)

        # Check for existing pending invitation for this email on this account
        existing_pending = (
            await self.repo.get_pending_invitation_by_email_and_account(
                email, account_id
            )
        )
        if existing_pending:
            raise InvitationAlreadyPendingError()

        # User doesn't exist — store pending invitation
        invitation = await self.repo.create_invitation(
            account_id, invited_by, email
        )
        return InviteResult(status="pending", email=email)

    async def fulfill_pending_invitation(
        self, user_id: UUID, email: str
    ) -> UUID | None:
        """Called during registration. Returns account_id if found, None otherwise."""
        email = email.strip().lower()
        invitation = await self.repo.get_pending_invitation_by_email(email)
        if not invitation:
            return None
        await self.repo.create_membership(invitation.account_id, user_id)
        await self.repo.fulfill_invitation(invitation.id)
        return invitation.account_id

    async def get_members(self, account_id: UUID) -> list[MemberResponse]: ...
    async def get_invitations(self, account_id: UUID) -> list[InvitationListItem]: ...

    async def cancel_invitation(
        self, account_id: UUID, invitation_id: UUID
    ) -> None: ...

    async def remove_member(
        self, account_id: UUID, target_user_id: UUID
    ) -> None:
        """Remove a member. Raises if last member."""
        count = await self.repo.count_members(account_id)
        if count <= 1:
            raise LastMemberError()
        await self.repo.remove_membership(account_id, target_user_id)
        # Revoke removed user's refresh tokens
        await self.user_repo.revoke_user_refresh_tokens(target_user_id)
```

### Registration Hook (Auto-Link)

Modify `AuthService._register()` and `AuthService._authenticate()` (OAuth path):

```python
# After user is created:
account_id = await self.account_service.fulfill_pending_invitation(
    user.id, user.email
)
if account_id is None:
    # No invitation — create a solo account
    await self.account_service.create_account_for_user(user.id, user.name)
```

This runs inside the same DB transaction as user creation, making it atomic.

### API Endpoints

#### New Router: `backend/app/routers/account.py`

All endpoints require authentication via `get_current_user_id` + `get_current_account_id`.

---

**POST `/api/v1/account/invitations`**

Create an invitation.

Request:
```json
{ "email": "spouse@example.com" }
```

Response (201):
```json
{
  "id": "uuid",
  "email": "spouse@example.com",
  "status": "fulfilled",
  "created_at": "2026-03-09T..."
}
```

| Status | Condition |
|--------|-----------|
| 201 | Invitation created (pending or fulfilled) |
| 409 | Email is already a member of this account |
| 409 | Email belongs to a user on another account |
| 409 | Pending invitation already exists for this email |
| 429 | Too many pending invitations (max 10) |

---

**GET `/api/v1/account/invitations`**

List all invitations for the account (pending + fulfilled).

Response (200):
```json
[
  {
    "id": "uuid",
    "email": "spouse@example.com",
    "status": "pending",
    "invited_by": { "id": "uuid", "name": "Aaron" },
    "created_at": "2026-03-09T..."
  }
]
```

---

**DELETE `/api/v1/account/invitations/{invitation_id}`**

Cancel a pending invitation.

| Status | Condition |
|--------|-----------|
| 204 | Cancelled |
| 404 | Invitation not found or not pending |

---

**GET `/api/v1/account/members`**

List all members of the account.

Response (200):
```json
[
  {
    "id": "uuid",
    "email": "parent@example.com",
    "name": "Aaron",
    "avatar_url": "",
    "joined_at": "2026-03-09T..."
  }
]
```

---

**DELETE `/api/v1/account/members/{user_id}`**

Remove a member from the account.

| Status | Condition |
|--------|-----------|
| 204 | Removed |
| 404 | User is not a member of this account |
| 409 | Cannot remove the last member |

---

### Request/Response Models

#### File: `backend/app/models/account.py` (add to existing)

```python
class InviteRequest(BaseModel):
    email: EmailStr


class InviteResponse(BaseModel):
    id: str
    email: str
    status: InvitationStatus
    created_at: str


class InvitationListItem(BaseModel):
    id: str
    email: str
    status: InvitationStatus
    invited_by: InvitedByUser
    created_at: str


class InvitedByUser(BaseModel):
    id: str
    name: str


class MemberResponse(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str
    joined_at: str


class InviteResult(BaseModel):
    """Internal model — not exposed directly via API."""
    status: str
    email: str
```

### Exceptions

```python
class AlreadyMemberError(Exception):
    def __init__(self) -> None:
        super().__init__("User is already a member of this account")

class UserBelongsToAnotherAccountError(Exception):
    def __init__(self) -> None:
        super().__init__("User already belongs to another account")

class InvitationAlreadyPendingError(Exception):
    def __init__(self) -> None:
        super().__init__("An invitation is already pending for this email")

class TooManyInvitationsError(Exception):
    def __init__(self) -> None:
        super().__init__("Maximum pending invitations reached")

class LastMemberError(Exception):
    def __init__(self) -> None:
        super().__init__("Cannot remove the last member of an account")

class InvitationNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("Invitation not found")

class NotAccountMemberError(Exception):
    def __init__(self) -> None:
        super().__init__("User is not a member of any account")
```

---

## Phase 3: Frontend

### Account Settings Page

**Route**: `/settings/account`

**Layout**:
- Account name (display only for now)
- **Members** section: list of current members with "Remove" button (disabled if only 1 member)
- **Pending Invitations** section: list with "Cancel" button
- **Invite** form: email input + "Invite" button

### Hooks

#### `useAccountMembers()`
```typescript
// GET /api/v1/account/members
// Returns { data: MemberResponse[], isLoading, error }
```

#### `useAccountInvitations()`
```typescript
// GET /api/v1/account/invitations
// Returns { data: InvitationListItem[], isLoading, error }
```

#### `useInviteMember()`
```typescript
// POST /api/v1/account/invitations
// Mutation, invalidates members + invitations queries on success
```

#### `useCancelInvitation()`
```typescript
// DELETE /api/v1/account/invitations/{id}
// Mutation, invalidates invitations query on success
```

#### `useRemoveMember()`
```typescript
// DELETE /api/v1/account/members/{userId}
// Mutation, invalidates members query on success
```

### Navigation

Add "Account" link to settings navigation (wherever settings links currently live).

---

## Edge Cases & Error Handling

| Scenario | Behavior |
|----------|----------|
| Invite email that's already a member of this account | 409 "Already a member" |
| Invite email that belongs to user on another account | 409 "User belongs to another account" |
| Invite email with pending invitation on this account | 409 "Invitation already pending" |
| Cancel a fulfilled or already-cancelled invitation | 404 |
| Remove last member of account | 409 "Cannot remove last member" |
| Two parents simultaneously remove each other | Atomic count check (`SELECT ... FOR UPDATE` or equivalent). One succeeds, one gets 409. |
| User registers with email matching invitations on two accounts | Should not happen — `get_pending_invitation_by_email` returns the first match. If somehow multiple exist, fulfill the oldest one. |
| Removed parent makes API call | `get_current_account_id` returns 403 "User is not a member of any account". Their refresh tokens are also revoked, so on next refresh they get 401. |
| Invite self | Frontend can prevent this; backend allows it (no-op: already a member → 409). |

---

## Test Plan

### Phase 1: Account Migration
- [ ] Migration up: existing users get accounts, all FKs populated
- [ ] Migration down: clean rollback
- [ ] `get_current_account_id` returns correct account_id for authenticated user
- [ ] `get_current_account_id` returns 403 for user with no membership
- [ ] All existing endpoints still work (wizard, balance, CDR, diagnostics, parental controls) with account-scoped queries
- [ ] VoipmsAccount lookup by account_id works
- [ ] Phone lookup by account_id works

### Phase 2: Invitations
- [ ] Invite existing user → immediately linked, invitation fulfilled
- [ ] Invite non-existent email → pending invitation created
- [ ] Register with pending invitation → auto-linked to account, invitation fulfilled
- [ ] Register without invitation → new solo account created
- [ ] OAuth login (new user) with pending invitation → auto-linked
- [ ] Invite email already on this account → 409
- [ ] Invite email on another account → 409
- [ ] Invite with existing pending invitation → 409
- [ ] Cancel pending invitation → status set to cancelled
- [ ] Cancel non-pending invitation → 404
- [ ] Max 10 pending invitations → 429 on 11th

### Phase 3: Member Management
- [ ] List members returns all account members
- [ ] Remove member → membership deleted, refresh tokens revoked
- [ ] Remove last member → 409
- [ ] Removed member gets 403 on next API call
- [ ] Concurrent removal race condition → one succeeds, one fails

### Phase 4: Frontend
- [ ] Account settings page renders members and invitations
- [ ] Invite form creates invitation, list refreshes
- [ ] Cancel invitation updates list
- [ ] Remove member updates list, disabled when 1 member
- [ ] Error states displayed for all 409/429 cases

---

## File Inventory

### New Files
| File | Purpose |
|------|---------|
| `backend/app/models/account.py` | Account, AccountMembership, AccountInvitation models + request/response schemas + exceptions |
| `backend/app/repositories/account.py` | Account, membership, and invitation DB operations |
| `backend/app/services/account.py` | Account business logic (invite, link, remove) |
| `backend/app/routers/account.py` | `/api/v1/account/` endpoints |
| `backend/alembic/versions/xxx_add_account_entity.py` | Schema migration |
| `frontend/src/hooks/useAccountMembers.ts` | Members query hook |
| `frontend/src/hooks/useAccountInvitations.ts` | Invitations query hook |
| `frontend/src/hooks/useInviteMember.ts` | Invite mutation hook |
| `frontend/src/hooks/useCancelInvitation.ts` | Cancel invitation mutation hook |
| `frontend/src/hooks/useRemoveMember.ts` | Remove member mutation hook |
| `frontend/src/pages/AccountSettings.tsx` | Account settings page |

### Modified Files
| File | Change |
|------|--------|
| `backend/app/dependencies.py` | Add `get_current_account_id` |
| `backend/app/models/user.py` | Remove `UserRole`, `User.role`, `UserResponse.role`; add `account_id`/`account_name` to `UserResponse` |
| `backend/app/models/wizard.py` | `VoipmsAccount`: `user_id` → `account_id`; `Phone`: `user_id` → `account_id` |
| `backend/app/models/snapshot.py` | `DiagnosticSnapshot`: add `account_id`, keep `user_id` |
| `backend/app/repositories/voipms_account.py` | `user_id` → `account_id` in all queries |
| `backend/app/repositories/phone.py` | `user_id` → `account_id` in all queries |
| `backend/app/repositories/snapshot.py` | `user_id` → `account_id` for tenant scoping; keep `user_id` for authorship |
| `backend/app/services/auth.py` | Hook `AccountService` into registration + OAuth flows |
| `backend/app/services/wizard.py` | Accept `account_id` for resource creation; `_get_client` uses `account_id` |
| `backend/app/services/snapshot.py` | `user_id` → `account_id` for scoping; pass both for capture |
| `backend/app/services/account.py` | **Rename existing** to `voipms_account.py` (VoIP.ms account-level queries) |
| `backend/app/routers/wizard.py` | Inject `account_id` dependency alongside `user_id` |
| `backend/app/routers/balance.py` | `get_voipms_client(session, account_id)` |
| `backend/app/routers/cdr.py` | `get_voipms_client(session, account_id)` |
| `backend/app/routers/diagnostics.py` | `account_id` for scoping, `user_id` for authorship |
| `backend/app/routers/parental_controls.py` | `get_voipms_client(session, account_id)` |
| `frontend/src/` | New route, navigation link |
