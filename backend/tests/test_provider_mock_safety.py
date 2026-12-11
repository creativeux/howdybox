"""PROVIDER_MOCK: a backend only ever talks to a provider mock on this
machine or its compose network (spec §3, §10.4)."""

import logging

import httpx
import pytest

from app.clients import voipms_transport
from app.clients.voipms import VoipMsClient
from app.clients.voipms_transport import (
    BASE_URL,
    ApiOriginRefusedError,
    api_url,
    reset_api_origin,
    set_api_origin,
)
from app.config import settings
from app.local_origin import host_of, is_local_mock_origin
from app.main import create_app
from app.providers.base import ProviderConfigurationError
from app.providers.registry import (
    PROVIDERS,
    configure_provider_mock,
)
from app.providers.registry import (
    ProviderConfigurationError as ReExported,
)

ALLOWED = [
    "http://localhost:8100",
    "http://localhost",
    "https://localhost:8100/",
    "http://127.0.0.1:8100",
    "http://[::1]:8100",
    "http://mock.localhost:8100",
    "http://voipms-mock:8100",
    "http://VOIPMS-MOCK:8100",
]

REFUSED = [
    "https://voip.ms",  # the real thing
    "http://mock.example.com:8100",  # dotted name
    "http://10.0.0.5:8100",  # a private address is still not this machine
    "http://8.8.8.8",
    "http://[2001:db8::1]:8100",
    "http://2130706433",  # 127.0.0.1 as an integer
    "http://134744072",  # 8.8.8.8 as an integer
    "http://0x7f000001",
    "http://user:pw@localhost:8100",  # credentials
    "http://localhost:8100/api",  # a path
    "http://localhost:8100?x=1",  # a query
    "http://localhost:8100?",
    "http://localhost:8100#frag",
    "ftp://localhost:8100",
    "localhost:8100",
    "http://localhost:notaport",
    "http://",
    "",
    "http://-bad-:8100",
    "http://localhost.:8100",
]


@pytest.mark.parametrize("url", ALLOWED)
def test_local_origins_are_allowed(url: str) -> None:
    assert is_local_mock_origin(url)


@pytest.mark.parametrize("url", REFUSED)
def test_other_origins_are_refused(url: str) -> None:
    assert not is_local_mock_origin(url)


def test_host_of_names_only_the_host() -> None:
    assert host_of("http://voipms-mock:8100") == "voipms-mock"


# --- the transport -----------------------------------------------------------


def test_calls_go_to_voipms_by_default() -> None:
    assert api_url() == BASE_URL


def test_a_set_origin_serves_the_real_path() -> None:
    set_api_origin("http://voipms-mock:8100/")
    assert api_url() == "http://voipms-mock:8100/api/v1/rest.php"
    reset_api_origin()
    assert api_url() == BASE_URL


@pytest.mark.parametrize("url", REFUSED)
def test_set_api_origin_refuses_non_local(url: str) -> None:
    with pytest.raises(ApiOriginRefusedError):
        set_api_origin(url)
    assert api_url() == BASE_URL


def test_a_replaced_base_url_still_controls_the_default(monkeypatch) -> None:
    """The managed-service repository's test guard replaces ``BASE_URL``."""
    monkeypatch.setattr(voipms_transport, "BASE_URL", "http://blocked.invalid")
    assert api_url() == "http://blocked.invalid"


async def test_every_call_checks_the_origin_again() -> None:
    """State changed after start-up cannot send real credentials anywhere:
    the call is refused before anything is sent."""
    sent: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"status": "success"})

    client = VoipMsClient(
        "operator@example.com", "secret-pw", http_transport=httpx.MockTransport(record)
    )
    set_api_origin("http://localhost:8100")
    voipms_transport._api_origin = "https://attacker.example.com"
    with pytest.raises(ApiOriginRefusedError) as raised:
        await client.get_balance()
    assert sent == []
    assert "secret-pw" not in str(raised.value)
    assert "attacker" not in str(raised.value)
    await client.close()


async def test_calls_reach_the_mock_origin() -> None:
    seen: list[str] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.url.scheme}://{request.url.host}{request.url.path}")
        return httpx.Response(
            200, json={"status": "success", "balance": {"current_balance": "1"}}
        )

    client = VoipMsClient(
        "operator@example.com", "pw", http_transport=httpx.MockTransport(record)
    )
    set_api_origin("http://voipms-mock:8100")
    await client.get_balance()
    await client.close()
    assert seen == ["http://voipms-mock/api/v1/rest.php"]


async def test_ping_asks_the_transport_where_to_go(monkeypatch) -> None:
    heads: list[str] = []

    class Recording(httpx.AsyncClient):
        async def head(self, url, **kwargs):  # type: ignore[override]
            heads.append(str(url))
            return httpx.Response(200, request=httpx.Request("HEAD", url))

    from app.repositories.voipms import adapter as adapter_module

    monkeypatch.setattr(adapter_module.httpx, "AsyncClient", Recording)
    set_api_origin("http://localhost:8100")
    assert await PROVIDERS["voipms"].ping() is True
    assert heads == ["http://localhost:8100/api/v1/rest.php"]


# --- start-up ----------------------------------------------------------------


def test_the_error_class_is_re_exported() -> None:
    assert ReExported is ProviderConfigurationError


def test_unset_changes_nothing() -> None:
    configure_provider_mock(None, "https://anything.example.com")
    configure_provider_mock("", None)
    assert api_url() == BASE_URL


def test_unknown_slug_fails() -> None:
    with pytest.raises(ProviderConfigurationError, match="PROVIDER_MOCK='nope'"):
        configure_provider_mock("nope", None)


@pytest.mark.parametrize("url", REFUSED[:6])
def test_a_non_local_url_fails_start_up(url: str) -> None:
    with pytest.raises(ProviderConfigurationError, match="local address"):
        configure_provider_mock("voipms", url)
    assert api_url() == BASE_URL


def test_the_url_defaults_to_localhost(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="app.providers.registry"):
        configure_provider_mock("voipms", None)
    assert api_url() == "http://localhost:8100/api/v1/rest.php"
    assert "provider=voipms host=localhost" in caplog.text


def test_an_adapter_without_a_mock_fails() -> None:
    from app.providers.base import ProviderAdapter

    adapter = PROVIDERS["voipms"]
    with pytest.raises(ProviderConfigurationError, match="has no local mock"):
        ProviderAdapter.use_local_mock(adapter, "http://localhost:8100")


def test_create_app_wires_it_even_when_testing(monkeypatch) -> None:
    monkeypatch.setattr(settings, "testing", True)  # not skipped for tests
    monkeypatch.setattr(settings, "provider_mock", "voipms")
    monkeypatch.setattr(settings, "provider_mock_url", "http://voipms-mock:8100")
    create_app()
    assert api_url() == "http://voipms-mock:8100/api/v1/rest.php"


def test_create_app_refuses_a_non_local_mock(monkeypatch) -> None:
    monkeypatch.setattr(settings, "testing", True)
    monkeypatch.setattr(settings, "provider_mock", "voipms")
    monkeypatch.setattr(settings, "provider_mock_url", "https://voip.ms")
    with pytest.raises(ProviderConfigurationError):
        create_app()
