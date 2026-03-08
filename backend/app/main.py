import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.models.wizard import AccountNotConnectedError
from app.routers import balance, cdr, diagnostics, health, parental_controls, wizard

logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(levelname)s %(name)s: %(message)s",
)
# Suppress httpx/httpcore loggers — they log full URLs including credentials
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

app = FastAPI(title="HowdyBox", version="0.1.0")


@app.exception_handler(AccountNotConnectedError)
async def account_not_connected_handler(
    request: object, exc: AccountNotConnectedError
) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": "VoIP.ms account not connected. Complete setup first."},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(balance.router)
app.include_router(cdr.router)
app.include_router(diagnostics.router)
app.include_router(parental_controls.router)
app.include_router(parental_controls.account_router)
app.include_router(wizard.router)
