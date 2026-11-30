"""Deployment metadata (WS4). Unauthenticated: discloses the deployment's
flavour only — no tenant data, no secrets."""

from fastapi import APIRouter, Request, Response

from app.models.edition import EditionResponse

router = APIRouter(prefix="/api/v1/meta", tags=["meta"])

# The response is fixed at start-up; it can only change on a redeploy, so a
# short shared cache is safe.
EDITION_CACHE_CONTROL = "public, max-age=300"


@router.get("/edition", response_model=EditionResponse)
def get_edition(request: Request, response: Response) -> EditionResponse:
    """Edition, provisioning strategy, provider tenancy and feature flags."""
    response.headers["Cache-Control"] = EDITION_CACHE_CONTROL
    edition: EditionResponse = request.app.state.edition
    return edition
