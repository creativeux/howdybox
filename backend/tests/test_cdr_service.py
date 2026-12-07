from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.models.cdr import CallDirection, CallDisposition, CallReason, CallRecord
from app.repositories.protocols import CdrRepository
from app.services.cdr import CDRService, compute_stats


def _call(**overrides) -> CallRecord:
    defaults = {
        "id": "1",
        "date": "2026-03-04T14:00:00Z",
        "direction": CallDirection.INCOMING,
        "phone_number": "5551234567",
        "caller_id": "JOHN",
        "disposition": CallDisposition.ANSWERED,
        "duration_seconds": 60,
        "duration_display": "1m 0s",
    }
    defaults.update(overrides)
    return CallRecord(**defaults)


class FakeCdrRepository(CdrRepository):
    """In-memory CdrRepository — lets the service be tested with zero provider
    knowledge."""

    def __init__(self, calls: list[CallRecord]) -> None:
        self.calls = calls
        self.closed = False
        self.fetch_kwargs: dict[str, str | None] = {}

    async def fetch_calls(
        self, *, date_from, date_to, did, line=None
    ) -> list[CallRecord]:
        self.fetch_kwargs = {
            "date_from": date_from,
            "date_to": date_to,
            "did": did,
            "line": line,
        }
        return list(self.calls)

    async def close(self) -> None:
        self.closed = True


