import uuid
from unittest.mock import MagicMock

import pytest
from sqlmodel import Session

from app.clients.voipms_transport import reset_api_origin
from app.db import get_session
from app.dependencies import get_current_account_id, get_current_user_id
from app.email import reset_email_sender
from app.extensions import reset_edition_features
from app.line_credentials import reset_line_credentials
from app.main import app
from app.models.provisioning import ProviderTenancy
from app.providers.credentials import reset_credential_resolvers
from app.providers.registry import reset_registry
from app.rate_limit import limiter, reset_keyed_limits
from app.repositories.voipms.client_factory import reset_client_factory
from app.repositories.voipms.reference_data import reset_reference_data
from app.services.provisioning import reset_strategies

TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
TEST_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000099")

CSRF_HEADERS: dict[str, str] = {"X-Requested-With": "XMLHttpRequest"}


def _mock_session():
    session = MagicMock(spec=Session)
    session.exec.return_value = None
    yield session


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Reset the module-singleton slowapi limiter between tests.

    The limiter has a real in-memory 5/minute window keyed by client address.
    Without this, register/login calls accumulated by one test could spuriously
    trip a 429 in an unrelated test (and make ordering matter under
    pytest-randomly).
    """
    limiter.reset()
    reset_keyed_limits()
    yield
    limiter.reset()
    reset_keyed_limits()


@pytest.fixture(autouse=True)
def _email_sender():
    """The email-sender registry is module-level: none survives a test."""
    reset_email_sender()
    yield
    reset_email_sender()


@pytest.fixture(autouse=True)
def _override_dependencies():
    """Override auth and DB session for all tests."""
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID
    app.dependency_overrides[get_current_account_id] = lambda: TEST_ACCOUNT_ID
    app.dependency_overrides[get_session] = _mock_session
    yield
    app.dependency_overrides.pop(get_current_user_id, None)
    app.dependency_overrides.pop(get_current_account_id, None)
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture(autouse=True)
def _provider_registry():
    """The provider registry is module-level: restore built-ins around every
    test so an adapter registered by one test cannot leak into another."""
    reset_registry()
    yield
    reset_registry()


@pytest.fixture(autouse=True)
def _credential_resolvers():
    """Credential resolvers (WS6) are module-level: none survive a test."""
    reset_credential_resolvers()
    yield
    reset_credential_resolvers()


@pytest.fixture(autouse=True)
def _voipms_client_factory():
    """The VoIP.ms client factory is module-level: every test starts with
    real clients (a test that wants a mock sets one, or uses ``use_world``)."""
    reset_client_factory()
    yield
    reset_client_factory()


@pytest.fixture(autouse=True)
def _voipms_reference_data():
    """VoIP.ms lists kept in memory: none survives a test."""
    reset_reference_data()
    yield
    reset_reference_data()


@pytest.fixture(autouse=True)
def _voipms_api_origin():
    """A mock origin set by one test (``create_app`` with ``PROVIDER_MOCK``)
    never reaches the next."""
    reset_api_origin()
    yield
    reset_api_origin()


@pytest.fixture(autouse=True)
def _provisioning_registry():
    """The provisioning-strategy registry is module-level too: restore the
    built-in strategy around every test."""
    reset_strategies()
    yield
    reset_strategies()


@pytest.fixture(autouse=True)
def _edition_features():
    """Edition feature flags (WS4) are module-level: none survive a test."""
    reset_edition_features()
    yield
    reset_edition_features()


@pytest.fixture(autouse=True)
def _line_credentials():
    """The line-credentials switch is module-level: off for every test."""
    reset_line_credentials()
    yield
    reset_line_credentials()


class SharedTenancyTestStrategy:
    """A registered ``SHARED`` provisioning strategy for tests (S6)."""

    slug = "test_shared"
    display_name = "Shared (test)"
    provider_tenancy = ProviderTenancy.SHARED

    async def authorize_purchase(self, account_id, purchase, balance) -> None:  # type: ignore[no-untyped-def]
        return None


@pytest.fixture
def shared_tenancy(monkeypatch):
    """Make ``SHARED`` the deployment's tenancy: register a test strategy and
    point ``settings.provisioning_strategy`` at it; removed on teardown."""
    from app.config import settings
    from app.services.provisioning import PROVISIONING_REGISTRY, register_strategy

    register_strategy(SharedTenancyTestStrategy())
    monkeypatch.setattr(
        settings, "provisioning_strategy", SharedTenancyTestStrategy.slug
    )
    yield
    PROVISIONING_REGISTRY.pop(SharedTenancyTestStrategy.slug, None)
