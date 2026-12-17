"""Edition description (WS4) — what the frontend needs to know about this
deployment before anyone signs in.

Reads extension-populated registries (provisioning strategies, edition
features), so ``create_app`` calls it once **after** every extension's
``register()`` and serves the frozen result; never call it at import.
"""

from app.config import settings
from app.extensions import EDITION_FEATURES
from app.line_credentials import line_credentials_withheld
from app.models.edition import EditionResponse
from app.services.provisioning import active_strategy


def describe_edition() -> EditionResponse:
    """The deployment's edition, active strategy, tenancy and feature flags."""
    strategy = active_strategy()
    return EditionResponse(
        edition=settings.edition,
        provisioning_strategy=strategy.slug,
        provider_tenancy=strategy.provider_tenancy,
        features=list(EDITION_FEATURES),
        line_credentials_managed=line_credentials_withheld(),
    )
