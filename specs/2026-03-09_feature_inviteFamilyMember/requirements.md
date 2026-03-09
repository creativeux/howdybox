# Requirements: Invite a Family Member

## Goal

Allow the primary account holder to invite a spouse, partner, grandparent, or other trusted adult to share management of their HowdyBox phones. The invited family member becomes a co-parent on the account with equal access to all account features.

## Context

HowdyBox accounts manage one or more phones for a household. Currently, only the account creator can manage phones, settings, and call logs. In practice, multiple parents/guardians need access — a household shouldn't be locked to a single person's login.

## User Stories

### US-1: Invite a Family Member
**As** the account holder,
**I want to** invite another adult to my account by email,
**So that** they can help manage our kids' phones.

### US-2: Auto-Link on Sign-Up
**As** an invited family member,
**I want to** be automatically linked to the inviting account when I sign up,
**So that** I don't need to do anything special to join.

### US-3: View Account Members
**As** a parent on the account,
**I want to** see who else has access to the account,
**So that** I know who can manage the phones.

### US-4: Revoke Access
**As** a parent on the account,
**I want to** remove another parent from the account,
**So that** I can control who has access if circumstances change.

## Functional Requirements

### Invitation Flow
- FR-1: A parent can invite a family member by entering their email address.
- FR-2: If a user with that email already exists, immediately create an `AccountMembership` linking them to the account.
- FR-3: If no user with that email exists, store a pending `AccountInvitation`. When a user later registers with that email, automatically link them to the account.
- FR-4: A parent can cancel a pending invitation before it is fulfilled.
- FR-5: Inviting an email that is already a member of the account is a no-op (or returns a clear message).

### Account Linking
- FR-6: All parents on an account have equal access — no permission tiers in this iteration.
- FR-7: A user cannot belong to multiple accounts simultaneously. If an existing user already belongs to another account, the invitation fails with a clear error.

### Member Management
- FR-8: Any parent can view the list of current parents and pending invitations on the account.
- FR-9: Any parent can revoke another parent's access (removing them from the account).
- FR-10: The last remaining parent on an account cannot be removed (account must always have at least one parent).

## Non-Functional Requirements
- NFR-1: Rate-limit invitation creation to prevent abuse (e.g., max 10 pending invitations per account).

## Success Criteria
1. A parent invites an email; if that user exists, they are immediately linked and see the account's phones on their next login.
2. A parent invites an email for a user that doesn't exist yet; when that person signs up, they are auto-linked to the account.
3. The new parent sees the same phones, call logs, and settings as the original parent.
4. Either parent can remove the other from the account.

## Open Questions
- **OQ-1**: Can a user belong to multiple accounts? (e.g., a grandparent helping two households) — Simplest answer is no for MVP; revisit later.
- **OQ-2**: Should there be an "account owner" role distinct from "parent"? — Deferred; all parents are equal for now.
- **OQ-3**: What happens to a removed parent's session? — Should be invalidated immediately or on next request.

## Out of Scope
- Email notification delivery (invitations are recorded but no email is sent yet)
- Invite tokens / invite acceptance pages
- Permission tiers / roles (viewer, admin, etc.)
- Child/teen accounts
- Notification preferences per parent
- Multi-account membership
