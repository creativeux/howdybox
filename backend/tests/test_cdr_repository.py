from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.clients.voipms import VoipMsClient, VoipMsError
from app.models.cdr import CallDirection, CallDisposition, CallReason
from app.repositories.protocols import CallLookupError, CdrRepository
from app.repositories.voipms.cdr import (
    VoipMsCdrRepository,
    _cdr_datetime_to_utc,
    _read_routing,
)
from app.repositories.voipms.models.cdr import VoipMsCDREntry, VoipMsCDRResponse
from app.repositories.voipms.scope import VoipMsAccess


def _entry(**overrides) -> VoipMsCDREntry:
    defaults = {
        "date": "2026-03-04 14:32:00",  # March = EST, so UTC identity
        "callerid": "JOHN SMITH 5551234567",
        "destination": "5559876543",
        "description": "Main Line",
        "account": "100000_subaccount",
        "disposition": "ANSWERED",
        "duration": "00:02:34",
        "seconds": 154,
        "rate": "0.01",
        "total": "0.02",
        "uniqueid": "abc123",
    }
    defaults.update(overrides)
    return VoipMsCDREntry(**defaults)


def _resp(entries: list[VoipMsCDREntry]) -> VoipMsCDRResponse:
    return VoipMsCDRResponse(status="success", cdr=entries)


def _repo(incoming=None, outgoing=None) -> tuple[VoipMsCdrRepository, AsyncMock]:
    client = AsyncMock(spec=VoipMsClient)
    client.get_cdr = AsyncMock(
        side_effect=[_resp(incoming or []), _resp(outgoing or [])]
    )
    return VoipMsCdrRepository(VoipMsAccess(client)), client


class TestCdrDatetimeToUtc:
    """timezone=0 is true UTC + the US-Eastern DST amount (verified end-to-end
    against a controlled call 2026-06-28: a call at 18:02:59 UTC returned
    19:02:59)."""

    def test_summer_edt_subtracts_one_hour(self):
        assert _cdr_datetime_to_utc("2026-06-28 19:02:59") == "2026-06-28T18:02:59Z"

    def test_winter_est_is_identity(self):
        assert _cdr_datetime_to_utc("2026-01-15 14:32:00") == "2026-01-15T14:32:00Z"

    def test_dst_transition_boundary_is_binary(self):
        # US 2026 fall-back: Nov 1, 02:00 EDT -> 01:00 EST (= 06:00 UTC).
        assert _cdr_datetime_to_utc("2026-11-01 05:30:00") == "2026-11-01T04:30:00Z"
        assert _cdr_datetime_to_utc("2026-11-01 06:30:00") == "2026-11-01T06:30:00Z"

    def test_unparseable_passes_through_with_warning(self, caplog):
        with caplog.at_level("WARNING", logger="app.repositories.voipms.cdr"):
            assert _cdr_datetime_to_utc("not-a-date") == "not-a-date"
        assert "Unparseable CDR date" in caplog.text