class TestGetCallLog:
    @pytest.mark.asyncio
    async def test_sorts_descending_by_date(self):
        repo = FakeCdrRepository(
            [
                _call(id="early", date="2026-03-04T10:00:00Z"),
                _call(id="late", date="2026-03-04T12:00:00Z"),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="2026-03-04", date_to="2026-03-04"
        )
        assert [c.id for c in resp.calls] == ["late", "early"]

    @pytest.mark.asyncio
    async def test_defaults_date_range_when_missing(self):
        repo = FakeCdrRepository([])
        await CDRService(repo).get_call_log()
        assert repo.fetch_kwargs["date_from"] is not None
        assert repo.fetch_kwargs["date_to"] is not None

    @pytest.mark.asyncio
    async def test_passes_did_through(self):
        repo = FakeCdrRepository([])
        await CDRService(repo).get_call_log(
            date_from="d", date_to="d", did="3035550101"
        )
        assert repo.fetch_kwargs["did"] == "3035550101"

    @pytest.mark.asyncio
    async def test_passes_the_line_through(self):
        repo = FakeCdrRepository([])
        await CDRService(repo).get_call_log(
            date_from="d", date_to="d", did="3035550101", line="100000_kitchen"
        )
        assert repo.fetch_kwargs["line"] == "100000_kitchen"

    @pytest.mark.asyncio
    async def test_reason_filter_keeps_only_calls_with_that_reason(self):
        repo = FakeCdrRepository(
            [
                _call(id="a", disposition=CallDisposition.ANSWERED),
                _call(
                    id="n",
                    disposition=CallDisposition.MISSED,
                    reason=CallReason.NOT_ON_LIST,
                ),
                _call(
                    id="h",
                    disposition=CallDisposition.MISSED,
                    reason=CallReason.AFTER_HOURS,
                ),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="d",
            date_to="d",
            did="3035550101",
            reason_filter=CallReason.NOT_ON_LIST,
            caller_list_enforced=True,
        )
        assert [c.id for c in resp.calls] == ["n"]
        assert resp.stats.total_calls == 3

    @staticmethod
    def _straight_to_voicemail() -> FakeCdrRepository:
        return FakeCdrRepository(
            [
                _call(
                    id="stranger",
                    phone_number="7205550199",
                    disposition=CallDisposition.MISSED,
                    sent_to_voicemail=True,
                    reason=CallReason.NOT_ON_LIST,
                ),
                _call(
                    id="grandma",
                    phone_number="3035550123",
                    disposition=CallDisposition.MISSED,
                    sent_to_voicemail=True,
                    reason=CallReason.NOT_ON_LIST,
                ),
            ]
        )

    @pytest.mark.asyncio
    async def test_not_on_list_is_kept_only_for_callers_off_an_enforced_list(self):
        resp = await CDRService(self._straight_to_voicemail()).get_call_log(
            date_from="d",
            date_to="d",
            did="3035550101",
            contact_names={"3035550123": "Grandma"},
            caller_list_enforced=True,
        )
        by_id = {c.id: c for c in resp.calls}
        assert by_id["stranger"].reason == CallReason.NOT_ON_LIST
        # A listed caller who still reached voicemail was not kept out by
        # the list (her filter may be missing at the provider): no reason.
        assert by_id["grandma"].reason is None
        assert by_id["grandma"].sent_to_voicemail is True

    @pytest.mark.asyncio
    async def test_not_on_list_is_dropped_when_the_list_is_not_enforced(self):
        resp = await CDRService(self._straight_to_voicemail()).get_call_log(
            date_from="d",
            date_to="d",
            did="3035550101",
            contact_names={"3035550123": "Grandma"},
            reason_filter=CallReason.NOT_ON_LIST,
        )
        # Cleared before the reason filter, so nothing matches it.
        assert resp.calls == []

        everything = await CDRService(self._straight_to_voicemail()).get_call_log(
            date_from="d", date_to="d", did="3035550101"
        )
        assert [c.reason for c in everything.calls] == [None, None]
        assert all(c.sent_to_voicemail for c in everything.calls)

    @pytest.mark.asyncio
    async def test_not_on_list_is_never_given_without_a_phone(self):
        resp = await CDRService(self._straight_to_voicemail()).get_call_log(
            date_from="d", date_to="d", caller_list_enforced=True
        )
        assert [c.reason for c in resp.calls] == [None, None]

    @pytest.mark.asyncio
    async def test_other_reasons_do_not_depend_on_the_list(self):
        repo = FakeCdrRepository(
            [_call(disposition=CallDisposition.MISSED, reason=CallReason.AFTER_HOURS)]
        )
        resp = await CDRService(repo).get_call_log(date_from="d", date_to="d")
        assert resp.calls[0].reason == CallReason.AFTER_HOURS

    @pytest.mark.asyncio
    async def test_disposition_filter_applies_to_calls_not_stats(self):
        repo = FakeCdrRepository(
            [
                _call(id="a", disposition=CallDisposition.ANSWERED),
                _call(id="m", disposition=CallDisposition.MISSED, duration_seconds=0),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="d", date_to="d", disposition_filter=CallDisposition.MISSED
        )
        # Only missed calls in the list...
        assert resp.total == 1
        assert resp.calls[0].disposition == CallDisposition.MISSED
        # ...but stats reflect ALL calls (unfiltered).
        assert resp.stats.total_calls == 2

    @pytest.mark.asyncio
    async def test_close_delegates_to_repo(self):
        repo = FakeCdrRepository([])
        svc = CDRService(repo)
        await svc.close()
        assert repo.closed is True

    @pytest.mark.asyncio
    async def test_annotates_contact_name_when_number_matches(self):
        repo = FakeCdrRepository(
            [
                _call(id="known", phone_number="5559876543"),
                _call(id="unknown", phone_number="5550000000"),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="d", date_to="d", contact_names={"5559876543": "Grandma"}
        )
        by_id = {c.id: c for c in resp.calls}
        assert by_id["known"].contact_name == "Grandma"
        assert by_id["unknown"].contact_name is None

    @pytest.mark.asyncio
    async def test_matches_across_number_formats(self):
        # Incoming caller-id carries a name prefix + 11 digits; the contact map
        # is keyed on the 10-digit significant number.
        repo = FakeCdrRepository([_call(id="c", phone_number="JOHN SMITH 15559876543")])
        resp = await CDRService(repo).get_call_log(
            date_from="d", date_to="d", contact_names={"5559876543": "Grandma"}
        )
        assert resp.calls[0].contact_name == "Grandma"

    @pytest.mark.asyncio
    async def test_no_contact_names_leaves_names_none(self):
        repo = FakeCdrRepository([_call(id="c", phone_number="5559876543")])
        resp = await CDRService(repo).get_call_log(date_from="d", date_to="d")
        assert resp.calls[0].contact_name is None


class TestLocalDays:
    """Dates mean days in the caller's timezone when one is given."""

    @pytest.mark.asyncio
    async def test_a_single_denver_day_is_midnight_to_midnight_there(self):
        # Denver is UTC-7 in December: Dec 1 runs 07:00Z Dec 1 to 07:00Z Dec 2.
        repo = FakeCdrRepository(
            [
                _call(id="evening-before", date="2026-12-01T00:30:00Z"),
                _call(id="just-before", date="2026-12-01T06:59:59Z"),
                _call(id="first", date="2026-12-01T07:00:00Z"),
                _call(id="late-evening", date="2026-12-02T06:59:59Z"),
                _call(id="next-day", date="2026-12-02T07:00:00Z"),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="2026-12-01",
            date_to="2026-12-01",
            timezone="America/Denver",
        )
        assert [c.id for c in resp.calls] == ["late-evening", "first"]
        assert resp.total == 2
        assert resp.stats.total_calls == 2

    @pytest.mark.asyncio
    async def test_asks_the_provider_for_a_day_more_on_each_side(self):
        repo = FakeCdrRepository([])
        await CDRService(repo).get_call_log(
            date_from="2026-12-01",
            date_to="2026-12-03",
            timezone="America/Denver",
        )
        assert repo.fetch_kwargs["date_from"] == "2026-11-30"
        assert repo.fetch_kwargs["date_to"] == "2026-12-04"

    @pytest.mark.asyncio
    async def test_a_zone_ahead_of_utc_keeps_its_own_day(self):
        # Auckland is UTC+13 in December: Dec 1 starts at 11:00Z on Nov 30.
        repo = FakeCdrRepository(
            [
                _call(id="before", date="2026-11-30T10:59:00Z"),
                _call(id="morning", date="2026-11-30T11:00:00Z"),
                _call(id="after", date="2026-12-01T11:00:00Z"),
            ]
        )
        resp = await CDRService(repo).get_call_log(
            date_from="2026-12-01",
            date_to="2026-12-01",
            timezone="Pacific/Auckland",
        )
        assert [c.id for c in resp.calls] == ["morning"]

    @pytest.mark.asyncio
    async def test_keeps_a_call_whose_date_cannot_be_read(self):
        repo = FakeCdrRepository([_call(id="odd", date="not a date")])
        resp = await CDRService(repo).get_call_log(
            date_from="2026-12-01",
            date_to="2026-12-01",
            timezone="America/Denver",
        )
        assert [c.id for c in resp.calls] == ["odd"]

    @pytest.mark.asyncio
    async def test_the_default_window_ends_today_in_the_zone(self):
        today = datetime.now(ZoneInfo("Pacific/Auckland")).date()
        repo = FakeCdrRepository([])
        await CDRService(repo).get_call_log(timezone="Pacific/Auckland")
        assert repo.fetch_kwargs["date_to"] == (today + timedelta(days=1)).isoformat()
        assert repo.fetch_kwargs["date_from"] == (today - timedelta(days=8)).isoformat()

    @pytest.mark.asyncio
    async def test_without_a_timezone_the_dates_pass_through_unchanged(self):
        repo = FakeCdrRepository(
            [_call(id="kept", date="2026-12-05T12:00:00Z")]  # outside the dates
        )
        resp = await CDRService(repo).get_call_log(
            date_from="2026-12-01", date_to="2026-12-01"
        )
        assert repo.fetch_kwargs["date_from"] == "2026-12-01"
        assert repo.fetch_kwargs["date_to"] == "2026-12-01"
        assert [c.id for c in resp.calls] == ["kept"]


class TestComputeStats:
    def test_talk_time_counts_answered_calls_only(self):
        calls = [
            _call(id="1", duration_seconds=90),
            # Voicemail picked up: the carrier reports seconds, nobody talked.
            _call(id="2", disposition=CallDisposition.MISSED, duration_seconds=45),
            _call(id="3", disposition=CallDisposition.BUSY, duration_seconds=3),
            _call(id="4", disposition=CallDisposition.FAILED, duration_seconds=2),
        ]
        stats = compute_stats(calls)
        assert stats.total_talk_seconds == 90
        assert stats.total_talk_display == "1m 30s"
        assert stats.missed_calls == 1
        assert stats.total_calls == 4

    def test_totals(self):
        calls = [
            _call(id="1", direction=CallDirection.INCOMING),
            _call(id="2", direction=CallDirection.OUTGOING),
            _call(
                id="3",
                direction=CallDirection.INCOMING,
                disposition=CallDisposition.MISSED,
                duration_seconds=0,
            ),
        ]
        stats = compute_stats(calls)
        assert stats.total_calls == 3
        assert stats.incoming_calls == 2
        assert stats.outgoing_calls == 1
        assert stats.missed_calls == 1
        assert stats.total_talk_seconds == 120
        assert stats.total_talk_display == "2m 0s"

    def test_top_callers_sorted_by_count(self):
        calls = [
            _call(id="1", phone_number="111"),
            _call(id="2", phone_number="222"),
            _call(id="3", phone_number="222"),
            _call(id="4", phone_number="222"),
            _call(id="5", phone_number="111"),
        ]
        stats = compute_stats(calls)
        assert stats.top_callers[0].phone_number == "222"
        assert stats.top_callers[0].call_count == 3
        assert stats.top_callers[1].phone_number == "111"
        assert stats.top_callers[1].call_count == 2

    def test_top_callers_limited_to_n(self):
        calls = [_call(id=str(i), phone_number=str(i)) for i in range(10)]
        stats = compute_stats(calls, top_n=3)
        assert len(stats.top_callers) == 3

    def test_empty_calls(self):
        stats = compute_stats([])
        assert stats.total_calls == 0
        assert stats.top_callers == []
        assert stats.total_talk_display == "0s"

    def test_top_callers_annotated_with_contact_name(self):
        calls = [
            _call(id="1", phone_number="5559876543"),
            _call(id="2", phone_number="5559876543"),
            _call(id="3", phone_number="5550000000"),
        ]
        stats = compute_stats(calls, contact_names={"5559876543": "Grandma"})
        top = {c.phone_number: c for c in stats.top_callers}
        assert top["5559876543"].contact_name == "Grandma"
        assert top["5550000000"].contact_name is None
