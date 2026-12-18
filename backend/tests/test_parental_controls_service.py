"""``ParentalControlsService`` against a recording ``CallPolicyRepository``
(WS8b §9.1).

These assert on what the service asks the provider for (the ``desired``
policy, the ``current`` handles, the ``change`` and which method), on what it
stores after success and after failure, and on its validation. The VoIP.ms
calls each request turns into are the adapter's business
(``test_voipms_call_policy.py``, the parity and behaviour suites).
"""

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import time

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.models.call_policy import (
    CallPolicy,
    LineAttachment,
    PolicyApplyError,
    PolicyAspect,
    PolicyChange,
    PolicyContact,
    PolicyHandles,
    PolicyWindow,
)
from app.models.parental_controls import (
    AfterHoursAction,
    AlreadyDisabledError,
    AlreadyEnabledError,
    DuplicateContactError,
    MultipleVoicemailsError,
    NotConfiguredError,
    ScheduleInput,
    ScheduleType,
    UnknownVoicemailError,
)
from app.repositories.parental_controls import ParentalControlsRepository
from app.schedule_timezone import EmptyWindowError
from app.services.call_policy import build_policy
from app.services.parental_controls import (
    ParentalControlsService,
    _parse_time,
)
from tests.conftest import TEST_ACCOUNT_ID
from tests.fakes.recording_call_policy import (
    BOX,
    LINE,
    Call,
    RecordingBoundProvider,
    RecordingCallPolicy,
)

DID = "3035550100"
UNKNOWN_DID = "3035550999"
GRANDMA = "3035551111"
DOCTOR = "3035552222"
WD = ScheduleType.WEEKDAY
WE = ScheduleType.WEEKEND

HOURS = PolicyChange(aspects=frozenset({PolicyAspect.HOURS}))
ADMISSION = PolicyChange(aspects=frozenset({PolicyAspect.ADMISSION}))
INTERNATIONAL = PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL}))


class Boom(Exception):
    """The provider's own error, as the adapter would raise it."""


def _window(kind: str, start: str, end: str) -> ScheduleInput:
    return ScheduleInput(schedule_type=kind, active_start=start, active_end=end)


DAY = _window("weekday", "08:00", "20:00")
WEEKEND_DAY = _window("weekend", "09:00", "21:00")


# --- the harness -----------------------------------------------------------------


@pytest.fixture
def session():
    engine = create_engine("sqlite://", echo=False)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@dataclass
class Env:
    session: Session
    service: ParentalControlsService
    rec: RecordingCallPolicy
    repo: ParentalControlsRepository

    @property
    def calls(self) -> list[Call]:
        return self.rec.calls

    def last(self) -> Call:
        return self.rec.calls[-1]

    def clear(self) -> None:
        self.rec.calls.clear()

    def policy(self) -> CallPolicy:
        """The policy the line's committed rows describe."""
        self.session.expire_all()
        controls = self.repo.get_controls(DID)
        assert controls is not None
        return build_policy(
            controls, self.repo.get_contacts(DID), self.repo.get_schedules(DID)
        )

    def handles(self) -> PolicyHandles:
        self.session.expire_all()
        return self.repo.handles(DID)

    def contact_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.repo.get_contacts(DID)]

    def fail_with(
        self, cause: Exception, handles: PolicyHandles | None = None
    ) -> PolicyApplyError:
        """The next write fails after a provider write, reporting ``handles``
        (default: the stored ones, every ref changed)."""
        if handles is None:
            stored = self.handles()
            handles = PolicyHandles(
                {k: f"after-{v or 'none'}" for k, v in stored.contacts.items()},
                {k: f"after-{v or 'none'}" for k, v in stored.windows.items()},
            )
        error = PolicyApplyError(handles, ("orphan-1",), cause)
        self.rec.fail_next(error)
        return error


def _env(
    session: Session,
    rec: RecordingCallPolicy | None = None,
    *,
    stores_rules: bool = True,
) -> Env:
    provider = RecordingBoundProvider(rec, stores_rules=stores_rules)
    service = ParentalControlsService(session, provider, TEST_ACCOUNT_ID)
    repo = ParentalControlsRepository(session, TEST_ACCOUNT_ID)
    return Env(session, service, provider.recorder, repo)


@pytest.fixture
def env(session) -> Env:
    return _env(session)


async def _on(
    env: Env,
    *,
    contacts: int = 0,
    windows: tuple[ScheduleInput, ...] = (),
    off: bool = False,
) -> None:
    """Controls on, then ``contacts`` contacts (Grandma, then the doctor as an
    emergency contact), then ``windows``, optionally off again; the recorder
    is cleared after."""
    await env.service.enable_controls(DID)
    people = [(GRANDMA, "Grandma", False), (DOCTOR, "Doctor", True)]
    for number, name, emergency in people[:contacts]:
        await env.service.add_contact(DID, number, name, emergency=emergency)
    if windows:
        await env.service.set_schedules(DID, list(windows))
    if off:
        await env.service.disable_controls(DID)
    env.clear()


