from app.models.cdr import (
    CallDirection,
    CallDisposition,
    CallRecord,
    VoipMsCDREntry,
    VoipMsCDRResponse,
)
from app.repositories.cdr import CDRRepository, format_duration


def _make_entry(**overrides) -> VoipMsCDREntry:
    defaults = {
        "date": "2026-03-04 14:32:00",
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


class TestFormatDuration:
    def test_zero_seconds(self):
        assert format_duration(0) == "0s"

    def test_under_minute(self):
        assert format_duration(45) == "45s"

    def test_minutes_and_seconds(self):
        assert format_duration(154) == "2m 34s"

    def test_hours_and_minutes(self):
        assert format_duration(4980) == "1h 23m"

    def test_exact_minute(self):
        assert format_duration(60) == "1m 0s"

    def test_exact_hour(self):
        assert format_duration(3600) == "1h 0m"

    def test_negative_treated_as_zero(self):
        assert format_duration(-5) == "0s"


class TestCDRRepositoryToDomain:
    def test_maps_incoming_entry(self):
        entry = _make_entry()
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        repo = CDRRepository()
        result = repo.to_domain(raw, CallDirection.INCOMING)

        assert len(result) == 1
        call = result[0]
        assert call.id == "abc123"
        assert call.direction == CallDirection.INCOMING
        assert call.phone_number == entry.callerid
        assert call.disposition == CallDisposition.ANSWERED
        assert call.duration_seconds == 154
        assert call.duration_display == "2m 34s"

    def test_date_winter_gmt_converted_to_utc(self):
        # getCDR is requested at timezone=0, which VoIP.ms returns as GMT/BST
        # (Europe/London). In winter London == UTC, so this is an identity shift.
        entry = _make_entry(date="2026-03-04 14:32:00")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        result = CDRRepository().to_domain(raw, CallDirection.INCOMING)
        assert result[0].date == "2026-03-04T14:32:00Z"

    def test_date_summer_bst_converted_to_utc(self):
        # In summer London is BST (UTC+1), so noon BST is 11:00 UTC. This is the
        # leg that fixes the "1h too recent" bug (verified live 2026-06-28).
        entry = _make_entry(date="2026-07-01 12:00:00")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        result = CDRRepository().to_domain(raw, CallDirection.INCOMING)
        assert result[0].date == "2026-07-01T11:00:00Z"

    def test_unparseable_date_passes_through_with_warning(self, caplog):
        entry = _make_entry(date="not-a-date")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        with caplog.at_level("WARNING", logger="app.repositories.cdr"):
            result = CDRRepository().to_domain(raw, CallDirection.INCOMING)
        assert result[0].date == "not-a-date"
        assert "Unparseable CDR date" in caplog.text

    def test_maps_outgoing_entry(self):
        entry = _make_entry()
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        repo = CDRRepository()
        result = repo.to_domain(raw, CallDirection.OUTGOING)

        call = result[0]
        assert call.direction == CallDirection.OUTGOING
        assert call.phone_number == entry.destination

    def test_disposition_noanswer_maps_to_missed(self):
        entry = _make_entry(disposition="NOANSWER")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        repo = CDRRepository()
        result = repo.to_domain(raw, CallDirection.INCOMING)
        assert result[0].disposition == CallDisposition.MISSED

    def test_disposition_busy(self):
        entry = _make_entry(disposition="BUSY")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        repo = CDRRepository()
        result = repo.to_domain(raw, CallDirection.INCOMING)
        assert result[0].disposition == CallDisposition.BUSY

    def test_unknown_disposition_defaults_to_failed_with_warning(self, caplog):
        entry = _make_entry(disposition="SOMETHING_NEW")
        raw = VoipMsCDRResponse(status="success", cdr=[entry])
        repo = CDRRepository()
        with caplog.at_level("WARNING", logger="app.repositories.cdr"):
            result = repo.to_domain(raw, CallDirection.INCOMING)
        assert result[0].disposition == CallDisposition.FAILED
        assert "Unknown CDR disposition 'SOMETHING_NEW'" in caplog.text

    def test_empty_cdr_list(self):
        raw = VoipMsCDRResponse(status="success", cdr=[])
        repo = CDRRepository()
        result = repo.to_domain(raw, CallDirection.INCOMING)
        assert result == []


class TestComputeStats:
    def _make_call(self, **overrides) -> CallRecord:
        defaults = {
            "id": "1",
            "date": "2026-03-04T14:00:00",
            "direction": CallDirection.INCOMING,
            "phone_number": "5551234567",
            "caller_id": "JOHN",
            "disposition": CallDisposition.ANSWERED,
            "duration_seconds": 60,
            "duration_display": "1m 0s",
        }
        defaults.update(overrides)
        return CallRecord(**defaults)

    def test_totals(self):
        calls = [
            self._make_call(id="1", direction=CallDirection.INCOMING),
            self._make_call(id="2", direction=CallDirection.OUTGOING),
            self._make_call(
                id="3",
                direction=CallDirection.INCOMING,
                disposition=CallDisposition.MISSED,
                duration_seconds=0,
            ),
        ]
        repo = CDRRepository()
        stats = repo.compute_stats(calls)

        assert stats.total_calls == 3
        assert stats.incoming_calls == 2
        assert stats.outgoing_calls == 1
        assert stats.missed_calls == 1
        assert stats.total_talk_seconds == 120
        assert stats.total_talk_display == "2m 0s"

    def test_top_callers_sorted_by_count(self):
        calls = [
            self._make_call(id="1", phone_number="111"),
            self._make_call(id="2", phone_number="222"),
            self._make_call(id="3", phone_number="222"),
            self._make_call(id="4", phone_number="222"),
            self._make_call(id="5", phone_number="111"),
        ]
        repo = CDRRepository()
        stats = repo.compute_stats(calls)

        assert stats.top_callers[0].phone_number == "222"
        assert stats.top_callers[0].call_count == 3
        assert stats.top_callers[1].phone_number == "111"
        assert stats.top_callers[1].call_count == 2

    def test_top_callers_limited_to_n(self):
        calls = [self._make_call(id=str(i), phone_number=str(i)) for i in range(10)]
        repo = CDRRepository()
        stats = repo.compute_stats(calls, top_n=3)
        assert len(stats.top_callers) == 3

    def test_empty_calls(self):
        repo = CDRRepository()
        stats = repo.compute_stats([])
        assert stats.total_calls == 0
        assert stats.top_callers == []
        assert stats.total_talk_display == "0s"
