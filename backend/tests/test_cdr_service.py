from unittest.mock import AsyncMock, patch

import pytest

from app.clients.voipms import VoipMsError
from app.models.cdr import (
    CallDisposition,
    VoipMsCDREntry,
    VoipMsCDRResponse,
)
from app.services.cdr import CDRService


def _make_cdr_response(entries: list[dict] | None = None) -> VoipMsCDRResponse:
    if entries is None:
        entries = []
    return VoipMsCDRResponse(
        status="success",
        cdr=[VoipMsCDREntry(**e) for e in entries],
    )


def _sample_entry(**overrides) -> dict:
    defaults = {
        "date": "2026-03-04 14:32:00",
        "callerid": "JOHN 5551234567",
        "destination": "5559876543",
        "description": "Main",
        "account": "100000_sub",
        "disposition": "ANSWERED",
        "duration": "00:01:00",
        "seconds": 60,
        "rate": "0.01",
        "total": "0.01",
        "uniqueid": "u1",
    }
    defaults.update(overrides)
    return defaults


@pytest.mark.asyncio
async def test_merges_incoming_and_outgoing():
    incoming = _make_cdr_response(
        [_sample_entry(uniqueid="in1", date="2026-03-04 15:00:00")]
    )
    outgoing = _make_cdr_response(
        [_sample_entry(uniqueid="out1", date="2026-03-04 16:00:00")]
    )

    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(side_effect=[incoming, outgoing])

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        result = await service.get_call_log(
            date_from="2026-03-04", date_to="2026-03-04", timezone=0
        )

    assert result.total == 2
    # Sorted descending by date — outgoing (16:00) first
    assert result.calls[0].id == "out1"
    assert result.calls[1].id == "in1"


@pytest.mark.asyncio
async def test_disposition_filter_applies_to_calls_not_stats():
    answered = _sample_entry(uniqueid="a1", disposition="ANSWERED")
    missed = _sample_entry(uniqueid="m1", disposition="NOANSWER", seconds=0)

    incoming = _make_cdr_response([answered, missed])
    outgoing = _make_cdr_response([])

    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(side_effect=[incoming, outgoing])

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        result = await service.get_call_log(
            date_from="2026-03-04",
            date_to="2026-03-04",
            timezone=0,
            disposition_filter=CallDisposition.MISSED,
        )

    # Only missed calls in the list
    assert result.total == 1
    assert result.calls[0].disposition == CallDisposition.MISSED
    # Stats reflect ALL calls (unfiltered)
    assert result.stats.total_calls == 2


@pytest.mark.asyncio
async def test_defaults_date_range_when_not_specified():
    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(return_value=_make_cdr_response([]))

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        await service.get_call_log()

    # Should have been called twice (incoming + outgoing)
    assert service._client.get_cdr.call_count == 2
    # Both calls should have date params set (not None)
    for call in service._client.get_cdr.call_args_list:
        assert call.kwargs["date_from"] is not None
        assert call.kwargs["date_to"] is not None


@pytest.mark.asyncio
async def test_voipms_error_propagates():
    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(
            side_effect=VoipMsError(status="api_limit_exceeded")
        )

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        with pytest.raises(VoipMsError):
            await service.get_call_log(date_from="2026-03-04", date_to="2026-03-04")


@pytest.mark.asyncio
async def test_no_cdr_returns_empty_response():
    empty = _make_cdr_response([])
    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(return_value=empty)

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        result = await service.get_call_log(
            date_from="2026-03-04", date_to="2026-03-04"
        )

    assert result.total == 0
    assert result.calls == []
    assert result.stats.total_calls == 0


@pytest.mark.asyncio
async def test_both_calls_fail_raises_first_error():
    with patch.object(CDRService, "__init__", lambda self: None):
        service = CDRService()
        service._client = AsyncMock()
        service._client.get_cdr = AsyncMock(side_effect=VoipMsError(status="api_error"))

        from app.repositories.cdr import CDRRepository

        service._repo = CDRRepository()

        with pytest.raises(VoipMsError, match="api_error"):
            await service.get_call_log(date_from="2026-03-04", date_to="2026-03-04")