def _policy(**overrides: object) -> CallPolicy:
    """A fresh line's policy as the service states it."""
    base: dict[str, object] = {
        "number": DID,
        "line_ref": LINE,
        "voicemail_ref": BOX,
        "timezone": "America/New_York",
        "enabled": True,
        "allow_all_callers": False,
        "after_hours": AfterHoursAction.VOICEMAIL,
        "lock_international": True,
        "contacts": (),
        "windows": (),
    }
    base.update(overrides)
    return CallPolicy(**base)  # type: ignore[arg-type]


def _assert_apply(
    call: Call, desired: CallPolicy, current: PolicyHandles, change: PolicyChange
) -> None:
    assert call.method == "apply"
    assert call.desired == desired
    assert call.current == current
    assert call.change == change


# --- _parse_time -----------------------------------------------------------------


class TestParseTime:
    def test_valid(self):
        assert _parse_time("08:30") == time(8, 30)

    def test_midnight(self):
        assert _parse_time("00:00") == time(0, 0)

    def test_invalid_format(self):
        with pytest.raises(ValueError):
            _parse_time("8")

    def test_invalid_values(self):
        with pytest.raises(ValueError):
            _parse_time("25:00")

    def test_non_numeric(self):
        with pytest.raises(ValueError):
            _parse_time("ab:cd")


# --- enable ------------------------------------------------------------------------


class TestFirstEnable:
    async def test_attaches_the_line_then_reconciles_the_whole_policy(self, env):
        result = await env.service.enable_controls(DID)

        attach, write = env.calls
        assert attach == Call(
            "attach_line", requested_voicemail=None, recorded_voicemail=None
        )
        assert write == Call("reconcile", _policy(), PolicyHandles())
        assert result.enabled is True
        assert result.did == DID
        assert result.voicemail_id == BOX
        controls = env.repo.get_controls(DID)
        assert (controls.sub_account_id, controls.voicemail_id) == (LINE, BOX)

    async def test_a_requested_box_is_passed_and_recorded(self, env):
        result = await env.service.enable_controls(DID, voicemail_id="102")

        assert env.calls[0].requested_voicemail == "102"
        assert env.last().desired == _policy(voicemail_ref="102")
        assert result.voicemail_id == "102"

    @pytest.mark.parametrize(
        ("given", "stored"),
        [
            ("America/Denver", "America/Denver"),
            ("Europe/London", "America/New_York"),
            (None, "America/New_York"),
        ],
    )
    async def test_a_new_phone_starts_on_the_given_timezone_if_supported(
        self, env, given, stored
    ):
        result = await env.service.enable_controls(DID, timezone=given)

        assert result.timezone == stored
        assert env.last().desired.timezone == stored

    @pytest.mark.parametrize(
        "error",
        [
            UnknownVoicemailError(),
            MultipleVoicemailsError([]),
            ValueError(f"No sub-account found for DID {DID}"),
        ],
    )
    async def test_an_attach_failure_writes_nothing(self, env, error):
        env.rec.attach_error = error

        with pytest.raises(type(error)):
            await env.service.enable_controls(DID, voicemail_id="999")

        assert [c.method for c in env.calls] == ["attach_line"]
        assert env.repo.get_controls(DID) is None

    @pytest.mark.parametrize("wrapped", [False, True])
    async def test_a_failure_keeps_the_row_off_and_reconciles_it_off(
        self, env, wrapped
    ):
        # D10: the row was committed off, holding the line and the box, before
        # the push; the rollback after the failure leaves it there.
        cause = Boom()
        reported = PolicyHandles(windows={WD: "made-before-failing"})
        if wrapped:
            env.rec.fail_next(PolicyApplyError(reported, (), cause))
        else:
            env.rec.fail_next(cause)

        with pytest.raises(Boom) as info:
            await env.service.enable_controls(DID)

        assert info.value is cause
        assert [c.method for c in env.calls] == [
            "attach_line",
            "reconcile",
            "reconcile",
            "apply",
        ]
        env.session.expire_all()
        controls = env.repo.get_controls(DID)
        assert controls is not None and controls.enabled is False
        assert (controls.sub_account_id, controls.voicemail_id) == (LINE, BOX)
        _, _, restore, lock = env.calls
        assert restore.desired == _policy(enabled=False)
        # The restore starts from what exists now: the reported handles.
        assert restore.current == (reported if wrapped else PolicyHandles())
        # The lock is applied as the new row records it (shown while off).
        _assert_apply(
            lock,
            _policy(enabled=False),
            lock.current,
            PolicyChange(aspects=frozenset({PolicyAspect.INTERNATIONAL})),
        )
        assert controls.lock_international is True

    async def test_a_retry_after_a_failure_reuses_the_box(self, env):
        env.rec.fail_next(Boom())
        with pytest.raises(Boom):
            await env.service.enable_controls(DID)
        env.clear()

        await env.service.enable_controls(DID)

        assert env.calls[0] == Call(
            "attach_line", requested_voicemail=None, recorded_voicemail=BOX
        )
        assert env.repo.get_controls(DID).enabled is True

    async def test_already_enabled_is_refused_without_a_provider_call(self, env):
        await _on(env)

        with pytest.raises(AlreadyEnabledError):
            await env.service.enable_controls(DID)

        assert env.calls == []


