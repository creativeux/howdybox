# Requirements: Authentication and New User Creation

## Goal

Add OAuth-based authentication (Google, Facebook) so that HowdyBox has real user accounts, replacing the hardcoded `PLACEHOLDER_USER_ID`. New users self-register via the same OAuth flow, land on an empty dashboard, and are guided into the setup wizard when they click "Add a phone."

## Auth Flow

- **OAuth only** — Google and Facebook providers at launch. No email/password, no magic links.
- **Registration = first login** — no separate sign-up form. First OAuth sign-in creates the user account automatically.
- **Self-hosted**: users configure their own OAuth app credentials (documented).
- **Hosted service (future)**: managed OAuth credentials.

## New User Flow

1. User visits HowdyBox → redirected to login page.
2. User clicks "Sign in with Google" or "Sign in with Facebook."
3. OAuth flow completes → user account created (if new) or session resumed (if existing).
4. User lands on dashboard.
5. **Phone Status card** shows empty state: "Add a phone to begin" CTA.
6. Clicking CTA launches the setup wizard.
   - **If no VoIP.ms credentials exist**: wizard includes the "Account Connection" step (step 2 in existing wizard spec).
   - **If credentials already exist**: wizard skips that step.
7. VoIP.ms credentials can be changed later from account settings.

## Returning User Flow

1. User visits HowdyBox → session still valid → lands on dashboard.
2. If session expired → redirected to login → OAuth re-auth → dashboard.

## Logout

- Explicit logout button in the UI (header/nav).
- Clears session. Returns to login page.
- From login page, user can sign in with a different account (or same one).

## Success Criteria

1. Users can sign in with Google or Facebook OAuth.
2. First sign-in creates a new user record.
3. All API endpoints require authentication — no more `PLACEHOLDER_USER_ID`.
4. Unauthenticated requests return 401.
5. Frontend redirects unauthenticated users to login.
6. Dashboard empty state guides new users toward the wizard.
7. Wizard conditionally includes VoIP.ms credential step based on account state.
8. Compliance debt CD-001 (no auth) and CD-008 (hardcoded user) are resolved.

## Out of Scope

- RBAC / roles (parent, child, admin) — future work.
- Apple OAuth — add later.
- Email/password or magic link auth.
- Multi-tenant hosted service auth (Stripe, org management).
- Account deletion / data export (GDPR/COPPA — tracked in compliance debt).
