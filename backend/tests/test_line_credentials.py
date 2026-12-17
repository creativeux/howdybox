"""Line credentials withheld by the deployment: no endpoint sends the line's
username, password or server. Off (the default), everything is as before."""

import json
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.config import Settings
from app.db import get_session
from app.encryption import encrypt
from app.line_credentials import withhold_line_credentials
from app.main import app
from app.models.diagnostics import (
    DiagnosticsResponse,
    DIDRoutingInfo,
    RegistrationStatus,
    RoutingMode,
    SipRegistration,
    SubAccountStatus,
)
from app.models.wizard import (
    Phone,
    PhoneStatus,
    RegistrationStatusResponse,
    SubAccountResponse,
    WizardCompleteResponse,
    WizardPath,
    WizardStep,
)
from app.repositories.wizard import WizardRepository
from app.services.phones import PhoneSettingsService
from tests.conftest import CSRF_HEADERS, TEST_ACCOUNT_ID, TEST_USER_ID
from tests.provider_fakes import patch_get_provider

DID = "3035550142"
LINE = "100000_kitchen"
PASSWORD = "s3cret-line-pass"
SERVER = "denver1.example.net"


def _assert_clean(text: str) -> None:
    for secret in (LINE, PASSWORD, SERVER):
        assert secret not in text


@pytest.fixture
def session(monkeypatch):
    import app.encryption as enc

    monkeypatch.setattr(
        "app.encryption.settings",
        Settings(encryption_key=Fernet.generate_key().decode(), testing=True),
    )
    enc._get_fernet.cache_clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    enc._get_fernet.cache_clear()


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


@pytest.fixture
def phone(session) -> Phone:
    row = Phone(
        account_id=TEST_ACCOUNT_ID,
        did=DID,
        sub_account_name=LINE,
        encrypted_sub_account_password=encrypt(PASSWORD),
        pop_server=SERVER,
    )
    session.add(row)
    session.commit()
    return row


# --- endpoints that only show credentials, or hold the raw line record ---


@pytest.mark.parametrize(
    "path",
    [
        f"/api/v1/phones/{DID}/adapter-settings",
        "/api/v1/wizard/ata-config",
        f"/api/diagnostics/snapshot?did={DID}",
        f"/api/diagnostics/snapshot/availability?did={DID}",
        "/api/diagnostics/snapshots",
        f"/api/diagnostics/snapshots/{uuid.uuid4()}",
    ],
)
def test_withheld_endpoints_refuse(client, phone, path):
    withhold_line_credentials()
    resp = client.get(path)
    assert resp.status_code == 409
    assert resp.json() == {"detail": "Not available on this deployment"}


def test_the_service_still_serves_the_extension(session, phone):
    withhold_line_credentials()
    values = PhoneSettingsService(session, TEST_ACCOUNT_ID).adapter_settings(DID)
    assert values.authenticate_password == PASSWORD


# --- wizard responses ---


def _wizard(method: str, result: object):
    service = AsyncMock()
    getattr(service, method).return_value = result
    return patch("app.dependencies.WizardService", return_value=service)


def _create_line(client):
    result = SubAccountResponse(
        sub_account_name=LINE,
        sip_username=LINE,
        sip_password=PASSWORD,
        pop_server=SERVER,
    )
    with _wizard("create_sub_account", result):
        return client.post(
            "/api/v1/wizard/create-sub-account", json={}, headers=CSRF_HEADERS
        )


def test_creating_a_line_shows_its_credentials_by_default(client):
    body = _create_line(client).json()
    assert body["sip_username"] == LINE
    assert body["sip_password"] == PASSWORD
    assert body["pop_server"] == SERVER


def test_creating_a_line_leaves_its_credentials_out(client):
    withhold_line_credentials()
    resp = _create_line(client)
    assert resp.status_code == 200
    assert set(resp.json().values()) == {None}