class TestReenable:
    async def test_reuses_the_recorded_box_and_rebuilds_with_stored_handles(self, env):
        await _on(env, contacts=2, windows=(DAY,), off=True)
        before = env.handles()
        assert before.windows == {WD: ""}  # disable cleared the condition

        result = await env.service.enable_controls(DID)

        attach, write = env.calls
        assert attach == Call(
            "attach_line", requested_voicemail=None, recorded_voicemail=BOX
        )
        assert write.method == "reconcile"
        assert write.current == before
        assert write.desired == env.policy()
        assert write.desired.enabled is True
        assert len(write.desired.contacts) == 2
        assert write.desired.windows == (PolicyWindow(WD, time(8), time(20)),)
        assert result.enabled is True
        assert result.voicemail_id == BOX
        assert env.handles().windows[WD] != ""  # the rebuilt condition is stored

    async def test_turning_back_on_keeps_the_chosen_timezone(self, env):
        await env.service.enable_controls(DID, timezone="America/Denver")
        await env.service.disable_controls(DID)

        result = await env.service.enable_controls(DID, timezone="America/Chicago")

        assert result.timezone == "America/Denver"
        assert env.last().desired.timezone == "America/Denver"

    async def test_a_requested_box_is_passed_with_the_recorded_one(self, env):
        await _on(env, off=True)

        await env.service.enable_controls(DID, voicemail_id="102")

        assert env.calls[0] == Call(
            "attach_line", requested_voicemail="102", recorded_voicemail=BOX
        )

    async def test_the_line_found_now_is_used_and_stored(self, env):
        # D11: the provider's line moved while controls were off.
        await _on(env, contacts=1, windows=(DAY,), off=True)
        env.rec.attachment = LineAttachment("100000_moved", BOX)

        await env.service.enable_controls(DID)

        assert env.last().method == "reconcile"
        assert env.last().desired.line_ref == "100000_moved"
        env.session.expire_all()
        assert env.repo.get_controls(DID).sub_account_id == "100000_moved"

    async def test_a_requested_box_is_routed_to_and_stored(self, env):
        # D12: the chosen box takes effect.
        await _on(env, off=True)

        result = await env.service.enable_controls(DID, voicemail_id="102")

        assert env.last().desired.voicemail_ref == "102"
        assert result.voicemail_id == "102"

    async def test_a_failure_keeps_the_found_line_and_box_with_controls_off(self, env):
        # D10: the line and box attach found are committed (off) before the
        # push, so a failure keeps them (D11/D12 then stand for the retry).
        await _on(env, off=True)
        env.rec.attachment = LineAttachment("100000_moved", BOX)
        env.rec.fail_next(Boom())

        with pytest.raises(Boom):
            await env.service.enable_controls(DID, voicemail_id="102")

        env.session.expire_all()
        controls = env.repo.get_controls(DID)
        assert controls.enabled is False
        assert (controls.sub_account_id, controls.voicemail_id) == (
            "100000_moved",
            "102",
        )

    async def test_a_failure_keeps_the_reported_handles_and_reconciles_off(self, env):
        await _on(env, contacts=2, windows=(DAY,), off=True)
        env.rec.attachment = LineAttachment("100000_moved", BOX)
        error = env.fail_with(Boom())

        with pytest.raises(Boom) as info:
            await env.service.enable_controls(DID)

        assert info.value is error.cause
        assert [c.method for c in env.calls] == [
            "attach_line",
            "reconcile",
            "reconcile",
        ]
        assert env.repo.get_controls(DID).enabled is False
        restore = env.last()
        # Off, on the line found now, from the handles that exist now.
        assert restore.desired == replace(
            env.policy(), enabled=False, line_ref="100000_moved"
        )
        assert restore.desired.enabled is False
        assert restore.current == error.handles
        # What the restore answered is stored (windows cleared, D8).
        assert env.handles().windows == {WD: ""}

    async def test_an_unwrapped_failure_still_reconciles_off(self, env):
        await _on(env, contacts=1, windows=(DAY,), off=True)
        before = env.handles()
        env.rec.fail_next(Boom())

        with pytest.raises(Boom):
            await env.service.enable_controls(DID)

        assert env.repo.get_controls(DID).enabled is False
        restore = env.last()
        assert restore.method == "reconcile"
        assert restore.desired == env.policy()
        assert restore.desired.enabled is False
        assert restore.current == before

    @pytest.mark.parametrize("wrapped", [False, True])
    async def test_a_failed_restore_still_raises_the_original_error(
        self, session, caplog, wrapped
    ):
        class RestoreFails(RecordingCallPolicy):
            armed = False

            async def reconcile(self, desired, current):
                if self.armed and not desired.enabled:
                    self.calls.append(Call("reconcile", desired, current))
                    if wrapped:
                        raise PolicyApplyError(
                            PolicyHandles(windows={WD: "left-by-restore"}),
                            (),
                            RuntimeError(),
                        )
                    raise RuntimeError("restore failed")
                return await super().reconcile(desired, current)

        rec = RestoreFails()
        env = _env(session, rec)
        await _on(env, windows=(DAY,), off=True)
        rec.armed = True
        env.rec.fail_next(Boom())

        with caplog.at_level(logging.WARNING), pytest.raises(Boom):
            await env.service.enable_controls(DID)

        assert [c.method for c in env.calls] == [
            "attach_line",
            "reconcile",
            "reconcile",
        ]
        assert "Could not restore routing" in caplog.text
        assert env.repo.get_controls(DID).enabled is False
        if wrapped:
            # What the failed restore reports is stored too.
            assert env.handles().windows == {WD: "left-by-restore"}

    async def test_a_wrapped_failure_then_a_failed_restore_keeps_the_handles(
        self, session
    ):
        class RestoreFails(RecordingCallPolicy):
            armed = False

            async def reconcile(self, desired, current):
                if self.armed and not desired.enabled:
                    self.calls.append(Call("reconcile", desired, current))
                    raise RuntimeError("restore failed")
                return await super().reconcile(desired, current)

        rec = RestoreFails()
        env = _env(session, rec)
        await _on(env, windows=(DAY,), off=True)
        rec.armed = True
        error = env.fail_with(Boom(), PolicyHandles({}, {WD: "made-then-failed"}))

        with pytest.raises(Boom):
            await env.service.enable_controls(DID)

        assert env.handles() == error.handles

    async def test_a_database_failure_after_success_restores_from_the_answer(
        self, env, monkeypatch
    ):
        # The push succeeded but storing it failed: the restore must start
        # from what the push made, not from the handles before it.
        await _on(env, windows=(DAY,), off=True)
        original = env.repo.store_handles
        calls = 0

        def fails_once(did, handles):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("database down")
            return original(did, handles)

        monkeypatch.setattr(env.repo, "store_handles", fails_once)
        monkeypatch.setattr(env.service._repo, "store_handles", fails_once)

        with pytest.raises(RuntimeError):
            await env.service.enable_controls(DID)

        _, push, restore = env.calls
        assert push.current.windows == {WD: ""}  # disable deleted it (D8)
        # The push made a condition; the restore is told about it.
        assert restore.current.windows[WD].startswith("ref-")


