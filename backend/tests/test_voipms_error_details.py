"""VoIP.ms response-shape tolerance and failure diagnostics (2026-11 staging).

- ``getSubAccounts`` returned ``max_expiry`` as a number.
- CDR rows came back with the disposition ``"NO ANSWER"``.
- A failed enable logged only "VoIP.ms API error", without saying which call
  failed or how; the API method and VoIP.ms status code are now logged.
"""

import logging
import uuid
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException

from app.clients.voipms import VoipMsError
from app.clients.voipms_transport import VoipMsTransport
from app.models.cdr import CallDisposition
from app.repositories.protocols import ProviderLookupError
from app.repositories.voipms.cdr import _map_disposition
from app.repositories.voipms.errors import describe_provider_error
from app.repositories.voipms.models.diagnostics import VoipMsSubAccountsResponse
from app.routers import parental_controls as pc_router


def test_sub_account_numeric_fields_are_coerced_to_str() -> None:
    resp = VoipMsSubAccountsResponse.model_validate(
        {
            "status": "success",
            "accounts": [{"account": "100000_home", "max_expiry": 3600, "id": 42}],
        }
    )
    assert resp.accounts[0].max_expiry == "3600"
    assert resp.accounts[0].id == "42"


@pytest.mark.parametrize("raw", ["NO ANSWER", "NOANSWER", "no_answer", "No-Answer"])
def test_no_answer_spellings_map_to_missed(raw: str) -> None:
    assert _map_disposition(raw) == CallDisposition.MISSED


async def test_transport_stamps_the_failing_method(monkeypatch) -> None:
    transport = VoipMsTransport("me@example.com", "hunter2-secret")

    async def _get(*args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            json={"status": "invalid_account"},
            request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
        )

    monkeypatch.setattr(transport._http, "get", _get)
    with pytest.raises(VoipMsError) as ei:
        await transport.call("setSubAccount", account="100000_home")
    assert ei.value.method == "setSubAccount"
    assert ei.value.status == "invalid_account"
    await transport.close()


def test_describe_walks_the_cause_chain_and_omits_messages() -> None:
    inner = VoipMsError("invalid_did", "DID 5551230001 is not valid hunter2")
    inner.method = "setCallerIDFiltering"
    try:
        try:
            raise inner
        except VoipMsError as exc:
            raise ProviderLookupError("upstream") from exc
    except ProviderLookupError as outer:
        detail = describe_provider_error(outer)
    assert detail == "setCallerIDFiltering: invalid_did"
    assert "hunter2" not in detail and "5551230001" not in detail


def test_describe_is_empty_without_a_provider_error() -> None:
    assert describe_provider_error(ValueError("nope")) == ""


async def test_router_logs_the_provider_detail(monkeypatch, caplog) -> None:
    provider = MagicMock()
    provider.close = AsyncMock()
    monkeypatch.setattr(pc_router, "get_provider", lambda *a, **k: provider)
    service = MagicMock()
    service.close = AsyncMock()
    monkeypatch.setattr(pc_router, "ParentalControlsService", lambda *a: service)

    caplog.set_level(logging.ERROR, logger="app.routers.parental_controls")
    with pytest.raises(HTTPException) as ei:
        async with pc_router.parental_controls_service(
            MagicMock(), uuid.uuid4(), "5551230001"
        ):
            raise ProviderLookupError("upstream", "setTimeCondition: invalid_routing")
    assert ei.value.status_code == 502
    assert "setTimeCondition: invalid_routing" in caplog.text


# --- Per-call reliability metrics (app.metrics.voipms) ---


def _transport_returning(monkeypatch, result) -> VoipMsTransport:
    transport = VoipMsTransport("me@example.com", "hunter2-secret")

    async def _get(*args: object, **kwargs: object) -> httpx.Response:
        if isinstance(result, Exception):
            raise result
        return httpx.Response(
            200,
            json=result,
            request=httpx.Request("GET", "https://voip.ms/api/v1/rest.php"),
        )

    monkeypatch.setattr(transport._http, "get", _get)
    return transport


@pytest.mark.parametrize(
    ("result", "outcome"),
    [
        ({"status": "success"}, "success"),
        ({"status": "invalid_did"}, "invalid_did"),
        (httpx.ReadTimeout("slow"), "indeterminate:timeout"),
        (httpx.ConnectError("refused"), "not_sent:ConnectError"),
    ],
)
async def test_every_call_logs_one_metrics_line(
    monkeypatch, caplog, result, outcome
) -> None:
    transport = _transport_returning(monkeypatch, result)
    caplog.set_level(logging.INFO, logger="app.metrics.voipms")
    try:
        await transport.call("getDIDsInfo", did="5551230001")
    except Exception:
        pass
    lines = [r.getMessage() for r in caplog.records if r.name == "app.metrics.voipms"]
    assert len(lines) == 1
    assert lines[0].startswith(f"voipms_call method=getDIDsInfo outcome={outcome} ")
    assert "duration_ms=" in lines[0]
    assert "5551230001" not in lines[0] and "hunter2" not in lines[0]
    await transport.close()


def test_stats_script_summarises_metrics_lines() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "voipms_api_stats.py"
    spec = importlib.util.spec_from_file_location("voipms_api_stats", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    prefix = "INFO app.metrics.voipms: voipms_call "
    out = mod.summarise(
        [
            prefix + "method=getBalance outcome=success duration_ms=200",
            prefix
            + "method=getBalance outcome=indeterminate:timeout duration_ms=30001",
            "unrelated line",
            prefix + "method=getDIDsInfo outcome=invalid_did duration_ms=150",
        ]
    )
    assert "ALL" in out and "getBalance" in out
    assert "indeterminate:timeout: 1" in out and "invalid_did: 1" in out
    assert mod.summarise(["nothing here"]) == "No voipms_call lines found."
