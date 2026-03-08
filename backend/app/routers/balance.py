import logging
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.clients.voipms import VoipMsError
from app.db import get_session
from app.dependencies import get_voipms_client
from app.models.balance import AccountBalance
from app.services.balance import BalanceService

logger = logging.getLogger(__name__)

router = APIRouter()

# Placeholder user_id until auth is implemented (CD-001)
PLACEHOLDER_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/api/balance", response_model=AccountBalance)
async def get_balance(
    session: Session = Depends(get_session),
) -> AccountBalance:
    client = get_voipms_client(session, PLACEHOLDER_USER_ID)
    service = BalanceService(client)
    try:
        return await service.get_balance()
    except VoipMsError as exc:
        raise HTTPException(502, detail="Unable to retrieve account balance") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            504, detail="Balance request timed out. Please try again."
        ) from exc
    except httpx.HTTPError as exc:
        logger.error("VoIP.ms connection failure: %s", exc)
        raise HTTPException(
            502,
            detail="Unable to reach phone service. Please try again later.",
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error fetching balance: %s", exc)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()
