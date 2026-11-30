"""Raw VoIP.ms response shapes for balance (client layer)."""

from pydantic import BaseModel

from app.repositories.voipms.models.diagnostics import CoercedStr


class VoipMsBalanceResponse(BaseModel):
    """Raw VoIP.ms API response shape for getBalance."""

    status: str
    balance: dict[str, str]


class VoipMsResellerBalanceResponse(BaseModel):
    """Raw VoIP.ms API response shape for getResellerBalance (one reseller
    client's ledger). Documented fields: ``current_balance``, ``spent_total``,
    ``calls_total``, ``time_total``, ``spent_today``, ``calls_today``,
    ``time_today``; values are coerced to strings."""

    status: str
    balance: dict[str, CoercedStr]
