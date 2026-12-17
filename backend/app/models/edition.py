"""Edition metadata (WS4): what flavour of deployment the frontend talks to.

Served unauthenticated by ``GET /api/v1/meta/edition``: it discloses the
deployment's flavour only — no tenant data, no secrets.
"""

from enum import StrEnum

from pydantic import BaseModel

from app.models.provisioning import ProviderTenancy


class Edition(StrEnum):
    """Deployment flavour (env ``EDITION``)."""

    SELF_HOSTED = "self_hosted"
    MANAGED = "managed"


class EditionResponse(BaseModel):
    """Static description of this deployment, fixed at start-up."""

    edition: Edition
    # Slug of the deployment's one active provisioning strategy (WS3).
    provisioning_strategy: str
    # From the active strategy; drives tenancy-gated UI. Decide on this typed
    # value, never on the strategy slug.
    provider_tenancy: ProviderTenancy
    # Feature-flag slugs contributed by extensions (``register_edition_feature``).
    # Deny-by-default: a slug that is not listed is off.
    features: list[str]
    # The deployment sets adapters up itself: the line's username, password and
    # server are never sent, so the UI must not offer them.
    line_credentials_managed: bool = False
