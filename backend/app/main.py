import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.middleware import CSRFHeaderMiddleware
from app.models.wizard import AccountNotConnectedError, PhoneNotOwnedError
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
    parental_controls,
    wizard,
)

logging.basicConfig(
    level=getattr(
        logging,
        os.environ.get("LOG_LEVEL", "INFO").upper(),
        logging.INFO,
    ),
    format="%(levelname)s %(name)s: %(message)s",
)
# Suppress httpx/httpcore loggers — they log full URLs including credentials
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

app = FastAPI(title="HowdyBox", version="0.1.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(AccountNotConnectedError)
async def account_not_connected_handler(
    request: object, exc: AccountNotConnectedError
) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": ("VoIP.ms account not connected. Complete setup first.")},
    )


@app.exception_handler(PhoneNotOwnedError)
async def phone_not_owned_handler(
    request: object, exc: PhoneNotOwnedError
) -> JSONResponse:
    # 404, not 403: a 403 would confirm the identifier exists in another
    # tenant. The identifier itself is never echoed.
    return JSONResponse(status_code=404, content={"detail": "Phone not found"})


@app.exception_handler(NumberOrderUnconfirmedError)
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


@app.exception_handler(ProviderWriteUnconfirmedError)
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
app.include_router(balance.router)
app.include_router(cdr.router)
app.include_router(diagnostics.router)
app.include_router(parental_controls.router)
app.include_router(parental_controls.account_router)
app.include_router(wizard.router)