@pytest.mark.parametrize("withheld", [False, True])
def test_registration_status_server(client, withheld):
    if withheld:
        withhold_line_credentials()
    result = RegistrationStatusResponse(registered=True, server=SERVER)
    with _wizard("get_registration_status", result):
        body = client.get("/api/v1/wizard/registration-status").json()
    assert body["registered"] is True
    assert body["server"] == (None if withheld else SERVER)


@pytest.mark.parametrize("withheld", [False, True])
def test_completion_server(client, withheld):
    if withheld:
        withhold_line_credentials()
    result = WizardCompleteResponse(
        phone_id="abc",
        did=DID,
        display_number="(303) 555-0142",
        friendly_name="Kitchen",
        pop_server=SERVER,
        e911_configured=True,
        status=PhoneStatus.ACTIVE,
    )
    with _wizard("complete_wizard", result):
        body = client.post("/api/v1/wizard/complete", headers=CSRF_HEADERS).json()
    assert body["friendly_name"] == "Kitchen"
    assert body["pop_server"] == (None if withheld else SERVER)


@pytest.mark.parametrize("withheld", [False, True])
def test_setup_status_step_data(client, session, withheld):
    if withheld:
        withhold_line_credentials()
    repo = WizardRepository(session)
    ws = repo.create_session(TEST_USER_ID, TEST_ACCOUNT_ID, WizardPath.FULL)
    repo.advance_step(
        ws.id,
        WizardStep.SUB_ACCOUNT,
        step_data={
            "sub_account_name": LINE,
            "sub_account_id": "42",
            "encrypted_sub_account_password": encrypt(PASSWORD),
            "pop_server": SERVER,
            "server_pop": "3",
            "friendly_name": "Kitchen",
        },
    )
    session.commit()

    resp = client.get("/api/v1/wizard/status")

    assert resp.status_code == 200
    line = resp.json()["step_data"]["sub_account"]
    # The UI reads the name to know whether the phone was named.
    assert line["friendly_name"] == "Kitchen"
    if withheld:
        _assert_clean(resp.text)
        assert line == {"friendly_name": "Kitchen"}
    else:
        assert line["sub_account_name"] == LINE
        assert line["pop_server"] == SERVER


# --- quick diagnostics ---


def _diagnostics(client):
    result = DiagnosticsResponse(
        sip_registrations=[
            SipRegistration(status=RegistrationStatus.REGISTERED, server_name=SERVER)
        ],
        sub_account=SubAccountStatus(
            account=LINE, description="", is_active=True, pop_servers=[SERVER]
        ),
        did_routing=DIDRoutingInfo(
            did=DID,
            routing_target=f"account:{LINE}",
            routing_mode=RoutingMode.DIRECT,
            routes_to_sub_account=True,
            pop_server=SERVER,
            failover_busy=f"account:{LINE}",
        ),
        checked_at=datetime.now(UTC),
    )
    service = AsyncMock()
    service.run_diagnostics.return_value = result
    with (
        patch_get_provider("app.routers.diagnostics.get_provider"),
        patch("app.routers.diagnostics.DiagnosticsService", return_value=service),
    ):
        return client.get("/api/diagnostics")


def test_diagnostics_name_the_line_by_default(client):
    body = _diagnostics(client).json()
    assert body["sub_account"]["account"] == LINE
    assert body["did_routing"]["routing_target"] == f"account:{LINE}"
    assert body["sip_registrations"][0]["server_name"] == SERVER


def test_diagnostics_keep_the_health_and_drop_the_line(client):
    withhold_line_credentials()
    resp = _diagnostics(client)
    assert resp.status_code == 200
    _assert_clean(json.dumps(resp.json()))
    body = resp.json()
    assert body["sip_registrations"][0]["status"] == "registered"
    assert body["did_routing"]["routing_mode"] == "direct"
    assert body["did_routing"]["routes_to_sub_account"] is True
