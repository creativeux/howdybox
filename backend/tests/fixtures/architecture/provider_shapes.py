"""Fixture for the call-policy guard self-test (WS8b §12): each line below is
something the provider-neutral services must never contain. Never imported."""

from app.repositories.voipms.reference_clock import (  # noqa: F401
    VOIPMS_REFERENCE_TZ,
    WeeklyRange,
    to_reference_ranges,
)

LINE = "account:100000_line"
CONDITION = f"tc:{LINE}"
BOX = "vm:101"
HELD = "sys:busy"
HOST = "https://voip.ms/api/v1/rest.php"
