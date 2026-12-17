"""Edition endpoint and feature registry (WS4)."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.extensions import (
    EDITION_FEATURES,
    EditionFeatureError,
    register_edition_feature,
)
from app.line_credentials import withhold_line_credentials
from app.main import app, create_app
from app.models.edition import Edition, EditionResponse
from app.models.provisioning import ProviderTenancy, PurchaseRequest
from app.repositories.protocols import BalanceRepository
from app.routers.meta import EDITION_CACHE_CONTROL
from app.services.provisioning import register_strategy

EDITION_URL = "/api/v1/meta/edition"


class _SharedStrategy:
    slug = "managed_reseller"
    display_name = "Managed"
    provider_tenancy = ProviderTenancy.SHARED

    async def authorize_purchase(
        self,
        account_id: uuid.UUID,
        purchase: PurchaseRequest,
        balance: BalanceRepository,
    ) -> None:
        return None


class _ManagedExtension:
    name = "cloud"

    def register(self, target: FastAPI) -> None:
        register_strategy(_SharedStrategy())
        register_edition_feature("billing")
        withhold_line_credentials()


def test_default_deployment_is_self_hosted_byo_dedicated_no_features() -> None:
    response = TestClient(app).get(EDITION_URL)

    assert response.status_code == 200
    assert response.json() == {
        "edition": "self_hosted",
        "provisioning_strategy": "byo_credentials",
        "provider_tenancy": "dedicated",
        "features": [],
        "line_credentials_managed": False,
    }
    EditionResponse.model_validate(response.json())


def test_response_is_cacheable() -> None:
    response = TestClient(app).get(EDITION_URL)
    assert response.headers["cache-control"] == EDITION_CACHE_CONTROL


def test_unauthenticated_access() -> None:
    """A fresh app has no auth overrides (conftest overrides the module app)."""
    built = create_app()
    assert built.dependency_overrides == {}

    response = TestClient(built).get(EDITION_URL)

    assert response.status_code == 200
    assert response.json()["edition"] == "self_hosted"


def test_extension_contributed_feature_and_strategy_appear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "provisioning_strategy", "managed_reseller")
    monkeypatch.setattr(settings, "edition", Edition.MANAGED)

    built = create_app(extensions=[_ManagedExtension()])
    body = TestClient(built).get(EDITION_URL).json()

    assert body == {
        "edition": "managed",
        "provisioning_strategy": "managed_reseller",
        "provider_tenancy": "shared",
        "features": ["billing"],
        "line_credentials_managed": True,
    }


def test_response_is_frozen_at_startup() -> None:
    """A registration after create_app() is never served (start-up only)."""
    built = create_app()
    register_edition_feature("late")

    body = TestClient(built).get(EDITION_URL).json()

    assert body["features"] == []


def test_feature_registration_is_idempotent() -> None:
    register_edition_feature("billing")
    register_edition_feature("billing")
    assert EDITION_FEATURES == ["billing"]


@pytest.mark.parametrize("slug", ["", "Billing", "1billing", "bill-ing", "a" * 65])
def test_malformed_feature_slug_is_rejected(slug: str) -> None:
    with pytest.raises(EditionFeatureError):
        register_edition_feature(slug)
    assert EDITION_FEATURES == []


def test_edition_setting_defaults_to_self_hosted_and_reads_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("EDITION", raising=False)
    assert Settings(testing=True, _env_file=None).edition is Edition.SELF_HOSTED
    monkeypatch.setenv("EDITION", "managed")
    assert Settings(testing=True, _env_file=None).edition is Edition.MANAGED


def test_unknown_edition_value_fails_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EDITION", "enterprise")
    with pytest.raises(ValueError, match="edition"):
        Settings(testing=True, _env_file=None)
