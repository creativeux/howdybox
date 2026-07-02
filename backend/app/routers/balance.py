import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.db import get_session
from app.dependencies import get_current_account_id, get_voipms_client
from app.models.balance import AccountBalance
from app.repositories.protocols import ProviderLookupError
from app.repositories.voipms.balance import VoipMsBalanceRepository
from app.services.balance import BalanceService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/balance", response_model=AccountBalance)
async def get_balance(
    session: Session = Depends(get_session),
    account_id: uuid.UUID = Depends(get_current_account_id),
) -> AccountBalance:
    client = get_voipms_client(session, account_id)
    service = BalanceService(VoipMsBalanceRepository(client))
    try:
        return await service.get_balance()
    except ProviderLookupError as exc:
        if exc.kind == "timeout":
            raise HTTPException(
                504, detail="Balance request timed out. Please try again."
            ) from exc
        if exc.kind == "unreachable":
            logger.error("VoIP.ms connection failure while fetching balance")
            raise HTTPException(
                502,
                detail="Unable to reach phone service. Please try again later.",
            ) from exc
        raise HTTPException(  # upstream
            502, detail="Unable to retrieve account balance"
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error fetching balance: %s", exc)
        raise HTTPException(
            500, detail="An unexpected error occurred. Please try again."
        ) from exc
    finally:
        await service.close()
