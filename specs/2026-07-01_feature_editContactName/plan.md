# Plan — Edit Contact Name

High-level approach. Deferred; turn into acceptance criteria + tasks via
`/glados:spec-feature` when picked up.

## Approach at a glance

A thin vertical slice mirroring the existing contact operations. The rename is
name-only and (recommended) DB-only, so it is smaller than add/emergency, which
both do VoIP.ms provisioning.

```
Inline edit in ContactRow  →  useRenameContact (PUT)  →  router  →  service
   (⋮ menu → "Edit name")                                 rename_contact
                                                              → repo.update_contact_display_name
```

## Backend

**Repository** — `backend/app/repositories/parental_controls.py`
- Add `update_contact_display_name(contact_id: UUID, display_name: str) -> AllowedContact`.
  Mirror `update_contact_emergency`: `select` by id, set `display_name`, `flush`,
  return. (Pure DB write.)

**Service** — `backend/app/services/parental_controls.py`
- Add `rename_contact(did, contact_id, display_name) -> ContactResponse`.
  - `get_controls(did)` → `NotConfiguredError` if missing (consistency with siblings).
  - Parse `contact_id`; `get_contact_by_id`; **tenant check**: `contact is None or
    contact.did != did` → `ValueError("Contact not found")` (mirror
    `set_contact_emergency` at services/parental_controls.py:427 and `remove_contact`).
  - Normalize/validate the name (trim; reject empty; see validation below).
  - `self._repo.update_contact_display_name(...)`; `commit`; return
    `_contact_to_response(updated)`.
  - **Recommended: DB-only** — no VoIP.ms call (see Open Decisions). If Option B is
    chosen, wrap in the same try/rollback/log pattern as `set_contact_emergency`
    and delete+recreate the filter with the new `note`.

**Router** — `backend/app/routers/parental_controls.py`
- `PUT /contacts/{contact_id}/name` → `response_model=ContactResponse`.
- Request body model `RenameContactRequest { display_name: str }` (mirror the
  add-contact request's `display_name` field + its validation constraints).
- Construct `ParentalControlsService` and call `rename_contact` — **service only**,
  no repo access from the router.
- Map `NotConfiguredError`/`ValueError` to the same HTTP statuses the sibling
  contact endpoints use (e.g. 404 for not-found/tenant-miss, 400/422 for validation).

**Validation** — reuse the add-contact request's `display_name` rules (find the
existing `AddContactRequest`/`ContactCreate` model; match min/max length + trim so
add and rename can't diverge). Names are PII — do not log them.

## Frontend

**Hook** — `frontend/src/hooks/useAllowedContacts.ts`
- Add `useRenameContact(did)` — a `PUT` to `/contacts/{id}/name` with
  `{ display_name }`, invalidating the contacts query on success (mirror
  `useSetContactEmergency`, which already does `PUT`).

**UI** — `frontend/src/pages/ParentalControls.tsx` (`ContactRow`)
- Add an **"Edit name"** item to the ⋮ menu (above "Emergency contact").
- **Recommended: inline edit.** Selecting it flips the row's name into a small
  controlled `<input>` seeded with the current name, with Save (Enter / ✓) and
  Cancel (Esc / ✕). On save call `renameContact`; on cancel restore. Disable while
  pending; show the mutation error inline. Keep it keyboard-accessible and
  mobile-friendly (the whole reason the row was redesigned).
- **Alternative: modal** — a small dialog with a labeled input. Heavier; only if
  inline proves awkward. (Note: avoid browser-native `prompt()` — it blocks and is
  ugly on mobile.)

## Open Decisions (settle in the spec)

1. **VoIP.ms filter `note` sync** — *recommend Option A (DB-only).*
   - **A. DB-only:** update only our DB. Fast, no provider dependency, cannot fail
     on VoIP.ms. The portal `note` is briefly stale but never surfaces in the app,
     and self-heals on the next emergency toggle (which delete+recreates the
     filter with `note=display_name`).
   - **B. Sync the filter:** mirror `set_contact_emergency` — delete the existing
     filter and recreate it with the new `note`. Keeps the portal current, but adds
     a VoIP.ms round-trip that can partially fail, and **changes the filter id**
     (a real concern on accounts shared across environments — same class of issue
     the `used_filter` PR #35 navigated). If chosen, reuse the existing
     try/rollback/warn choreography and the idempotent `set_caller_id_filter`.

2. **Inline edit vs modal** — *recommend inline* (mobile-first, lightweight,
   matches the redesigned row). Modal captured as the fallback.

## Testing (per layer)

- **Repo**: `update_contact_display_name` updates the row (extend
  `test_parental_controls_repository.py`).
- **Service**: `rename_contact` happy path; **tenant-isolation** (wrong DID →
  `ValueError`); validation (empty/whitespace rejected; trimmed; over-long
  rejected); `NotConfiguredError` when controls missing. If Option B: filter
  delete+recreate + partial-failure rollback.
- **Router**: `PUT /contacts/{id}/name` 200 + body; 404 tenant-miss; 400/422 invalid.
- **Hook**: `useRenameContact` issues the PUT and invalidates the query
  (mirror the `useSetContactEmergency` test).
- **No-regression**: call-log matching (keys on number, not name) and the
  emergency/remove flows unchanged.

## Risks / Notes

- **Phone-number edits are deliberately out of scope** — changing the number
  changes the match key and the VoIP.ms filter identity; treat as a separate
  feature if requested.
- **Sequencing**: this sits on top of the in-flight contacts-row redesign (the ⋮
  menu). Land that PR first so "Edit name" has a menu to live in.
- **Type flow**: expected to reuse `ContactResponse` (no new response schema →
  no orval regeneration); confirm during spec. A new *request* model
  (`RenameContactRequest`) is request-only and doesn't affect generated response
  types, but the generated request function/types should still be regenerated if
  the frontend consumes generated request bindings for it.

## Handoff

Run `/glados:spec-feature` to produce `spec.md` (acceptance criteria) + `tasks.md`,
resolving the two Open Decisions first (recommendations: DB-only + inline edit).
