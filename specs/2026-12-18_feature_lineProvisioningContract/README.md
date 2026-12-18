# Trace — Line Provisioning Contract (WS8b-2)

## Summary

Replace the VoIP.ms-shaped `WizardProviderRepository` with a provider-neutral
`LineProvisioningRepository`, so that setup (`services/wizard.py`,
`services/e911.py`, `services/phones.py`) states intent and the VoIP.ms
adapter owns mechanism. This is the provisioning half that WS8b-1
(`specs/2026-11-30_feature_providerIntentContracts/`, released in v1.9.0)
deferred. Exact parity with today's VoIP.ms calls; no migration; no API
break; the cloud keeps working.

- [`requirements.md`](requirements.md)
- [`spec.md`](spec.md)
- [`tasks.md`](tasks.md)

## Session Log

- **2026-12-18: spec drafted (draft 1), reviewed, revised (draft 2); drafts 2 and 3 each reviewed against the code and revised (drafts 3 and 4)** (`/glados:spec-feature`), against `main` at
  `47215f8` (v1.9.0). The owner asked to move on to the next phase of the
  architecture work after v1.9.0 shipped.
  - Research: three read-only agents inventoried the backend wizard contract
    and its callers, the frontend steps and the cloud's use of core, and the
    earlier design material (WS8b spec version 1's provisioning half from git
    history, the 2026-12-17 re-evaluation §1.5 and §2, the parent spec).
  - Spec version 1's provisioning design (`b4f4902`) was the starting point.
    It predates the v1.8.x reliability work, so its ABC was redrawn from
    today's code.

## Findings from reading the code

1. **The leak grew after WS8b spec version 1.** `_LINE_SETTINGS` (SIP
   protocol `1`, codecs, DTMF, NAT, international lock), `max_expiry=120`, the
   full `setSubAccount` field set for the caller ID, the password rules and
   the `phone%04d` names all live in `services/wizard.py` (lines 107–145,
   887–919, 986–1087). `orderDID`'s routing string, POP, dial time, CNAM and
   billing codes are built at 696–703.
2. **The 911 address quirk lives in the model layer**:
   `ConfigureE911Request.provider_params(replacing=)` (`models/wizard.py:181`)
   omits or blanks the unit fields the way VoIP.ms needs.
3. **`stun.voip.ms`** is hard-coded in `services/phones.py:21`.
4. **The cloud calls a repository directly**:
   `provider.provisioning().get_registration_status(line)`. Everything
   else it uses is a `WizardService` or
   `E911Service` method, `ServerOption`, or `adapter_settings` values.
5. **Line names and call policy agree**: VoIP.ms routes to the full
   sub-account name, which is `Phone.sub_account_name` and WS8b-1's
   `CallPolicy.line_ref`. The spec's `LineHandle.username` is that value.
6. **Parity detail**: line creation lists servers even when one is given, and
   looks for an earlier line only when the `pending_sub_account` marker
   exists. The spec keeps both.

## Decisions made in drafting (for owner confirmation)

1. **Credentials are proposed by the adapter, stored by the service.**
   `propose_line` makes no provider call, so the service can store the
   encrypted marker before `create_line`, keeping the resume rule.
2. **`create_line` includes the settings write.** Today the service calls
   `configure_sub_account` right after the create; the adapter now does both,
   in the same order. `resume_line` does the same for a found line.
3. **Safety rules stay in the service** (markers, the 10-minute window,
   repeatable finish, adoption gate, locks). They are HowdyBox rules, not
   provider mechanism.
4. **Two capabilities only**: `registrar_choice` and `number_plans`.
   *Superseded by the owner's Q2 answer: deferred to a second provider.*
5. **No renames, no migration, no API change** apart from additive behaviour
   behind capabilities (empty server list, a 422 for a plan not offered).
   *With Q2, no API change at all.*
6. **A separate parity baseline** (`setup-v0`) so the call-policy v0 stays
   frozen.

## Persona Review — Spec draft 1 (2026-12-18)

A fresh agent reviewed draft 1 against the code, read-only.

**Architect: BLOCK**, then resolved in draft 2:
1. **The purchase order was described wrongly.** Built as written, a strategy
   veto would have left a pending order marker, and the next purchase would
   fail for 10 minutes. Draft 2 writes out today's order and puts the plan
   check on the new-order branch only (§4.1).
2. **The 911 mapping lost `language`** and stated one of the three
   unit-field rules. It also missed that validation always uses the
   first-time shape. Draft 2 adds `language` and spells out five rules,
   none of which strip values (§3.1).
3. **`PhoneSettingsService` would have had to open provider access itself**,
   and the cloud builds that service directly. Draft 2 passes the repository
   and the `LineProfile` in as arguments (§3.3, §4.4).
4. **§9 missed the cloud's test import of `adapter_settings`.** Added.
5. **Server choice on line create** (the default, and a host not in the list)
   was unspecified. Now written out, with scenario S6.
6. **`LineHandle.username` = `CallPolicy.line_ref`** is a VoIP.ms fact, not a
   contract rule. It is now pinned by a behaviour test (Q8).
