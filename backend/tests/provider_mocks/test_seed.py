"""``seed`` (spec §6.5): the real app, on an in-memory database, walked
through its own API against the mock on a real port. Nothing is written to
the database except by the app."""

import json
import stat
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.clients.voipms_transport import set_api_origin
from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.devtools.provider_mocks.__main__ import main
from app.devtools.provider_mocks.plugins import register_scenario_dir, reset_plugins
from app.devtools.provider_mocks.scenarios import AfterStep, AppSeed
from app.devtools.provider_mocks.seed import (
    DEV_USER_FILE,
    FULL_STEPS,
    HAS_HARDWARE_STEPS,
    SeedError,
    _after,
    check_local,
    seed,
    write_dev_user,
)
from app.devtools.provider_mocks.server import MockServer
from app.devtools.provider_mocks.testing import running_server
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK
from app.devtools.provider_mocks.voipms.world import VoipMsWorld
from app.main import app
from app.models import wizard as wizard_models


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Connecting the account stores the credentials encrypted (CI has no
    ENCRYPTION_KEY)."""
    from cryptography.fernet import Fernet

    from app import encryption
    from app.config import Settings

    monkeypatch.setattr(
        encryption,
        "settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    encryption._get_fernet.cache_clear()
    yield
    encryption._get_fernet.cache_clear()


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    """The app with real sign-up and cookies, on a fresh in-memory database."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)

    def session() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = session
    app.dependency_overrides.pop(get_current_user_id, None)
    app.dependency_overrides.pop(get_current_account_id, None)
    with TestClient(app, base_url="https://localhost") as client:
        yield client


@pytest.fixture
def mock_server(tmp_path: Path) -> MockServer:
    return MockServer(VOIPMS_MOCK, scenario="fresh-account", state_dir=tmp_path)


@pytest.fixture
def mock_api(mock_server: MockServer) -> Iterator[httpx.Client]:
    with running_server(mock_server) as origin:
        set_api_origin(origin)  # the app's VoIP.ms calls go to the mock
        with httpx.Client(base_url=origin, timeout=10) as client:
            yield client


def _world(server: MockServer) -> VoipMsWorld:
    assert isinstance(server.world, VoipMsWorld)
    return server.world


def _seed(name: str, app_client, mock_api, tmp_path: Path):
    return seed(
        VOIPMS_MOCK,
        name,
        app=app_client,
        mock_api=mock_api,
        state_dir=tmp_path / "state",
        app_url="http://localhost:8000",
    )


def test_the_wizard_steps_match_the_app() -> None:
    assert list(FULL_STEPS) == [s.value for s in wizard_models.FULL_STEPS]
    assert list(HAS_HARDWARE_STEPS) == [
        s.value for s in wizard_models.HAS_HARDWARE_STEPS
    ]


def test_the_walk_stops_where_asked() -> None:
    assert AppSeed(through="sub_account").steps() == [
        "welcome",
        "account_connection",
        "hardware_guide",
        "sub_account",
    ]
    assert "hardware_guide" not in AppSeed(path="has_hardware").steps()
    with pytest.raises(ValidationError, match="not a step on the has_hardware path"):
        AppSeed(path="has_hardware", through="hardware_guide")


def test_ready_phone_walks_the_whole_wizard_then_adds_calls(
    app_client, mock_api, mock_server: MockServer, tmp_path: Path
) -> None:
    result = _seed("account-with-ready-phone", app_client, mock_api, tmp_path)
    assert result.steps == list(FULL_STEPS)
    world = _world(mock_server)
    # One line and one number at the mock, made by the app.
    assert [s.account for s in world.sub_accounts] == [result.line]
    assert [d.did for d in world.dids] == [result.did]
    assert world.registration_of(str(result.line)).registered
    assert result.did in world.e911
    # A week of incoming calls and three outgoing, further back each time.
    incoming = sorted(
        (c for c in world.cdrs if c.direction == "incoming"), key=lambda c: c.at
    )
    assert len(incoming) == 7 and len(world.cdrs) == 10
    # Each event reads the clock as it lands: a day apart, give or take ms.
    gaps = {
        round((b.at - a.at).total_seconds())
        for a, b in zip(incoming, incoming[1:], strict=False)
    }
    assert gaps == {24 * 3600}
    assert all(c.account == result.line for c in world.cdrs)
    # The app sees the phone (the list Home and Controls choose from).
    dids = app_client.get("/api/v1/account/dids").json()
    assert [d["did"] for d in dids] == [result.did]


