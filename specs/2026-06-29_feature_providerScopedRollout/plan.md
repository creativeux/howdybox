# High-Level Plan — Complete the Provider-Scoped Repository Rollout

Each pair is converted by repeating the **CDR recipe**, sequenced in waves from
trivial to write-heavy. Wave 1 also *establishes the write/command pattern* the
reference left undefined, so the later waves have a template.

---

## The conversion recipe (per concern)

Mirrors what CDR did. For concern `X` with provider VoIP.ms:

1. **Define the contract** — add an `XRepository(ABC)` to
   `repositories/protocols.py` with `@abstractmethod`s expressed in HowdyBox
   terms (domain models in, domain models out), plus a domain error type
   (`XError` / reuse a shared one) for provider-failure translation.
2. **Make the repository own the client** — `VoipMsXRepository(client)` stores
   the client, becomes the only caller of it for this concern, translates
   provider request inputs → provider calls and provider responses → domain
   models, and `except (VoipMsError, httpx.*)` → raises the domain error.
   Add `async def close(self)` delegating to `client.close()`.
3. **Make the service HowdyBox-centric** — `XService(repo: XRepository)`. Strip
   all `VoipMs*` imports, `client.*` calls, and `timezone=` args. Keep only
   policy/orchestration/assembly. `service.close()` → `repo.close()`.
4. **Wire the router/DI** — construct `XService(VoipMsXRepository(client))`;
   add a thin `get_x_service(...)` in `dependencies.py` if it removes
   duplication. Map domain errors → existing HTTP statuses in the router
   (provider exceptions no longer reach the router).
5. **Flip the tests** — service tests inject a `FakeXRepository` (no provider
   mocking); repository tests mock `VoipMsClient`; existing router/API tests
   stay byte-identical and must pass untouched.
6. **Quality gate** — `ruff check` + `ruff format --check` + full `pytest`.

A concern is done when `rg "VoipMs|timezone=|client\." services/x*.py` is empty.

---

## Write/command pattern (Architect — decide in Wave 1, then reuse)

CDR's ABC was a pure reader (`fetch_calls`). The write-heavy services need a
defined shape. **Recommended pattern** (to ratify with the throwaway-simple
`voipms_account` and locked in before `parental_controls`):

- The repository exposes **intent-named command methods** in HowdyBox terms, not
  thin pass-throughs of provider verbs. E.g. the parental-controls repository
  offers `apply_routing(did, policy)`, `sync_allowed_contacts(did, contacts)`,
  `apply_schedule(did, schedule)` — each encapsulating the multi-call VoIP.ms
  choreography (`del_time_condition` + `set_time_condition` + `set_did_routing`,
  the 15-char TC-name truncation, etc.) that currently lives in the service.
- The service decides **what** policy to apply and in what order (business
  logic); the repository decides **how** to make the provider do it (translation
  + choreography + provider quirks). The line: no `set_*`/`del_*`/`order_*`
  provider verbs or `VoipMs*` types survive in a service.
- Provider write failures translate to domain errors at the repository
  boundary, same as reads.
- Idempotency/verification choreography (e.g. remediation's set-then-verify,
  wizard's create-then-poll) lives in the repository command.

This keeps services testable against a fake that records intents, and keeps the
"add a second provider = new repository, zero service changes" property for
writes too.

---

## Wave sequencing (each wave = one spec + one PR)

### Wave 1 — read-only + pattern-setting (low risk)
Validate the recipe end-to-end and **ratify the write/command pattern** on the
smallest possible surface.
- **balance** — `BalanceService` → `BalanceRepository` ABC +
  `VoipMsBalanceRepository`. One read. Smoke test of the whole recipe.
- **voipms_account** — convert **and rename** the service to a HowdyBox-centric
  name (it's currently named after the provider). First repository to expose a
  **mixed read + the write/command shape** in miniature — proves the Architect
  pattern before the giants.
- **diagnostics** — read-only but multi-call (registration, sub-accounts, DIDs,
  servers, time-condition follow). Exercises gather + partial-failure
  translation in a repository, like CDR.

Exit criteria: pattern documented in the standard; three pairs conformant.

### Wave 2 — remediation (medium; first real writes)
- Invert client ownership: repository methods stop taking `client` as a param
  and the repo owns it. Implements set-then-verify as a repository command
  (`raise_max_expiry(...)` or similar) returning a domain result.
- Smallest write-heavy service — the controlled rehearsal for Wave 3.

### Wave 3 — the giants (high risk, behavior-preservation critical)
Split into two PRs; do **not** combine.
- **parental_controls** (~950 lines) — extract the routing / caller-id-filter /
  schedule choreography into repository commands per the Wave-1 pattern. Largest
  blast radius; lean hardest on QA's behavior-preservation tests.
- **wizard** — provisioning/command-heavy; also constructs its own client today,
  so DI moves into the router/`dependencies.py`. E911 + order-DID +
  create-sub-account choreography → repository commands.

### Final — close-out
- Trim `backend-layered-architecture.md` migration note to just the snapshot
  exemption; ensure the write/command subsection is in place.
- Update memory: provider-scoped rollout complete; remove the stale "standard
  still says the opposite" note.

---

## Test strategy (QA)

- **Behavior preservation is the acceptance bar.** Existing router/API tests are
  the regression oracle — they must pass **unchanged** through every wave. If a
  test needs editing for behavior (not just construction/wiring), that's a red
  flag to stop and reconcile.
- **Service tests → fake repository.** No provider mocking; assert policy,
  ordering, filtering, assembly, and (for writes) the **intents** issued to a
  recording fake.
- **Repository tests → mocked `VoipMsClient`.** Assert request translation
  (args, `timezone=`, choreography sequence), response→domain mapping, and
  domain-error translation on provider failure.
- **Write paths get explicit sequence assertions** (e.g. del-before-set TC
  ordering) since they carry the most regression risk and the choreography is
  what's moving.
- **Per-wave gate**: full `pytest`, `ruff check`, `ruff format --check` green
  before the wave's PR is considered done (project quality-gate rule).

## Standard / docs updates

- `backend-layered-architecture.md`: add a **Repository writes / commands**
  subsection codifying the Architect pattern (intent-named commands, no provider
  verbs in services, failure translation, choreography ownership). Shrink the
  migration-note pending list each wave; end state lists only the snapshot
  exemption.
- Each wave updates `PROJECT_STATUS.md` active-tasks and this trace's session
  log.

## Risks & mitigations

- **Behavior drift in the giants** → tests-unchanged rule; convert one concern
  per PR; verify `/api` responses byte-identical.
- **Write pattern churn** → ratify it on `voipms_account` (tiny) in Wave 1
  before touching `parental_controls`; don't start Wave 3 until the standard's
  command subsection is merged.
- **Client lifecycle / double-close** → repeat CDR's check: `service.close()` →
  `repo.close()` → `client.close()` exactly once; verify router `finally`.
- **Hidden provider leakage** → CI-style grep gate
  (`rg "VoipMs|timezone=" services/` empty except snapshot) as a per-wave check.
- **Scope creep into snapshot** → it's exempt; resist routing it through a repo.

## Handoff

Run `/glados:spec-feature` to produce the detailed spec for **Wave 1** (balance
+ voipms_account + diagnostics, and the write/command pattern), then
`/glados:implement-feature`. Repeat per wave. Each wave is an independent
branch/PR off `main`.
