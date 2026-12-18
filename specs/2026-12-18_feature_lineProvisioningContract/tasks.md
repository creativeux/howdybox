# Tasks — Line Provisioning Contract (WS8b-2)

One PR per step; the full quality gate green at each; a fresh reviewer per PR.
Do not start until the owner has answered spec §14.

## P1 — Setup parity baseline (tests only)
- [ ] Named baseline sets in the harness: `check(record, baseline_set)`, `REGENERATE_PARITY=setup-v0|setup-v1`, `baseline/setup-v0/`, `baseline/setup-current/`, `setup-v0.sha256`, per-set refusal, `SETUP_REFERENCE`; call-policy files unchanged (test)
- [ ] Setup seed (connected account, session at the line step, no phone, a number catalog); account-step seed for S18; test-only route for S19
- [ ] Clock: patch `datetime` in `app.services.wizard`, `app.services.e911`, `app.repositories.wizard`, `app.repositories.phone`, `app.models.wizard`; self-test that writers write and comparers read the frozen time
- [ ] Scrub secrets to stable per-value tokens (`<secret#n>`) across calls, responses, stored state and world objects (spec §7.1)
- [ ] Setup-only recorders (`phone` row, `step_data`, sub-accounts, DIDs, E911 records); `createSubAccount` password spy (tokens only); mock `Did` gains POP and billing type, with defaults
- [ ] Scenarios S1–S25 incl. S14b (spec §7.2), both tenancies where listed
- [ ] Record `baseline/setup-v0/` at the stamped base SHA; `setup-v0.sha256` hash test; regeneration refuses while v0 exists

## P2 — Behaviour suite and the cloud seam
- [ ] `tests/behaviour/test_setup_behaviour.py` with `SetupView`, VoIP.ms dedicated and shared variants; password consistency assertion (spec §8.3)
- [ ] `PhoneSettingsService.registration_status(did, provisioning)` (404 for an unowned number; not registered, no provider call, without a line name); tests
- [ ] `LineProfile` (new `app/models/line_provisioning.py`); `ProviderAdapter.line_profile` and `BoundProvider.line_profile` set by `bind()` (VoIP.ms values; equality test); optional `profile` on `adapter_settings`, default today's values; routers pass `get_adapter(settings.provider).line_profile` (no bind; route stays sync, keeps 200/404)
- [ ] Release; one extension PR for registration status and the profile (code and tests); it pins the release

## P3 — The contract and the switch (exact parity)
- [ ] First: setup parity on unchanged `main` against `setup-v0` (spec §7.3); if it fails, record `setup-v1`, owner sign-off, set `SETUP_REFERENCE`
- [ ] The rest of `app/models/line_provisioning.py` (spec §2); `LineNameTakenError` (incl. `routers/wizard.py:114`)
- [ ] `LineProvisioningRepository` ABC with the per-method error rules in its docstrings (spec §3.1); `BoundProvider.provisioning()` returns it
- [ ] `repositories/voipms/line_provisioning.py` (`VoipMsLineProvisioning`): moved settings, password and username rules, routing, order parameters, unit-field rule
- [ ] `adapter_settings(phone, profile)` required; `WizardService` reads `self._adapter.line_profile`
- [ ] Adapter unit tests for moved logic (settings, password and name rules, routing, billing codes, the five address rules, `ensure_caller_id`'s four swallowed errors vs a propagating scope rejection); remediation `"120"` equality test
- [ ] Call sites in all nine test files of spec §8.1 (same assertions), incl. `test_wizard_router.py` and `test_line_credentials.py`
- [ ] Reword docstrings that name VoIP.ms in the guarded services
- [ ] Switch `WizardService`, `E911Service`, `PhoneSettingsService`; delete `provider_params` and `WizardProviderRepository`
- [ ] Setup parity equals `SETUP_REFERENCE`; call-policy parity equals its v0
- [ ] Before release: one full setup on staging (owner approves the purchase) and a read-only `getSubAccounts` compare

## P4 — Capabilities, memory provisioning, test restructure
- [ ] `registrar_choice`, `number_plans` (read from `self._adapter.capabilities`); servers endpoint and purchase behaviour (spec §3.2)
- [ ] `PlanNotOfferedError` (422 handler, OpenAPI); regenerate the frontend's orval types
- [ ] `MemoryProvisioning` (`lose_answer_next` raises each op's class per spec §3.1, incl. `ProviderLookupError` for the settings step, caller ID and delete); memory variant of the setup suite (plus "no server choice", "plan not offered")
- [ ] Service tests on `RecordingProvisioning`; provider assertions to `test_voipms_line_provisioning.py`; `p4-test-mapping.md`

## P5 — Guards, standards, checks
- [ ] Shape guard over the five services, including keyword-argument names; `MEMORY_ALLOWED` per spec §8.4; self-tests (constant, dict key, keyword; `ServerOption(pop=…)` passes)
- [ ] `backend-layered-architecture.md`, `extension-architecture.md`, `providers/base.py` docstring
- [ ] Final checks (spec §12), including the baseline plaintext-password scan; release note