def test_unregistered_adapter_ends_with_the_line_offline(
    app_client, mock_api, mock_server: MockServer, tmp_path: Path
) -> None:
    result = _seed("unregistered-adapter", app_client, mock_api, tmp_path)
    assert result.after == 1
    assert not _world(mock_server).registration_of(str(result.line)).registered


def test_a_scenario_without_app_seed_makes_only_the_user(
    app_client, mock_api, mock_server: MockServer, tmp_path: Path
) -> None:
    result = _seed("low-balance", app_client, mock_api, tmp_path)
    assert result.steps == [] and result.line is None
    assert mock_server.scenario == "low-balance"
    assert _world(mock_server).call_log.entries == []


def test_the_user_file_is_private_and_holds_the_sign_in(
    app_client, mock_api, tmp_path: Path
) -> None:
    result = _seed("low-balance", app_client, mock_api, tmp_path)
    path = tmp_path / "state" / DEV_USER_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    saved = json.loads(path.read_text())
    assert saved["email"] == result.email and saved["email"].endswith("@example.com")
    assert saved["password"] == result.password
    # The password works.
    signed_in = app_client.post(
        "/auth/login",
        json={"email": result.email, "password": result.password},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert signed_in.status_code == 200


def test_each_run_is_a_new_user(app_client, mock_api, tmp_path: Path) -> None:
    first = _seed("low-balance", app_client, mock_api, tmp_path)
    second = _seed("low-balance", app_client, mock_api, tmp_path)
    assert first.email != second.email


def test_a_second_run_buys_a_number_the_app_does_not_have(
    app_client, mock_api, tmp_path: Path
) -> None:
    """Loading the scenario resets the mock, not the app's database: the
    first run's number is taken there, so the second run buys the next."""
    first = _seed("unregistered-adapter", app_client, mock_api, tmp_path)
    second = _seed("unregistered-adapter", app_client, mock_api, tmp_path)
    assert first.did and second.did and first.did != second.did
    assert second.steps == list(FULL_STEPS)


def test_a_failing_step_is_named(app_client, mock_api, tmp_path: Path) -> None:
    """``no-numbers-in-area`` has nothing to buy: the number step says so."""
    from app.devtools.provider_mocks import seed as seed_module

    _seed("no-numbers-in-area", app_client, mock_api, tmp_path)  # user only
    walk = seed_module._Walk(app_client, mock_api, AppSeed())
    walk.welcome()
    walk.account_connection()
    with pytest.raises(SeedError, match="no number is for sale"):
        walk.did_purchase()


def test_an_app_refusal_names_the_step(app_client, mock_api, tmp_path: Path) -> None:
    """No wizard started: the app refuses, and the error says which step."""
    from app.devtools.provider_mocks import seed as seed_module

    _seed("low-balance", app_client, mock_api, tmp_path)
    walk = seed_module._Walk(app_client, mock_api, AppSeed())
    with pytest.raises(SeedError, match=r"leaving the account step failed: HTTP 4"):
        walk.post("/connect-account/continue", "leaving the account step")


def test_an_unknown_scenario_names_the_ones_there_are(
    app_client, mock_api, tmp_path: Path
) -> None:
    with pytest.raises(SeedError, match="fresh-account"):
        _seed("nope", app_client, mock_api, tmp_path)


def test_the_cli_prints_the_address_and_never_the_password(
    app_client, mock_api, monkeypatch, capsys, tmp_path: Path
) -> None:
    """The CLI makes its own clients: route them to the test app and mock."""
    from app.devtools.provider_mocks import __main__ as cli

    clients = iter([app_client, mock_api])

    class _Reuse:
        def __init__(self, **kwargs: object) -> None:
            self.client = next(clients)

        def __enter__(self):
            return self.client

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(cli.httpx, "Client", _Reuse)
    monkeypatch.setenv("PROVIDER_MOCK_STATE_DIR", str(tmp_path / "state"))
    assert main(["seed", "voipms", "low-balance"]) == 0
    out = capsys.readouterr().out
    saved = json.loads((tmp_path / "state" / DEV_USER_FILE).read_text())
    assert saved["email"] in out
    assert saved["password"] not in out


def test_a_full_wizard_run_logs_no_values(
    app_client, mock_api, mock_server: MockServer, tmp_path: Path, caplog
) -> None:
    """Spec §10.4: the mock's log has operations and outcomes, never a
    number, a line, an address or a credential."""
    import logging

    with caplog.at_level(logging.INFO, logger="app.devtools.provider_mocks.calls"):
        result = _seed("account-with-ready-phone", app_client, mock_api, tmp_path)
    lines = [
        r.getMessage()
        for r in caplog.records
        if r.name == "app.devtools.provider_mocks.calls"
    ]
    assert len(lines) > 10
    text = "\n".join(lines)
    for value in (
        str(result.did),
        str(result.line),
        "Example Street",
        "family@example.com",
        "dev@example.com",
        "mock-api-password",
    ):
        assert value not in text


# --- review fixes --------------------------------------------------------------------


def test_over_http_a_secure_session_cookie_is_named(
    app_client, mock_api, monkeypatch, tmp_path: Path
) -> None:
    """The app's default Secure cookie never comes back over plain http:
    the error says which setting to change. (``app_client`` sets up the
    database; this test makes its own http client.)"""
    from app import cookie

    monkeypatch.setattr(cookie.settings, "secure_cookies", True)
    with TestClient(app, base_url="http://localhost") as plain:
        with pytest.raises(SeedError, match="SECURE_COOKIES=false"):
            seed(
                VOIPMS_MOCK,
                "account-with-ready-phone",
                app=plain,
                mock_api=mock_api,
                state_dir=tmp_path,
                app_url="http://localhost:8000",
            )


@pytest.fixture
def _plugin_scenarios(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "plugin-scenarios"
    folder.mkdir()
    reset_plugins()
    register_scenario_dir("voipms", folder)
    yield folder
    reset_plugins()


def test_a_bad_scenario_fails_before_anything_is_done(
    app_client,
    mock_api,
    mock_server: MockServer,
    _plugin_scenarios: Path,
    tmp_path: Path,
) -> None:
    (_plugin_scenarios / "half-done.json").write_text(
        json.dumps(
            {
                "name": "half-done",
                "description": "A step the mock cannot apply.",
                "app_seed": {"after": [{"event": "nope"}]},
            }
        )
    )
    with pytest.raises(SeedError, match="no event 'nope'"):
        _seed("half-done", app_client, mock_api, tmp_path)
    assert mock_server.scenario == "fresh-account"  # not even loaded
    assert not (tmp_path / "state" / DEV_USER_FILE).exists()


@pytest.mark.parametrize(
    "url", ["https://app.example.com", "http://203.0.113.5:8000", "http://10.0.0.1"]
)
def test_seed_only_drives_local_addresses(url: str) -> None:
    with pytest.raises(SeedError, match="is not a local address"):
        check_local(url, "--app-url")


def test_the_cli_refuses_a_remote_app(capsys) -> None:
    assert (
        main(["seed", "voipms", "low-balance", "--app-url", "https://example.com"]) == 1
    )
    assert "is not a local address" in capsys.readouterr().err


def test_a_repeated_call_goes_back_in_time_without_ago_minutes() -> None:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    with httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://localhost:8100"
    ) as mock:
        step = AfterStep.model_validate(
            {
                "event": "call",
                "callerid": "3035550100",
                "repeat": {"count": 3, "every_minutes": 60},
            }
        )
        assert _after(mock, step, "100000_kitchen", "7205550101") == 3
    assert [b["ago_minutes"] for b in sent] == [0, 60, 120]
    assert {b["did"] for b in sent} == {"7205550101"}


def test_the_user_file_is_private_even_when_one_was_there(tmp_path: Path) -> None:
    from app.devtools.provider_mocks.seed import SeedResult

    path = tmp_path / DEV_USER_FILE
    path.write_text("{}")
    path.chmod(0o644)
    write_dev_user(tmp_path, SeedResult("dev@example.com", "pw"), "http://x")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["password"] == "pw"


def test_the_user_file_never_follows_a_link(tmp_path: Path) -> None:
    from app.devtools.provider_mocks.seed import SeedResult

    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("untouched")
    (tmp_path / DEV_USER_FILE).symlink_to(elsewhere)
    path = write_dev_user(tmp_path, SeedResult("dev@example.com", "pw"), "http://x")
    assert elsewhere.read_text() == "untouched"
    assert not path.is_symlink()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_an_unreadable_reply_is_a_seed_error() -> None:
    from app.devtools.provider_mocks.seed import _check, _json

    request = httpx.Request("GET", "http://localhost:8000/x")
    with pytest.raises(SeedError, match="HTTP 500"):
        _check(httpx.Response(500, json=["odd"], request=request), "x")
    with pytest.raises(SeedError, match="unexpected reply"):
        _json(httpx.Response(200, content=b"not json", request=request))