# --- disable -----------------------------------------------------------------------


class TestDisable:
    async def test_reconciles_the_policy_with_controls_off(self, env):
        await _on(env, contacts=2, windows=(DAY, WEEKEND_DAY))
        before = env.handles()

        result = await env.service.disable_controls(DID)

        (write,) = env.calls
        assert write.method == "reconcile"
        assert write.current == before
        assert write.desired == replace(env.policy(), enabled=False)
        assert write.desired.enabled is False
        assert result.enabled is False
        after = env.handles()
        assert after.windows == {WD: "", WE: ""}  # D8: deleted refs not kept
        assert after.contacts == before.contacts

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.disable_controls(UNKNOWN_DID)
        assert env.calls == []

    async def test_already_disabled(self, env):
        await _on(env, off=True)

        with pytest.raises(AlreadyDisabledError):
            await env.service.disable_controls(DID)
        assert env.calls == []

    async def test_a_failure_keeps_controls_on_and_the_reported_handles(self, env):
        await _on(env, contacts=2, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom) as info:
            await env.service.disable_controls(DID)

        assert info.value is error.cause
        assert env.repo.get_controls(DID).enabled is True
        assert env.handles() == error.handles

    async def test_a_failure_before_any_write_keeps_the_stored_handles(self, env):
        await _on(env, contacts=2, windows=(DAY,))
        before = env.handles()
        env.rec.fail_next(Boom())

        with pytest.raises(Boom):
            await env.service.disable_controls(DID)

        assert env.repo.get_controls(DID).enabled is True
        assert env.handles() == before


# --- contacts ----------------------------------------------------------------------


