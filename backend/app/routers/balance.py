from fastapi import APIRouter

from app.models.balance import AccountBalance
from app.services.balance import BalanceService

router = APIRouter()


@router.get("/api/balance", response_model=AccountBalance)
async def get_balance() -> AccountBalance:
    service = BalanceService()
    return await service.get_balance()
