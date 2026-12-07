import logging
import os
from collections.abc import Sequence

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.sessions import SessionMiddleware

from app import __version__
from app.clients.log_redaction import install_http_log_redaction
from app.config import settings
from app.extensions import (
    HowdyBoxExtension,
    load_configured_extensions,
    validate_extensions,
)
from app.middleware import CSRFHeaderMiddleware
from app.models.provisioning import (
    ProviderAccountNotOwnedError,
    PurchaseNotAuthorizedError,
)
from app.models.wizard import AccountNotConnectedError, PhoneNotOwnedError
from app.providers.base import (
    CapabilityUnavailableError,
    ProviderAccessUnavailableError,
)
from app.providers.registry import check_provider_configuration
from app.rate_limit import limiter
from app.repositories.protocols import (
    NumberOrderUnconfirmedError,
    ProviderWriteUnconfirmedError,
)
from app.routers import (
    account,
    auth,
    balance,
    cdr,
    diagnostics,
    health,
    meta,
    parental_controls,
    phones,
    wizard,
)
from app.services.edition import describe_edition
from app.services.provisioning import check_provisioning_configuration

logging.basicConfig(
    level=getattr(
        logging,
        os.environ.get("LOG_LEVEL", "INFO").upper(),
        logging.INFO,
    ),
    format="%(levelname)s %(name)s: %(message)s",
)
# httpx/httpcore log full request URLs, which carry provider credentials:
# quieten them and redact query strings (also installed by the VoIP.ms
# transport itself, for processes that never import this module).
install_http_log_redaction()


# Bodies posted to these paths carry passwords, reset tokens and email
# addresses: a 422 there must not echo what was sent.
_SECRET_BODY_PATH_PREFIX = "/auth/"


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """FastAPI's 422, minus each error's ``input`` on ``/auth/`` paths."""
    if not request.url.path.startswith(_SECRET_BODY_PATH_PREFIX):
        return await request_validation_exception_handler(request, exc)
    errors = [
        {key: value for key, value in error.items() if key != "input"}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


async def account_not_connected_handler(
    request: object, exc: AccountNotConnectedError
) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": ("VoIP.ms account not connected. Complete setup first.")},
    )


async def phone_not_owned_handler(
    request: object, exc: PhoneNotOwnedError
) -> JSONResponse:
    # 404, not 403: a 403 would confirm the identifier exists in another
    # tenant. The identifier itself is never echoed.
    return JSONResponse(status_code=404, content={"detail": "Phone not found"})


async def provider_account_not_owned_handler(
    request: object, exc: ProviderAccountNotOwnedError
) -> JSONResponse:
    # Same leak-avoidance rule as PhoneNotOwnedError: 404, id never echoed.
    return JSONResponse(
        status_code=404, content={"detail": "Provider account not found"}
    )


async def purchase_not_authorized_handler(
    request: object, exc: PurchaseNotAuthorizedError
) -> JSONResponse:
    # The provisioning strategy vetoed a number purchase; its reason stays in
    # server logs.
    if exc.reason:
        logging.getLogger(__name__).info("Purchase not authorized: %s", exc.reason)
    return JSONResponse(
        status_code=402,
        content={
            "detail": (
                "This number purchase isn't available on your account. "
                "Contact support if you think this is wrong."
            )
        },
    )


async def number_order_unconfirmed_handler(
    request: object, exc: NumberOrderUnconfirmedError
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "We couldn't confirm your number purchase. Try again — we'll "
                "check first and won't buy it twice."
            )
        },
    )


async def provider_write_unconfirmed_handler(
    request: object, exc: ProviderWriteUnconfirmedError
) -> JSONResponse:
    # The provider was sent the change but did not confirm it, and reading its
    # state could not settle the outcome. Nothing was recorded; re-submitting
    # is safe (a number order reads provider state again before ordering).
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "The phone service did not confirm the change. Please try again."
            )
        },
    )


async def provider_access_unavailable_handler(
    request: object, exc: ProviderAccessUnavailableError
) -> JSONResponse:
    # A stored provider_account row cannot give provider access (no adapter
    # for its slug, or — WS6 — an unregistered resolver, a tenancy mismatch,
    # a rejected scope). The row is left intact; slug and reason are logged
    # (neither carries a credential value), never returned.
    logging.getLogger(__name__).error(
        "Provider access unavailable for stored slug %r: %s", exc.slug, exc.reason
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "Phone service is not available. Please try again later."},
    )


async def capability_unavailable_handler(
    request: object, exc: CapabilityUnavailableError
) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": "Not available on this deployment"}
    )


def create_app(extensions: Sequence[HowdyBoxExtension] = ()) -> FastAPI:
    """Build the HowdyBox app, then let each extension register on it.

    Extensions register **after** core exception handlers, middleware and
    routers, so extension middleware wraps outermost and extension routes are
    added after every core route. ``app.state.extensions`` records the slugs
    of the extensions registered, in order.
    """
    enabled = validate_extensions(extensions)

    app = FastAPI(title="HowdyBox", version=__version__)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(AccountNotConnectedError, account_not_connected_handler)
    app.add_exception_handler(PhoneNotOwnedError, phone_not_owned_handler)
    app.add_exception_handler(
        ProviderAccountNotOwnedError, provider_account_not_owned_handler
    )
    app.add_exception_handler(
        PurchaseNotAuthorizedError, purchase_not_authorized_handler
    )
    app.add_exception_handler(
        NumberOrderUnconfirmedError, number_order_unconfirmed_handler
    )
    app.add_exception_handler(
        ProviderWriteUnconfirmedError, provider_write_unconfirmed_handler
    )
    app.add_exception_handler(
        ProviderAccessUnavailableError, provider_access_unavailable_handler
    )
    app.add_exception_handler(
        CapabilityUnavailableError, capability_unavailable_handler
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*", "X-Requested-With"],
    )

    app.add_middleware(CSRFHeaderMiddleware)

    # SessionMiddleware is required by authlib for OAuth state (CSRF protection).
    # It is NOT used for user sessions — those use JWT.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
    )

    app.include_router(account.router)
    app.include_router(auth.router)
    app.include_router(health.router)
    app.include_router(meta.router)
    app.include_router(balance.router)
    app.include_router(cdr.router)
    app.include_router(diagnostics.router)
    app.include_router(parental_controls.router)
    app.include_router(parental_controls.account_router)
    app.include_router(phones.router)
    app.include_router(wizard.router)

    for ext in enabled:
        ext.register(app)
    # Start-up checks that read extension-populated registries (provider
    # adapters, provisioning strategies, edition features) belong after this
    # loop, never at import time, or an extension registers too late.
    strategy = check_provisioning_configuration(settings.provisioning_strategy)
    check_provider_configuration(settings.provider, strategy.provider_tenancy)
    # Frozen here: the edition response is static for the app's lifetime.
    app.state.edition = describe_edition()
    app.state.extensions = tuple(ext.name for ext in enabled)
    return app


# ``uvicorn app.main:app`` (Docker, Compose, Railway) is unchanged. With the
# default ``ENABLED_EXTENSIONS`` (none) this is the plain core app.
app = create_app(load_configured_extensions())