class TestFetchCalls:
    @pytest.mark.asyncio
    async def test_maps_incoming_and_outgoing(self):
        repo, _ = _repo(
            incoming=[_entry(uniqueid="in1")],
            outgoing=[_entry(uniqueid="out1", destination="5550000000")],
        )
        calls = await repo.fetch_calls(
            date_from="2026-03-04", date_to="2026-03-04", did=None
        )
        assert {c.id for c in calls} == {"in1", "out1"}

        inc = next(c for c in calls if c.id == "in1")
        assert inc.direction == CallDirection.INCOMING
        # phone_number is the extracted number; the raw caller id is preserved.
        assert inc.phone_number == "5551234567"
        assert inc.caller_id == "JOHN SMITH 5551234567"
        assert inc.disposition == CallDisposition.ANSWERED
        assert inc.duration_display == "2m 34s"
        assert inc.date == "2026-03-04T14:32:00Z"  # normalized to UTC

        out = next(c for c in calls if c.id == "out1")
        assert out.direction == CallDirection.OUTGOING
        assert out.phone_number == "5550000000"

    @pytest.mark.asyncio
    async def test_incoming_caller_number_extracted_from_sip_format(self):
        # SIP caller id whose display name itself contains digits — the bracketed
        # number must win (naive digit-strip would concatenate both).
        repo, _ = _repo(
            incoming=[
                _entry(uniqueid="a", callerid='"WIRELESS CALLER" <3035550199>'),
                _entry(uniqueid="b", callerid='"+13035550199" <3035550199>'),
            ]
        )
        calls = await repo.fetch_calls(
            date_from="2026-03-04", date_to="2026-03-04", did=None
        )
        # Both formats normalize to the same number, so they group together.
        assert {c.phone_number for c in calls} == {"3035550199"}
        # The raw caller id is retained untouched.
        assert next(c for c in calls if c.id == "b").caller_id == (
            '"+13035550199" <3035550199>'
        )

    @pytest.mark.asyncio
    async def test_incoming_anonymous_caller_preserved(self):
        repo, _ = _repo(incoming=[_entry(uniqueid="anon", callerid="anonymous")])
        calls = await repo.fetch_calls(
            date_from="2026-03-04", date_to="2026-03-04", did=None
        )
        assert calls[0].phone_number == "anonymous"

    @pytest.mark.asyncio
    async def test_requests_timezone_zero(self):
        repo, client = _repo()
        await repo.fetch_calls(date_from="2026-03-04", date_to="2026-03-04", did=None)
        for call in client.get_cdr.call_args_list:
            assert call.kwargs["timezone"] == 0

    @pytest.mark.asyncio
    async def test_noanswer_maps_to_missed(self):
        repo, _ = _repo(incoming=[_entry(disposition="NOANSWER")])
        calls = await repo.fetch_calls(date_from="d", date_to="d", did=None)
        assert calls[0].disposition == CallDisposition.MISSED

    @pytest.mark.asyncio
    async def test_filters_incoming_by_did_and_scopes_outgoing_account(self):
        keep = _entry(uniqueid="keep", destination="3035550101")
        drop = _entry(uniqueid="drop", destination="9999999999")
        repo, client = _repo(incoming=[keep, drop], outgoing=[])
        with patch(
            "app.repositories.voipms.cdr.resolve_did_to_sub_account",
            AsyncMock(return_value="100000_SUB"),
        ):
            calls = await repo.fetch_calls(date_from="d", date_to="d", did="3035550101")
        assert {c.id for c in calls} == {"keep"}
        # outgoing fetch scoped to the resolved sub-account
        assert client.get_cdr.call_args_list[1].kwargs["account"] == "100000_SUB"

    @pytest.mark.asyncio
    async def test_the_recorded_line_scopes_outgoing_without_reading_routing(self):
        # With the caller list on the number routes to voicemail or busy and
        # names no line; the one setup recorded is used as it is.
        repo, client = _repo(incoming=[], outgoing=[])
        resolve = AsyncMock(return_value=None)
        with patch("app.repositories.voipms.cdr.resolve_did_to_sub_account", resolve):
            await repo.fetch_calls(
                date_from="d", date_to="d", did="3035550101", line="100000_kitchen"
            )
        resolve.assert_not_awaited()
        assert client.get_cdr.call_args_list[1].kwargs["account"] == "100000_kitchen"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "exc,kind",
        [
            (httpx.ReadTimeout("t"), "timeout"),
            (VoipMsError(status="api_error"), "upstream"),
            (httpx.ConnectError("c"), "unreachable"),
        ],
    )
    async def test_provider_errors_become_call_lookup_error(self, exc, kind):
        client = AsyncMock(spec=VoipMsClient)
        client.get_cdr = AsyncMock(side_effect=exc)
        with pytest.raises(CallLookupError) as ei:
            await VoipMsCdrRepository(VoipMsAccess(client)).fetch_calls(
                date_from="d", date_to="d", did=None
            )
        assert ei.value.kind == kind

    @pytest.mark.asyncio
    async def test_unexpected_error_propagates(self):
        client = AsyncMock(spec=VoipMsClient)
        client.get_cdr = AsyncMock(side_effect=ValueError("boom"))
        with pytest.raises(ValueError):
            await VoipMsCdrRepository(VoipMsAccess(client)).fetch_calls(
                date_from="d", date_to="d", did=None
            )

    @pytest.mark.asyncio
    async def test_close_delegates_to_client(self):
        client = AsyncMock(spec=VoipMsClient)
        await VoipMsCdrRepository(VoipMsAccess(client)).close()
        client.close.assert_awaited_once()