7. **Leftovers.** `remediation.py`'s `"120"`, BYO connect keys, the server-IP
   step, and docstrings naming VoIP.ms. These are now accepted limits or
   P3 work (§13, Q9).
8. **Nits, all applied.** Exact-match guard shapes; the existing
   `models/provisioning.py` left alone (new module `line_provisioning.py`);
   one address shape for reads and writes.

**Product Manager: APPROVE WITH CHANGES**, applied:
- Q1 is reframed with its cost and three options. The recommendation is
  P1–P2 now and P3–P5 if a second adapter is added.
- The frontend picker change is dropped as having no user.
- A staging check is added before the P3 release.

**QA: BLOCK**, then resolved:
- **Clock.** The parity clock now also patches the wizard and E911 modules.
- **Secrets.** Response passwords and world passwords are scrubbed, and a
  test scans baselines for plaintext.
- **Seed.** A setup seed and new mock `Did` fields are specified.
- **Memory variant.** It needs `settings.provider` set to the memory slug.
- **Taken-name retry.** It keeps one password (`rename_line`).
- **Scenarios.** Five added (S5, S6, S11, S13, S15 additions).
- **Cancel gap.** Recorded as an accepted limit.

**Re-review.** Draft 2 addresses every finding. No persona blocks on draft 2
as written. The owner's answers to §14 may change scope.

## Review of draft 2 (PR #110, fresh reviewer)

A fresh read-only reviewer checked draft 2 against the code at `47215f8`
and the cloud at its v1.9.0 pin. **Verdict: block, narrowly.** It confirmed
the create-line and purchase order, the five address rules and retries,
the row locks, the line references, the test counts and §9.

Blockers, fixed in draft 3:

1. **Where `LineProfile` comes from.** `WizardService` holds no
   `BoundProvider`, and the adapter-settings route is synchronous and opens
   no provider access; calling `get_provider` there would add 403/503
   outcomes and break `test_phone_settings.py`'s phones without an account
   row. Now a class attribute on `ProviderAdapter`, read through
   `get_adapter(settings.provider)` or `self._adapter` (§3.3).
2. **The parity clock.** Only the comparing services were patched; the
   stored times are written by `repositories/wizard.py`,
   `repositories/phone.py` and `models/wizard.py` defaults with the real
   clock, so S8 could never reach "after 10 minutes" and S14/S15 changed.
   All five modules are patched, with a self-test (§7.1).

Should-fix, fixed: per-method error subtypes and the `find_number` /
`emergency_address` return rules (§3.1); `ensure_caller_id` swallows exactly
today's four errors (§3.1); secrets become stable per-value tokens plus a
password-consistency assertion (§7.1, §8.3); the shape guard reads keyword
names (§8.4); `MEMORY_ALLOWED` listed in full (§8.4); three more test files
counted, ~340 tests in seven files (§8.1, Q1); S21–S23 for the 911 update,
the validate retry and a failed cancel delete (§7.2); a re-recording rule if
P3 waits (§7.3); `PlanNotOfferedError` moved to P4 with an orval regen.

Nits, fixed: `LineCredentials` docstring; `EmergencyAddress.language` on
reads and `_as_submitted`'s strip; the adoption gate also covers read-backs;
`registration_status` for an unowned number or no line name; the
PROJECT_STATUS entry order; Q1 reworded so it does not speculate about
provider plans.

Correction found while fixing: `billing_type` and `pop` are legitimate
HowdyBox keyword names (`Phone(billing_type=…)`, `ServerOption(pop=…)`), so
the keyword guard leaves them out (§8.4).

## Review of draft 3 (PR #110, second fresh reviewer)

**Verdict: approve with changes, block on one item.** It confirmed draft
3's fixes: the profile source, the clock list, `ensure_caller_id`'s four
errors, the shape guard against the services after the switch, the address
rules, the extension line references and repo hygiene of the diff.

Blocker, fixed in draft 4: **draft 3's error table was wrong** for
`ensure_caller_id`, `resume_line`, `delete_line` and `create_line`'s settings
step. They raise `ProviderLookupError` today (an unsettled `update_confirmed`
re-raises the indeterminate error and `_translate` classifies it), and the
services depend on it: finishing maps exactly that to 502, cancel swallows
it and still closes the session. The base class would have been 503 and
left cancel open, and no scenario would have noticed. Table and memory
provider corrected; S24 and S25 pin it.

Should-fix, fixed: `LineProfile` and both attributes arrive in P2 (the
extension PR needs them; `BoundProvider` gets its own attribute set by
`bind()`); named baseline sets in the harness, since today's refuses any v0
recording while the call-policy v0 exists; re-recording decided by running
parity on unchanged `main`, not a file list; a `createSubAccount` password
spy, since tokens alone cannot see a rename's new password; setup-only
recorders so call-policy hashes stay put; two more test files (about 375 in
nine) and all of them changed in P3 so the suite imports; extension impact
described generically (the public spec named private files); S14 split into
applied and not-applied; S19 through a test-only route; an account-step
seed for S18.

