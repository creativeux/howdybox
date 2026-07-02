# Requirements — Edit Contact Name

## Goal

Allow a parent to rename an existing allowed contact (change its `display_name`)
from the contact row's ⋮ kebab menu, without removing and re-adding the contact.

## Why

- The contacts list already supports add, remove, and emergency-toggle, but a
  typo or a "Grandma" → "Grandma (mobile)" tweak currently forces delete + re-add,
  which also churns the VoIP.ms CallerID filter and loses the original entry.
- The ⋮ menu (introduced in the contacts-row redesign) is the natural home for an
  "Edit name" action alongside "Emergency contact" and "Remove".

## Scope

**In scope**
- Rename the `display_name` of an existing contact (identified by contact id,
  scoped to its DID).
- An "Edit name" entry in the ⋮ menu that triggers inline editing of the name in
  the row (recommended) — or a modal (alternative, see plan).
- Backend endpoint + service + repository method + frontend hook to persist it.
- Validation: non-empty, trimmed, max length consistent with add-contact.
- Tenant isolation: the contact must belong to the caller's DID (mirror
  `set_contact_emergency` / `remove_contact`).

**Out of scope**
- Editing a contact's **phone number** (that changes the identity/filter key — a
  separate, larger change; treat rename as name-only).
- Editing the emergency flag (already handled by the existing toggle).
- Bulk rename / import.
- Any change to how names are matched in the call log (that already keys on the
  phone number, not the name).

## Success Criteria

1. From the ⋮ menu, "Edit name" lets the parent change a contact's display name
   inline and save it; the list reflects the new name immediately.
2. The new name persists (survives refresh) via a real backend write.
3. Empty/whitespace-only names are rejected with a clear message; the name is
   trimmed; over-long names are rejected consistently with add-contact.
4. A parent cannot rename a contact that doesn't belong to their selected DID
   (tenant isolation enforced server-side, not just in the UI).
5. Cancelling the edit restores the original name with no write.
6. Full quality gate green (ruff + ruff format + pytest; prettier + eslint +
   typecheck + vitest), with new tests at each layer (repo, service incl.
   tenant-isolation + validation, router, hook).
7. No regression to the call log's contact-name matching (name is not the match
   key) or to the emergency toggle / remove flows.

## Constraints / Standards

- **Backend layering**: Service → Repository → Client. Routers call **services
  only**, never repositories directly (enforced; the CDR router was just fixed in
  PR #34 review to route through a service).
- **Type flow**: Python is the source of truth. The rename endpoint should reuse
  the existing `ContactResponse` schema — confirm no new response type is needed
  (so no orval regeneration), or regenerate if one is added.
- **Compliance**: contact names are child-communication-adjacent PII — keep them
  out of logs (log ids/DIDs, not names, consistent with existing handlers).
- **Quality gate is non-negotiable.**

## Open Decision (carried into the spec)

**VoIP.ms filter `note` sync on rename.** The CallerID filter's `note` is set to
the contact's `display_name` but is a **cosmetic label only visible in the VoIP.ms
portal** — the app never reads it. Recommended: **DB-only rename** (fast, cannot
fail on VoIP.ms; the note self-heals on the next emergency toggle, which
delete+recreates the filter). Alternative: sync the note by mirroring
`set_contact_emergency`'s delete-then-recreate. See `plan.md`.