class TestContractEnforcement:
    def test_voipms_repo_is_a_cdr_repository(self):
        assert issubclass(VoipMsCdrRepository, CdrRepository)

    def test_incomplete_implementation_cannot_be_instantiated(self):
        # The ABC enforces the contract at runtime: a provider repository that
        # forgets a method can't be constructed at all.
        class BrokenCdrRepository(CdrRepository):
            async def fetch_calls(self, *, date_from, date_to, did):
                return []

            # close() intentionally not implemented

        with pytest.raises(TypeError, match="abstract"):
            BrokenCdrRepository()


# --- routing narrative (call_logs) ---

_HEADER = "Call logs for UniqueID: 1700000000\nDoing a CNAM lookup\n"
_IN_HOURS = (
    "Routing to Time condition: HBwd_3035550142\n"
    "Time condition criteria matched\n"
    "Time condition matched\n"
)
_TO_PHONE = "Routing to sub-account: 100000_rotary\n"
_UNREACHABLE = (
    "Status is 'Channel not available'\n"
    "Failover due to 'Unreachable' status\n"
    "Failover to Voicemail 1\n"
    "Routing to voicemail: 1\n"
)
_AFTER_HOURS = (
    "Routing to Time condition: HBwd_3035550142\n"
    "Time condition criteria did not match\n"
    "Time condition did not match\n"
    "Routing to Time condition: HBwe_3035550142\n"
    "Time condition criteria did not match\n"
    "Time condition did not match\n"
)


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        (_HEADER + _IN_HOURS + _TO_PHONE + "Status is 'Answered'", (True, False, None)),
        # Offered to the phone and failed over as "Unreachable": logged this
        # way for a call that rang too, so no reason is given.
        (
            _HEADER + _IN_HOURS + _TO_PHONE + _UNREACHABLE + "Normal hangup",
            (False, True, None),
        ),
        (
            _HEADER + _AFTER_HOURS + "Routing to voicemail: 1\nNormal hangup",
            (False, True, CallReason.AFTER_HOURS),
        ),
        # After hours with a busy signal instead of voicemail.
        (
            _HEADER + _AFTER_HOURS + "Normal hangup",
            (False, False, CallReason.AFTER_HOURS),
        ),
        # Weekday hours missed, weekend hours matched: it rang.
        (
            _HEADER
            + "Routing to Time condition: HBwd_3035550142\n"
            + "Time condition did not match\n"
            + "Routing to Time condition: HBwe_3035550142\n"
            + "Time condition matched\n"
            + _TO_PHONE
            + "Status is 'Answered'",
            (True, False, None),
        ),
        # Hours someone set at the provider, not this app's: not "after hours".
        (
            _HEADER
            + "Routing to Time condition: Holidays\n"
            + "Time condition did not match\n"
            + "Routing to voicemail: 1\nNormal hangup",
            (False, True, None),
        ),
        # It rang and nobody picked up: voicemail, with no reason to give.
        (
            _HEADER
            + _IN_HOURS
            + _TO_PHONE
            + "Status is 'No Answer'\n"
            + "Failover due to 'No Answer' status\n"
            + "Failover to Voicemail #\nNormal hangup",
            (False, True, None),
        ),
        # Straight to voicemail, no contact matched, no hours consulted: the
        # caller is not on the list (inferred format; see _read_routing).
        (
            _HEADER + "Routing to voicemail: 1\nNormal hangup",
            (False, True, CallReason.NOT_ON_LIST),
        ),
        # A listed caller sent to voicemail some other way: no guess.
        (
            _HEADER
            + "Caller ID custom filtering applied for: 3035550100\n"
            + "Routing to voicemail: 1\nNormal hangup",
            (False, True, None),
        ),
        ("Call logs for UniqueID: 1700000000\nLog file is empty", (False, False, None)),
        ("something this code has never seen", (False, False, None)),
    ],
)
def test_read_routing(log, expected):
    assert _read_routing(log) == expected


