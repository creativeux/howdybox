from app.models.balance import VoipMsBalanceResponse
from app.repositories.balance import BalanceRepository


def test_to_domain_maps_fields():
    raw = VoipMsBalanceResponse(
        status="success",
        balance={
            "current_balance": "25.43",
            "calls_in_progress": "2",
            "calls_total": "150",
            "time_played": "05:30:00",
        },
    )
    repo = BalanceRepository()
    result = repo.to_domain(raw)

    assert result.current_balance == "25.43"
    assert result.calls_in_progress == 2
    assert result.calls_total == 150
    assert result.time_played == "05:30:00"


def test_to_domain_handles_missing_fields():
    raw = VoipMsBalanceResponse(status="success", balance={})
    repo = BalanceRepository()
    result = repo.to_domain(raw)

    assert result.current_balance == "0.00"
    assert result.calls_in_progress == 0
    assert result.calls_total == 0
    assert result.time_played == "00:00:00"
