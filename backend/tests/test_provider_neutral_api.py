"""WS8a — provider-neutral API fields, deprecated aliases, snapshot export keys,
and the typed routing kind."""

import uuid
from collections.abc import Iterator

import pytest
from pydantic import ValidationError
from sqlmodel import Session, SQLModel, create_engine

from app.main import app
from app.models.account import Account, AccountMembership
from app.models.diagnostics import RoutingTargetKind
from app.models.health import HealthResponse
from app.models.provider import Provider, ProviderAccount
from app.models.snapshot import AnomalyFlag, SnapshotData, SnapshotReport
from app.models.user import User, UserResponse
from app.repositories.voipms.diagnostics import routing_target_kind
from app.services.auth import AuthService


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _user_with_account(session: Session) -> tuple[User, Account]:
    user = User(email="pat@example.com", name="Pat")
    account = Account(name="Home")
    session.add(user)
    session.add(account)
    session.flush()
    session.add(AccountMembership(account_id=account.id, user_id=user.id))
    session.commit()
    return user, account


@pytest.mark.parametrize("connected", [False, True])
def test_has_provider_connection_equals_deprecated_field(
    session: Session, connected: bool
) -> None:
    user, account = _user_with_account(session)
    if connected:
        session.add(
            ProviderAccount(
                account_id=account.id,
                provider=Provider.VOIPMS,
                encrypted_credentials="x",
            )
        )
        session.commit()
    profile = AuthService(session).get_user_profile(user.id)
    assert profile.has_provider_connection is connected
    assert profile.has_voipms_credentials is connected


def test_deprecated_aliases_cannot_disagree() -> None:
    with pytest.raises(ValidationError):
        HealthResponse(
            status="ok", database="connected", provider="reachable", voipms="x"
        )
    with pytest.raises(ValidationError):
        UserResponse(
            id=str(uuid.uuid4()),
            email="a@example.com",
            name="",
            avatar_url="",
            has_provider_connection=True,
            has_voipms_credentials=False,
            account_id="",
            account_name="",
            created_at="2026-01-01T00:00:00",
        )


def test_openapi_marks_only_the_old_fields_deprecated() -> None:
    schemas = app.openapi()["components"]["schemas"]
    user = schemas["UserResponse"]["properties"]
    health = schemas["HealthResponse"]["properties"]
    assert user["has_voipms_credentials"].get("deprecated") is True
    assert health["voipms"].get("deprecated") is True
    assert "deprecated" not in user["has_provider_connection"]
    assert "deprecated" not in health["provider"]
    assert "has_provider_connection" in schemas["UserResponse"]["required"]
    assert "provider" in schemas["HealthResponse"]["required"]


def test_snapshot_export_keys_unchanged_by_the_rename() -> None:
    """The persisted/exported snapshot shape is not touched by provider_ref."""
    assert set(SnapshotReport.model_fields) == {
        "id",
        "created_at",
        "status",
        "did",
        "sub_account",
        "snapshot_data",
        "raw_data",
        "anomalies",
        "collection_errors",
        "error",
    }
    assert set(AnomalyFlag.model_fields) == {
        "id",
        "section",
        "severity",
        "title",
        "detail",
        "actionable",
    }
    data_keys = set(SnapshotData.model_fields)
    assert not {k for k in data_keys if "provider_ref" in k}
    assert {"did_config", "caller_id_filters", "time_conditions"} <= data_keys


@pytest.mark.parametrize(
    ("routing", "kind"),
    [
        ("account:100000_kid", RoutingTargetKind.SUB_ACCOUNT),
        ("tc:42", RoutingTargetKind.TIME_CONDITION),
        ("vm:101", RoutingTargetKind.VOICEMAIL),
        ("sys:busy", RoutingTargetKind.BUSY),
        ("sys:hangup", RoutingTargetKind.OTHER),
        ("", RoutingTargetKind.OTHER),
    ],
)
def test_repository_sets_the_routing_kind(
    routing: str, kind: RoutingTargetKind
) -> None:
    assert routing_target_kind(routing) == kind