def _bare_repo() -> VoipMsCdrRepository:
    return VoipMsCdrRepository.__new__(VoipMsCdrRepository)


def test_a_caller_who_hung_up_before_voicemail_was_not_sent_to_it():
    # Rang, the caller hung up, and the log still routes to voicemail.
    record = _bare_repo()._to_record(
        _entry(
            disposition="NO ANSWER",
            seconds=0,
            call_logs=_HEADER + _IN_HOURS + _TO_PHONE + _UNREACHABLE,
        ),
        CallDirection.INCOMING,
    )
    assert record.disposition == CallDisposition.MISSED
    assert record.sent_to_voicemail is False
    assert record.reason is None


def test_a_caller_gone_before_voicemail_keeps_the_reason():
    record = _bare_repo()._to_record(
        _entry(
            disposition="NO ANSWER",
            seconds=0,
            call_logs=_HEADER + _AFTER_HOURS + "Routing to voicemail: 1\n",
        ),
        CallDirection.INCOMING,
    )
    assert record.sent_to_voicemail is False
    assert record.reason == CallReason.AFTER_HOURS


def test_a_call_voicemail_answered_counts_as_missed():
    record = _bare_repo()._to_record(
        _entry(
            disposition="ANSWERED",
            seconds=31,
            call_logs=_HEADER + _TO_PHONE + _UNREACHABLE + "Normal hangup",
        ),
        CallDirection.INCOMING,
    )
    assert record.disposition == CallDisposition.MISSED
    assert record.sent_to_voicemail is True


def test_a_call_someone_picked_up_stays_answered():
    record = _bare_repo()._to_record(
        _entry(call_logs=_HEADER + _TO_PHONE + "Status is 'Answered'"),
        CallDirection.INCOMING,
    )
    assert record.disposition == CallDisposition.ANSWERED
    assert (record.sent_to_voicemail, record.reason) == (False, None)


def test_record_without_a_narrative_is_unchanged():
    record = _bare_repo()._to_record(_entry(), CallDirection.INCOMING)
    assert record.disposition == CallDisposition.ANSWERED
    assert (record.sent_to_voicemail, record.reason) == (False, None)


def test_outgoing_calls_ignore_the_narrative():
    record = _bare_repo()._to_record(
        _entry(call_logs=_HEADER + _AFTER_HOURS + "Routing to voicemail: 1"),
        CallDirection.OUTGOING,
    )
    assert (record.sent_to_voicemail, record.reason) == (False, None)


@pytest.mark.parametrize("narrative", [None, [], {"lines": []}, 7])
def test_a_missing_or_malformed_narrative_reads_as_empty(narrative):
    """One odd record must not fail the whole call log."""
    entry = VoipMsCDREntry(
        date="2026-12-01 10:00:00",
        callerid="3035550100",
        destination="3035550142",
        description="Inbound DID",
        account="100000_kitchen",
        disposition="ANSWERED",
        duration="00:00:10",
        seconds=10,
        rate="0.01",
        total="0.01",
        uniqueid="1700000000",
        call_logs=narrative,
    )
    assert entry.call_logs == ""
