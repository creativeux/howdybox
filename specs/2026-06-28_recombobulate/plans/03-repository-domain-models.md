# Plan 03 — Repositories return domain models, not raw shapes

Covers report **Consistency Issue #5** + **Philosophy: separation-of-concerns** leak, and
overlaps the **type-flow `Any` drift** (`models/snapshot.py:71-73,172`).

The separation-of-concerns rule: a repository translates external responses into **domain
models**; raw `dict`/`Any` shapes must not leak past it. Two repos violate this. They differ
wildly in effort, so split them.

---

## Part A — `remediation.py` (effort: **S**, safe now)

### Problem

`backend/app/repositories/remediation.py:23` returns `response.accounts[0].model_dump()` — a raw
`dict[str, str]`. The dict then flows through `set_sub_account_max_expiry` (`:25-41`, builds
`params` from arbitrary keys) and back up to `RemediationService`. The repo contract is
`dict[str, str]` (`:16-17`), the opposite of the typed-domain norm used by balance/cdr/diagnostics
repos.

### Target form

Introduce a `SubAccountConfig` domain model (Pydantic `BaseModel`) in
`backend/app/models/remediation.py` capturing the sub-account fields the remediation flow needs
(`account`, `username`, `max_expiry`, plus the pass-through config fields used at `:36-39`).

- `get_sub_account_config` returns `SubAccountConfig` instead of `dict[str, str]`.
- `set_sub_account_max_expiry` takes `config: SubAccountConfig`; derive the setSubAccount params
  from typed fields (or a `to_set_params()` method on the model) rather than iterating an opaque
  dict. The `_EXCLUDED_FIELDS` logic (`:6-11`) becomes explicit field selection on the model.
- The `ValueError("Sub-account ... not found")` at `:21-22` should become the shared
  `SubAccountNotFoundError` from Plan 02 (so `routers/diagnostics.py:152,187` map it to 404 via a
  typed clause rather than catch-all `ValueError`). **Coordinate with Plan 02.**

### Caveat — raw passthrough fields

`set_sub_account` (`:41`) currently forwards *every* non-excluded field from getSubAccounts back to
setSubAccount (a full-replace API). If the typed model omits a field VoIP.ms expects on replace,
the write could drop it. **Mitigation:** model all fields the live API returns (inspect
`clients/voipms.py` `VoipMsSubAccount` shape — it is already a typed response model), or keep a
typed `extra: dict[str, str]` escape hatch on `SubAccountConfig` for unmodeled passthrough keys.
Verify against `get_sub_accounts` response model before finalizing field list.

### Order / test impact

1. Define `SubAccountConfig` (+ optional `to_set_params()`).
2. Update repo method signatures + the service caller in `services/remediation.py`.
3. Plan-02 exception swap at `:21-22`.
4. Tests: `backend/tests/**/remediation*` — update any that assert the dict return or call
   `set_sub_account_max_expiry` with a dict. The read-back verification path (`:43-74`) is
   unchanged logically.
5. Gate: `ruff`, `pytest`.

---

## Part B — `snapshot.py` (effort: **L**, assess / defer)

### Problem

`backend/app/repositories/snapshot.py:634` builds `raw_data: dict[str, Any]` and incrementally
fills it (`:644-689+`) from ~17 upstream response types. This `dict[str, Any]` is then:

- consumed by the **17 anomaly checks** (`_ANOMALY_CHECKS`, per MEMORY: `repositories/snapshot.py`)
  which index `raw_data["..."]` by string key, and
- persisted/served: `models/snapshot.py:71-72` (`snapshot_data`, `raw_data` JSON columns) and
  **API response** `SnapshotReport.raw_data: dict[str, Any]` (`models/snapshot.py:172`).

This is both the separation-of-concerns leak (#5) and the **type-flow drift** (`Any` in an API
response — flagged in report Standards Drift, root cause CD-007/opaque-JSON).

### Why it is large

Unlike `remediation`, there is already a *parallel* typed model — `SnapshotData`
(`models/snapshot.py:92-118`) — built alongside `raw_data`. The `raw_data` dict is a **second,
untyped representation** that the anomaly checks read directly. Converting means either:

- **Option 1 (full):** make the 17 anomaly checks read from the typed `SnapshotData` instead of
  `raw_data`, then delete `raw_data` from the model + API response. Big: touches every check, the
  builder (`:634-689+`), and the SSE/report serialization.
- **Option 2 (narrow, recommended first step):** keep an internal `raw_data` dict inside the repo
  (acceptable as a build-time scratch structure) but **stop exposing `Any` on the API boundary** —
  change `SnapshotReport.raw_data` (`models/snapshot.py:172`) to a typed model or drop it from the
  response if the frontend does not consume it. Verify frontend usage first
  (`frontend/src/hooks/useSnapshot.ts`, `useSnapshots.ts`, snapshot UI).

### Recommendation

Do **not** bundle Part B with Part A. Spike Option 2 (API-surface `Any` removal) as a small follow
-up tied to the type-flow standard fix; reserve Option 1 for its own spec. The type-flow standard
should also gain the documented narrow `Any` exception for the opaque **storage** columns
(`snapshot_data`/`raw_data` JSON at `:71-72`) per the report's recommendation — that is a
docs/standards change (Group A/standards), not code.

### Assessment to do before implementing Part B

1. Grep `_ANOMALY_CHECKS` and every `raw_data[` access in `repositories/snapshot.py` — count
   distinct keys and which the checks depend on.
2. Confirm whether `SnapshotReport.raw_data` is read by the frontend at all. If unused → drop it
   from the response (cheapest fix, closes the API `Any` drift outright).
3. Decide Option 1 vs 2 from that data.

### Risks

- Anomaly-check correctness is safety-relevant (diagnostics). Any refactor of the checks needs the
  full snapshot test suite green and ideally a before/after diff on a captured fixture.
- Persisted JSON columns: changing the *storage* shape would need an Alembic migration; changing
  only the *response* model does not.