class TestAddContact:
    async def test_applies_the_new_contact_then_stores_its_row_and_handle(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        before = env.handles()
        policy = env.policy()

        result = await env.service.add_contact(DID, DOCTOR, "Doctor", emergency=True)

        (write,) = env.calls
        new_id = uuid.UUID(result.id)
        added = PolicyContact(new_id, DOCTOR, "Doctor", True)
        desired = replace(policy, contacts=(*policy.contacts, added))
        change = PolicyChange(contacts=frozenset({new_id}))
        _assert_apply(write, desired, before, change)
        assert new_id not in write.current.contacts  # added: desired only
        assert result.phone_number == DOCTOR
        assert result.display_name == "Doctor"
        assert result.emergency is True
        handles = env.handles()
        assert handles.contacts[new_id].startswith("ref-")

    async def test_the_number_is_normalised_before_it_is_applied(self, env):
        await _on(env)

        result = await env.service.add_contact(DID, "(303) 555-1111", "Grandma")

        assert result.phone_number == GRANDMA
        assert env.last().desired.contacts[0].number == GRANDMA

    async def test_a_duplicate_is_refused_without_a_provider_call(self, env):
        await _on(env, contacts=1)

        with pytest.raises(DuplicateContactError):
            await env.service.add_contact(DID, "303-555-1111", "Also Grandma")
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.add_contact(UNKNOWN_DID, GRANDMA, "Grandma")
        assert env.calls == []

    async def test_no_row_is_written_when_the_provider_fails(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom) as info:
            await env.service.add_contact(DID, DOCTOR, "Doctor")

        assert info.value is error.cause
        assert [c.phone_number for c in env.repo.get_contacts(DID)] == [GRANDMA]
        # The handles of the rows that exist are those the provider reported.
        assert env.handles() == error.handles

    async def test_no_row_is_written_on_a_failure_before_any_write(self, env):
        await _on(env, contacts=1)
        before = env.handles()
        env.rec.fail_next(Boom())

        with pytest.raises(Boom):
            await env.service.add_contact(DID, DOCTOR, "Doctor")

        assert len(env.repo.get_contacts(DID)) == 1
        assert env.handles() == before

    async def test_get_contacts(self, env):
        await _on(env, contacts=2)

        result = await env.service.get_contacts(DID)

        assert result.total == 2
        assert [c.display_name for c in result.contacts] == ["Grandma", "Doctor"]
        assert env.calls == []

    async def test_get_contacts_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.get_contacts(UNKNOWN_DID)


class TestSetContactEmergency:
    async def test_applies_the_changed_contact(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        before = env.handles()
        (grandma,) = env.contact_ids()

        result = await env.service.set_contact_emergency(
            DID, str(grandma), emergency=True
        )

        assert result.emergency is True
        desired = env.policy()
        assert desired.contacts[0].emergency is True
        change = PolicyChange(contacts=frozenset({grandma}))
        _assert_apply(env.last(), desired, before, change)

    async def test_a_failure_rolls_the_flag_back(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        (grandma,) = env.contact_ids()
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.set_contact_emergency(DID, str(grandma), emergency=True)

        assert env.repo.get_contacts(DID)[0].emergency is False
        assert env.handles() == error.handles

    async def test_a_contact_of_another_line_is_not_found(self, env):
        await _on(env)
        other = env.repo.add_contact(UNKNOWN_DID, "3035559999", "Other")
        env.session.commit()

        with pytest.raises(ValueError, match="not found"):
            await env.service.set_contact_emergency(DID, str(other.id), emergency=True)
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_contact_emergency(
                UNKNOWN_DID, str(uuid.uuid4()), emergency=True
            )


class TestRemoveContact:
    async def test_applies_the_policy_without_the_contact(self, env):
        await _on(env, contacts=2, windows=(DAY,))
        before = env.handles()
        grandma, doctor = env.contact_ids()

        await env.service.remove_contact(DID, str(grandma))

        desired = env.policy()
        assert [c.contact_id for c in desired.contacts] == [doctor]
        change = PolicyChange(contacts=frozenset({grandma}))
        _assert_apply(env.last(), desired, before, change)
        assert before.contacts[grandma]  # current holds the removed one's ref
        assert (await env.service.get_contacts(DID)).total == 1

    async def test_a_failure_keeps_the_row(self, env):
        await _on(env, contacts=1)
        (grandma,) = env.contact_ids()
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.remove_contact(DID, str(grandma))

        assert env.contact_ids() == [grandma]
        assert env.handles() == error.handles

    async def test_a_contact_of_another_line_is_not_found(self, env):
        await _on(env, contacts=1)
        (grandma,) = env.contact_ids()
        env.repo.create_controls("3035550199", "100000_other", "102")
        env.session.commit()

        with pytest.raises(ValueError, match="not found"):
            await env.service.remove_contact("3035550199", str(grandma))
        assert env.calls == []
        assert env.contact_ids() == [grandma]

    async def test_an_invalid_id_is_refused(self, env):
        await _on(env)

        with pytest.raises(ValueError, match="Invalid contact ID"):
            await env.service.remove_contact(DID, "not-a-uuid")
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.remove_contact(UNKNOWN_DID, str(uuid.uuid4()))


# --- schedules ---------------------------------------------------------------------


class TestSetSchedules:
    async def test_applies_the_hours_then_stores_the_windows_and_handles(self, env):
        await _on(env, contacts=1)
        before = env.handles()

        result = await env.service.set_schedules(DID, [DAY])

        assert [(r.schedule_type, r.active_start, r.active_end) for r in result] == [
            ("weekday", "08:00", "20:00")
        ]
        desired = env.policy()
        assert desired.windows == (PolicyWindow(WD, time(8), time(20)),)
        _assert_apply(env.last(), desired, before, HOURS)
        assert WD not in env.last().current.windows  # added: desired only
        assert env.handles().windows[WD].startswith("ref-")

    async def test_an_overnight_window_is_stored_and_stated_as_entered(self, env):
        await _on(env)

        result = await env.service.set_schedules(
            DID, [_window("weekday", "20:00", "08:00")]
        )

        assert (result[0].active_start, result[0].active_end) == ("20:00", "08:00")
        assert env.last().desired.windows == (PolicyWindow(WD, time(20), time(8)),)

    async def test_a_re_save_states_both_windows_with_the_stored_handles(self, env):
        await _on(env, windows=(DAY,))
        before = env.handles()

        await env.service.set_schedules(
            DID, [_window("weekday", "07:00", "19:00"), WEEKEND_DAY]
        )

        assert env.last().current == before
        assert env.last().desired.windows == (
            PolicyWindow(WD, time(7), time(19)),
            PolicyWindow(WE, time(9), time(21)),
        )
        assert env.last().change == HOURS

    async def test_while_off_the_hours_are_still_applied(self, env):
        # The adapter makes no condition for a line that is off (D4).
        await _on(env, off=True)

        await env.service.set_schedules(DID, [DAY])

        (write,) = env.calls
        assert write.method == "apply"
        assert write.change == HOURS
        assert write.desired.enabled is False

    async def test_a_failure_stores_no_window(self, env):
        await _on(env, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom) as info:
            await env.service.set_schedules(DID, [DAY, WEEKEND_DAY])

        assert info.value is error.cause
        assert [s.schedule_type for s in env.repo.get_schedules(DID)] == [WD]
        assert env.handles() == error.handles

    async def test_a_duplicate_type_is_refused_before_any_write(self, env):
        await _on(env)

        with pytest.raises(ValueError, match="Duplicate"):
            await env.service.set_schedules(
                DID, [DAY, _window("weekday", "09:00", "21:00")]
            )
        assert env.calls == []
        assert env.repo.get_schedules(DID) == []

    async def test_an_empty_window_is_refused_before_any_write(self, env):
        await _on(env)
        # The API model refuses this too; the service must not rely on it.
        empty = ScheduleInput.model_construct(
            schedule_type="weekday", active_start="08:00", active_end="08:00"
        )

        with pytest.raises(EmptyWindowError):
            await env.service.set_schedules(DID, [empty])
        assert env.calls == []

    async def test_a_badly_formed_time_is_refused_before_any_write(self, env):
        await _on(env)
        bad = ScheduleInput.model_construct(
            schedule_type="weekday", active_start="8", active_end="20:00"
        )

        with pytest.raises(ValueError, match="HH:MM"):
            await env.service.set_schedules(DID, [bad])
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_schedules(UNKNOWN_DID, [DAY])
        assert env.calls == []


class TestRemoveSchedules:
    async def test_applies_the_hours_without_windows(self, env):
        await _on(env, contacts=1, windows=(DAY, WEEKEND_DAY))
        before = env.handles()

        await env.service.remove_schedules(DID)

        desired = env.policy()
        assert desired.windows == ()
        _assert_apply(env.last(), desired, before, HOURS)
        assert set(before.windows) == {WD, WE}
        assert env.repo.get_schedules(DID) == []

    async def test_a_failure_keeps_the_windows(self, env):
        await _on(env, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.remove_schedules(DID)

        assert len(env.repo.get_schedules(DID)) == 1
        assert env.handles() == error.handles

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.remove_schedules(UNKNOWN_DID)


# --- line settings -----------------------------------------------------------------


class TestAfterHoursAction:
    async def test_while_on_the_hours_are_applied(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        before = env.handles()

        result = await env.service.set_after_hours_action(DID, AfterHoursAction.BUSY)

        assert result.after_hours_action == "busy"
        desired = env.policy()
        assert desired.after_hours == AfterHoursAction.BUSY
        _assert_apply(env.last(), desired, before, HOURS)

        await env.service.set_after_hours_action(DID, AfterHoursAction.VOICEMAIL)
        assert env.last().desired.after_hours == AfterHoursAction.VOICEMAIL

    async def test_while_off_only_the_row_changes(self, env):
        await _on(env, windows=(DAY,), off=True)

        result = await env.service.set_after_hours_action(DID, AfterHoursAction.BUSY)

        assert result.after_hours_action == "busy"
        assert env.calls == []
        assert env.policy().after_hours == AfterHoursAction.BUSY

    async def test_a_failure_rolls_the_choice_back(self, env):
        await _on(env, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.set_after_hours_action(DID, AfterHoursAction.BUSY)

        assert env.policy().after_hours == AfterHoursAction.VOICEMAIL
        assert env.handles() == error.handles

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_after_hours_action(UNKNOWN_DID, AfterHoursAction.BUSY)


class TestTimezone:
    async def test_while_on_the_hours_are_applied_in_the_new_zone(self, env):
        await _on(env, contacts=1, windows=(_window("weekday", "16:00", "22:30"),))
        before = env.handles()

        result = await env.service.set_timezone(DID, "America/Denver")

        assert result.timezone == "America/Denver"
        desired = env.policy()
        assert desired.timezone == "America/Denver"
        # Stored as entered: the adapter converts (and splits) them.
        assert desired.windows == (PolicyWindow(WD, time(16), time(22, 30)),)
        _assert_apply(env.last(), desired, before, HOURS)

    async def test_while_off_only_the_row_changes(self, env):
        await _on(env, windows=(DAY,), off=True)

        result = await env.service.set_timezone(DID, "America/Denver")

        assert result.timezone == "America/Denver"
        assert env.calls == []

    async def test_a_failure_rolls_the_zone_back(self, env):
        await _on(env, windows=(DAY,))
        env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.set_timezone(DID, "America/Denver")

        assert env.policy().timezone == "America/New_York"

    async def test_an_unsupported_zone_is_refused(self, env):
        await _on(env)

        with pytest.raises(ValueError, match="Unsupported"):
            await env.service.set_timezone(DID, "Mars/Olympus_Mons")
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_timezone(UNKNOWN_DID, "America/Denver")

    def test_supported_timezones(self, env):
        zones = env.service.get_supported_timezones()
        assert any(z.id == "America/Denver" for z in zones)


class TestLockInternational:
    @pytest.mark.parametrize("off", [False, True])
    async def test_applies_the_lock_whether_on_or_off(self, env, off):
        await _on(env, contacts=1, off=off)
        before = env.handles()

        result = await env.service.set_lock_international(DID, False)

        assert result.lock_international is False
        desired = env.policy()
        assert desired.lock_international is False
        _assert_apply(env.last(), desired, before, INTERNATIONAL)

        result = await env.service.set_lock_international(DID, True)
        assert result.lock_international is True
        assert env.last().desired.lock_international is True
        assert env.last().change == INTERNATIONAL

    async def test_a_failure_keeps_the_line_locked(self, env):
        await _on(env)
        env.rec.fail_next(Boom())

        with pytest.raises(Boom):
            await env.service.set_lock_international(DID, False)

        assert (await env.service.get_status(DID)).lock_international is True

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_lock_international(UNKNOWN_DID, False)


class TestAllowAllCallers:
    async def test_while_on_admission_is_applied(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        before = env.handles()

        result = await env.service.set_allow_all_callers(DID, True)

        assert result.allow_all_callers is True
        desired = env.policy()
        assert desired.allow_all_callers is True
        _assert_apply(env.last(), desired, before, ADMISSION)

        result = await env.service.set_allow_all_callers(DID, False)
        assert result.allow_all_callers is False
        assert env.last().desired.allow_all_callers is False
        assert env.last().change == ADMISSION

    async def test_while_off_only_the_row_changes(self, env):
        await _on(env, off=True)

        result = await env.service.set_allow_all_callers(DID, True)

        assert result.allow_all_callers is True
        assert env.calls == []

    async def test_a_failure_changes_nothing_here(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.set_allow_all_callers(DID, True)

        assert env.policy().allow_all_callers is False
        assert env.handles() == error.handles

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.set_allow_all_callers(UNKNOWN_DID, True)


# --- sync --------------------------------------------------------------------------


class TestSyncConfig:
    async def test_while_on_reconciles_the_whole_policy(self, env):
        # D7: reconcile, so the international lock is re-asserted too.
        await _on(env, contacts=2, windows=(DAY,))
        before = env.handles()

        await env.service.sync_config(DID)

        (write,) = env.calls
        assert write.method == "reconcile"
        assert write.desired == env.policy()
        assert write.current == before

    async def test_a_contact_without_a_handle_gets_the_one_returned(self, env):
        await _on(env, contacts=1)
        (grandma,) = env.contact_ids()
        env.repo.update_contact_filtering_id(grandma, "")
        env.session.commit()

        await env.service.sync_config(DID)

        assert env.last().current.contacts == {grandma: ""}
        assert env.handles().contacts[grandma].startswith("ref-")

    async def test_while_off_makes_no_call(self, env):
        await _on(env, contacts=1, windows=(DAY,), off=True)

        await env.service.sync_config(DID)

        assert env.calls == []

    async def test_a_failure_stores_the_reported_handles(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        error = env.fail_with(Boom())

        with pytest.raises(Boom):
            await env.service.sync_config(DID)

        assert env.handles() == error.handles

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.sync_config(UNKNOWN_DID)


# --- status ------------------------------------------------------------------------


class TestStatus:
    async def test_reports_the_rows(self, env):
        await _on(env, contacts=1, windows=(DAY,))

        status = await env.service.get_status(DID)

        assert status.did == DID
        assert status.enabled is True
        assert status.voicemail_id == BOX
        assert status.after_hours_action == "voicemail"
        assert status.allow_all_callers is False
        assert status.lock_international is True
        assert status.timezone == "America/New_York"
        assert [c.display_name for c in status.contacts] == ["Grandma"]
        assert [s.schedule_type for s in status.schedules] == ["weekday"]
        assert env.calls == []

    async def test_not_configured(self, env):
        with pytest.raises(NotConfiguredError):
            await env.service.get_status(UNKNOWN_DID)


# --- the write contract, across operations (§4.2, §4.3) ---------------------------

Op = Callable[[Env], Awaitable[object]]


OPERATIONS: dict[str, Op] = {
    "disable": lambda env: env.service.disable_controls(DID),
    "add_contact": lambda env: env.service.add_contact(DID, DOCTOR, "Doctor"),
    "set_emergency": lambda env: env.service.set_contact_emergency(
        DID, str(env.contact_ids()[0]), emergency=True
    ),
    "remove_contact": lambda env: env.service.remove_contact(
        DID, str(env.contact_ids()[0])
    ),
    "set_schedules": lambda env: env.service.set_schedules(DID, [WEEKEND_DAY]),
    "remove_schedules": lambda env: env.service.remove_schedules(DID),
    "after_hours": lambda env: env.service.set_after_hours_action(
        DID, AfterHoursAction.BUSY
    ),
    "timezone": lambda env: env.service.set_timezone(DID, "America/Denver"),
    "lock": lambda env: env.service.set_lock_international(DID, False),
    "allow_all": lambda env: env.service.set_allow_all_callers(DID, True),
    "sync": lambda env: env.service.sync_config(DID),
}


class TestWriteContract:
    @pytest.mark.parametrize("name", list(OPERATIONS))
    async def test_a_failure_raises_the_cause_and_stores_the_reported_handles(
        self, env, name, caplog
    ):
        await _on(env, contacts=1, windows=(DAY,))
        error = env.fail_with(Boom())

        with (
            caplog.at_level(logging.WARNING, "app.services.parental_controls"),
            pytest.raises(Boom) as info,
        ):
            await OPERATIONS[name](env)

        assert info.value is error.cause
        assert not isinstance(info.value, PolicyApplyError)
        assert env.handles() == error.handles
        # Orphans are reported by ref and line only.
        assert any(
            "orphan-1" in r.getMessage() and DID in r.getMessage()
            for r in caplog.records
        )

    @pytest.mark.parametrize("name", list(OPERATIONS))
    async def test_success_stores_the_returned_handles(self, session, name):
        rec = _KeepsAnswers()
        env = _env(session, rec)
        await _on(env, contacts=1, windows=(DAY,))

        await OPERATIONS[name](env)

        answer = rec.answers[-1]
        stored = env.handles()
        # Every answered key still stored holds exactly the answered ref.
        for key, ref in answer.contacts.items():
            assert stored.contacts.get(key, ref) == ref
        for kind, ref in answer.windows.items():
            assert stored.windows.get(kind, ref) == ref
        # And the answer reached the database (not only skipped keys).
        answered = [
            *(stored.contacts.get(k) for k in answer.contacts),
            *(stored.windows.get(k) for k in answer.windows),
        ]
        assert any(r and r.startswith("answer-") for r in answered) or not any(
            [*answer.contacts.values(), *answer.windows.values()]
        )
        # Every remaining row had a key in the answer (nothing left stale).
        assert set(stored.windows) <= set(answer.windows)
        assert set(stored.contacts) <= set(answer.contacts)


class _KeepsAnswers(RecordingCallPolicy):
    """Answers a fresh ref for every handle it returns (a re-made row's ref
    differs from the stored one), so storing the answer is observable for
    every operation."""

    def __init__(self) -> None:
        super().__init__()
        self.answers: list[PolicyHandles] = []

    def _answer(self, desired, current, change=None) -> PolicyHandles:
        answer = super()._answer(desired, current, change)
        n = len(self.answers)
        # Untouched keys come back as they are (the contract); only what the
        # change names (everything, for reconcile) gets a fresh ref.
        contacts_touched = set(answer.contacts)
        hours = True
        if change is not None:
            contacts_touched = set(change.contacts)
            hours = PolicyAspect.HOURS in change.aspects
        fresh = PolicyHandles(
            {
                k: f"answer-{k}-{n}" if k in contacts_touched and ref else ref
                for k, ref in answer.contacts.items()
            },
            {
                k: f"answer-{k}-{n}" if hours and ref else ref
                for k, ref in answer.windows.items()
            },
        )
        self.answers.append(fresh)
        return fresh


class TestCallTimeProvider:
    """A provider that keeps no rules (``stores_rules=False``, §3.9): nothing
    is stored for it, on success or failure."""

    @pytest.fixture
    def env(self, session) -> Env:
        return _env(session, stores_rules=False)

    async def test_success_stores_no_handles(self, env):
        await _on(env, contacts=1, windows=(DAY,))
        (grandma,) = env.contact_ids()
        env.repo.update_contact_filtering_id(grandma, "")
        env.session.commit()

        await env.service.set_schedules(DID, [DAY, WEEKEND_DAY])
        await env.service.sync_config(DID)

        # The service still states the policy; the refs answered are dropped.
        assert env.last().method == "reconcile"
        handles = env.handles()
        assert handles.contacts == {grandma: ""}
        assert handles.windows == {WD: "", WE: ""}

    async def test_a_new_contact_gets_no_handle(self, env):
        await _on(env)

        result = await env.service.add_contact(DID, DOCTOR, "Doctor")

        assert env.handles().contacts == {uuid.UUID(result.id): ""}

    async def test_a_re_enable_stores_no_handles(self, env):
        await _on(env, contacts=1, windows=(DAY,), off=True)

        await env.service.enable_controls(DID)

        # Reconcile answered fresh refs for the contact and the window.
        assert env.last().method == "reconcile"
        handles = env.handles()
        assert set(handles.contacts.values()) == {""}
        assert handles.windows == {WD: ""}

    async def test_a_failure_stores_no_handles(self, env, caplog):
        await _on(env, contacts=1, windows=(DAY,))
        env.fail_with(Boom(), PolicyHandles({}, {WD: "after"}))  # orphans one

        with caplog.at_level(logging.WARNING), pytest.raises(Boom):
            await env.service.set_schedules(DID, [DAY])

        assert env.handles().windows == {WD: ""}
        # Nothing is orphaned on a provider that keeps no rules (§3.9).
        assert "orphan-1" not in caplog.text

    async def test_a_failed_re_enable_still_restores(self, env):
        await _on(env, contacts=1, windows=(DAY,), off=True)
        env.fail_with(Boom(), PolicyHandles({}, {WD: "after"}))

        with pytest.raises(Boom):
            await env.service.enable_controls(DID)

        assert env.last().method == "reconcile"
        assert env.last().desired.enabled is False
        assert env.handles().windows == {WD: ""}
