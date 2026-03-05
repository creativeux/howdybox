from decimal import Decimal

from app.models.balance import AccountBalance, VoipMsBalanceResponse


class BalanceRepository:
    def to_domain(self, raw: VoipMsBalanceResponse) -> AccountBalance:
        balance = raw.balance
        return AccountBalance(
            current_balance=f"{Decimal(balance.get('current_balance', '0.00')):.2f}",
            calls_in_progress=int(balance.get("calls_in_progress", "0")),
            calls_total=int(balance.get("calls_total", "0")),
            time_played=balance.get("time_played", "00:00:00"),
        )