Nits, fixed: the adoption gate line reference; `delete_line` keeps today's
"already gone is an error"; the clock self-test wording; "v0, or v1"; the
"no line" check stays before opening provider access; `PlanNotOfferedError`
out of `MEMORY_ALLOWED`; PROJECT_STATUS; an overlong line.

## Standards Gate Report (pre-implementation, draft 4)

| Standard / philosophy | Scope | Severity | Verdict |
|---|---|---|---|
| backend-layered-architecture | backend | must | ✅ PASSES. Services take provider values as arguments; draft 1's violation is fixed. ℹ️ Accepted limits in §13 |
| extension-architecture | backend, api, frontend | must | ✅ PASSES. The cloud breaks are listed, with the order to fix them (§9, Q5) |
| type-flow | api, backend, frontend | must | ✅ PASSES. No API change (the 422 left with the deferred capabilities) |
| quality-gate | all | must | ✅ PASSES. Full gate per step; P3 adds direct adapter tests for moved logic |
| frontend-state-management | frontend | must | ✅ PASSES. No frontend change |
| auth-strategy | backend, frontend, api | must | ✅ PASSES. Not affected |
| timezone-strategy | backend | must | ✅ PASSES. Windows use UTC `now`; the harness controls them |
| separation-of-concerns (philosophy) | — | — | ✅ PASSES. ⚠️ Accepted limits in §13 |
| compliance-awareness (philosophy) | — | — | ✅ PASSES. Secrets have `repr=False`; no address logging; no plaintext passwords in baselines |

No violations. Proceeding to owner review.

## Owner questions

Answered 2026-12-18 (spec §14): Q1 (b) — P1–P2 now, P3–P5 if a second
adapter is going to be added; Q2 setup capabilities deferred to a second
provider; Q3 no capability schema until more provider research; Q4 keep
names now, rename to HowdyBox language after the refactor works; Q5 yes;
Q6 no; Q7 per provider; Q8 not a contract rule; Q9 yes.

## Handoff

Approved. `/glados:implement-feature` from P1, then P2 and the release and
extension PR (§10). P3–P5 wait (Q1).

## Implementation

### P1 — setup parity baseline (2026-12-18)

Tests only; no product code changes (devtools mock only). The VoIP.ms mock records the `pop` and
`billing_type` an order sends (defaults keep other tests unchanged).

- Named baseline sets: `harness.check(record, baseline)`; the call-policy
  set is the default and its files and hashes are unchanged.
  `REGENERATE_PARITY=setup-v0` records only the setup set and refuses while
  `baseline/setup-v0/` or `setup-v0.sha256` exists; `setup-D<n>` cites
  `SETUP_DEVIATIONS` (empty).
- `tests/parity/setup_harness.py`: seeds (line step; account step, with or
  without a provider row), steps and between-step actions, the
  `createSubAccount` password spy, setup-only recorders, per-value secret
  tokens and a guard that fails a record holding any untokenised password.
  S19 drives `complete_account_connection` through a route mounted only for
  the scenario.
- `setup_clock` freezes the five setup modules on top of `frozen_clock`; a
  self-test shows the writers write and both windows read the frozen time.
- `tests/parity/test_setup_parity.py`: S1–S25 and S14b, 49 recordings
  (S11 and S18 dedicated only, S17 and S19 shared only).
- `baseline/setup-v0/` recorded at main `0b27329`;
  `tests/parity/test_setup_baseline.py` holds the hash test, one file per
  scenario, the set isolation tests and the clock and secret tests.

## Files created

- `specs/2026-12-18_feature_lineProvisioningContract/requirements.md`
- `specs/2026-12-18_feature_lineProvisioningContract/spec.md`
- `specs/2026-12-18_feature_lineProvisioningContract/tasks.md`
- `specs/2026-12-18_feature_lineProvisioningContract/README.md`

### P2 — behaviour suite and the cloud seams (2026-12-18)

No behaviour change: parity (`setup-v0`) and every existing test pass
unchanged.

- `LineProfile` in the new `app/models/line_provisioning.py`;
  `ProviderAdapter.line_profile` (VoIP.ms: `stun.voip.ms`, `Keep-Alive`,
  random ports) and `BoundProvider.line_profile`, set by `bind()`.
  `tests/test_line_profile.py` checks every registered adapter binds its own.
- `adapter_settings(phone, profile)` and
  `PhoneSettingsService.adapter_settings(did, profile)`, defaulting to
  today's values until P3. The adapter-settings route passes
  `get_adapter(settings.provider).line_profile` (no bind, still 200/404);
  `WizardService.get_ata_config` passes its adapter's.
- `PhoneSettingsService.registration_status(did, provisioning)`: 404 for an
  unowned number; "not registered" with no provider call without a line.
- `tests/behaviour/test_setup_behaviour.py`: `SetupView` over the mock
  world; S1–S5, S7–S12, S14, S16, S17 (shared), S24 and S25 in both
  VoIP.ms variants; one password at the provider, in the database and in
  the adapter settings, unchanged by resume and caller-ID writes; after S1
  and controls on, the policy's `line_ref` is the setup line.
- The memory provider gains a profile with no STUN server (its
  provisioning arrives in P4); `LineProfile` joins the memory fake's
  allowed imports.
