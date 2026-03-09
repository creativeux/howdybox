# Tasks: Invite a Family Member

## Phase 1: Account Entity + Migration

### 1.1 Create Account models
- [ ] Create `backend/app/models/account.py` with `Account`, `AccountMembership`, `InvitationStatus`, `AccountInvitation` DB models
- [ ] Add request/response Pydantic models: `InviteRequest`, `InviteResponse`, `InvitationListItem`, `InvitedByUser`, `MemberResponse`, `InviteResult`
- [ ] Add exception classes: `AlreadyMemberError`, `UserBelongsToAnotherAccountError`, `InvitationAlreadyPendingError`, `TooManyInvitationsError`, `LastMemberError`, `InvitationNotFoundError`, `NotAccountMemberError`

### 1.2 Update User model
- [ ] Remove `UserRole` enum and `User.role` field from `models/user.py`
- [ ] Update `UserResponse`: remove `role`, add `account_id` and `account_name`

### 1.3 Update VoipmsAccount and Phone models
- [ ] `VoipmsAccount`: change `user_id` → `account_id` (unique, indexed)
- [ ] `Phone`: change `user_id` → `account_id` (indexed), update docstring
- [ ] `DiagnosticSnapshot`: add `account_id` field (optional), keep `user_id`

### 1.4 Alembic migration
- [ ] Create migration: add `account`, `account_membership`, `account_invitation` tables
- [ ] Add nullable `account_id` to `voipms_account`, `phone`, `diagnostic_snapshots`
- [ ] Data migration: create accounts for existing users, backfill `account_id`
- [ ] Make `account_id` non-nullable on `voipms_account` and `phone`
- [ ] Drop `voipms_account.user_id`, `phone.user_id`, `user.role`
- [ ] Downgrade path

### 1.5 Add `get_current_account_id` dependency
- [ ] Add to `backend/app/dependencies.py`
- [ ] Update `get_voipms_client` to use `account_id`

### 1.6 Update repositories (user_id → account_id)
- [ ] `voipms_account.py`: `get_by_user` → `get_by_account`, `create(account_id)`, `update_credentials(account_id)`
- [ ] `phone.py`: `get_by_user` → `get_by_account`, `get_by_did(did, account_id)`, `create(account_id)`
- [ ] `snapshot.py` service: `list_snapshots(account_id)`, `get_report(account_id)`, `capture(account_id, user_id)`

### 1.7 Update services (user_id → account_id)
- [ ] Rename `services/account.py` → `services/voipms_account.py`
- [ ] `services/wizard.py`: `_get_client(account_id)`, `_build_status(ws, user_id, account_id)`, update all methods that create Phone/VoipmsAccount
- [ ] `services/snapshot.py`: `capture(account_id, user_id)`, `list_snapshots(account_id)`, `get_report(account_id)`
- [ ] `services/auth.py`: `get_user_profile` returns `account_id` and `account_name`

### 1.8 Update routers (user_id → account_id)
- [ ] `routers/balance.py`: inject `account_id`, pass to `get_voipms_client`
- [ ] `routers/cdr.py`: inject `account_id`, pass to `get_voipms_client`
- [ ] `routers/diagnostics.py`: inject `account_id` + keep `user_id` for authorship
- [ ] `routers/parental_controls.py`: inject `account_id`, pass to `get_voipms_client`; update `account_service` → `voipms_account_service` import
- [ ] `routers/wizard.py`: inject `account_id` alongside `user_id`
- [ ] `main.py`: no changes needed (router registration stays the same)

### 1.9 Fix existing tests
- [ ] Add `get_current_account_id` override to `conftest.py`
- [ ] Update test files that reference `user_id` tenant scoping to use `account_id`
- [ ] Update test files that reference `UserRole` / `User.role`
- [ ] Update tests that reference `services/account.py` → `services/voipms_account.py`

## Phase 2: Invitation + Auto-Linking

### 2.1 Create Account repository
- [ ] Create `backend/app/repositories/account.py` with `AccountRepository`
- [ ] Implement: `create_account`, `get_account`, `get_membership_by_user`, `get_members`, `create_membership`, `remove_membership`, `count_members`
- [ ] Implement: `create_invitation`, `get_pending_invitations`, `get_all_invitations`, `get_pending_invitation_by_email`, `get_pending_invitation_by_email_and_account`, `get_invitation`, `fulfill_invitation`, `cancel_invitation`, `count_pending_invitations`

### 2.2 Create Account service
- [ ] Create `backend/app/services/account.py` (household account logic)
- [ ] Implement: `create_account_for_user`, `invite_member`, `fulfill_pending_invitation`, `get_members`, `get_invitations`, `cancel_invitation`, `remove_member`

### 2.3 Hook auto-link into registration
- [ ] Modify `AuthService._register()`: after user creation, check for pending invitation → link to account or create solo account
- [ ] Modify `AuthService._authenticate()` (OAuth path): same hook for new OAuth users
- [ ] Both must run inside the existing transaction (before commit)

### 2.4 Create Account router
- [ ] Create `backend/app/routers/account.py`
- [ ] `POST /api/v1/account/invitations` — create invitation
- [ ] `GET /api/v1/account/invitations` — list invitations
- [ ] `DELETE /api/v1/account/invitations/{invitation_id}` — cancel invitation
- [ ] `GET /api/v1/account/members` — list members
- [ ] `DELETE /api/v1/account/members/{user_id}` — remove member
- [ ] Register router in `main.py`

### 2.5 Tests for Phase 2
- [ ] Test `AccountRepository` methods
- [ ] Test `AccountService.invite_member` — all paths (existing user, new user, already member, another account, pending exists, rate limit)
- [ ] Test `AccountService.fulfill_pending_invitation` — found vs not found
- [ ] Test `AccountService.remove_member` — success, last member
- [ ] Test registration auto-link (password + OAuth)
- [ ] Test account router endpoints (all status codes)

## Phase 3: Frontend (deferred — spec only, not implementing in this session)

### 3.1 Account settings page
- [ ] Hooks: `useAccountMembers`, `useAccountInvitations`, `useInviteMember`, `useCancelInvitation`, `useRemoveMember`
- [ ] `AccountSettings.tsx` page
- [ ] Route registration + navigation link

## Quality Gate

- [ ] `backend/.venv/bin/ruff check backend/`
- [ ] `backend/.venv/bin/ruff format --check backend/`
- [ ] `backend/.venv/bin/pytest backend/tests/ -q`
