"""A VoIP.ms scenario file: the account's starting state.

Validated by ``VoipMsScenario`` (unknown keys are an error). Every section is
optional; what is left out is an empty account with a balance. Example data
only: phone numbers must be in 555-0100 to 555-0199, the range reserved
for fictional use.
"""

import re
from datetime import timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.devtools.provider_mocks.clock import Clock
from app.devtools.provider_mocks.scenarios import ScenarioBase
from app.devtools.provider_mocks.voipms.world import (
    Account,
    Did,
    Inventory,
    NumberForSale,
    Server,
    SubAccount,
    VoipMsWorld,
)

# NXX-555-0100..0199: the only 555 numbers reserved for fiction.
_EXAMPLE_NUMBER = re.compile(r"^\d{3}55501\d{2}$")


def _example_number(value: str) -> str:
    if not _EXAMPLE_NUMBER.match(value):
        raise ValueError("example numbers only: ten digits, NXX-555-0100 to 0199")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AccountSection(_Strict):
    username: str = ""
    password: str = Field(default="", repr=False)
    ip_whitelisted: bool = True


class NumberSection(_Strict):
    did: str
    monthly: str = "0.85"
    setup: str = "0.00"
    minute: str = "0.01"

    _did = field_validator("did")(_example_number)


class InventorySection(_Strict):
    rate_centers: dict[str, list[str]] = {}
    numbers: dict[str, list[NumberSection]] = {}
    provinces: list[str] = []

    @field_validator("numbers")
    @classmethod
    def _keys_name_a_rate_centre(
        cls, value: dict[str, list[NumberSection]]
    ) -> dict[str, list[NumberSection]]:
        for key in value:
            if key.count("/") != 1:
                raise ValueError(f"{key!r}: numbers are keyed '<state>/<rate centre>'")
        return value


class ServerSection(_Strict):
    server_pop: str
    server_name: str
    server_hostname: str
    server_country: str = "USA"


class DidSection(_Strict):
    did: str
    routing: str
    client: str = ""

    _did = field_validator("did")(_example_number)


class SubAccountSection(_Strict):
    id: str
    account: str
    client: str = ""
    callerid_number: str = ""
    max_expiry: str = "3600"


class VoipMsScenario(ScenarioBase):
    operator_balance: str = "999.00"
    account: AccountSection = AccountSection()
    inventory: InventorySection = InventorySection()
    servers: list[ServerSection] | None = None  # None: the default server
    auto_register_after_seconds: float | None = Field(default=None, ge=0)
    e911_refusal: str | None = None
    known_clients: list[str] = []
    balances: dict[str, str] = {}
    dids: list[DidSection] = []
    sub_accounts: list[SubAccountSection] = []


def world_from_scenario(scenario: VoipMsScenario, clock: Clock) -> VoipMsWorld:
    inv = scenario.inventory
    world = VoipMsWorld(
        clock=clock,
        operator_balance=scenario.operator_balance,
        account=Account(
            username=scenario.account.username,
            password=scenario.account.password,
            ip_whitelisted=scenario.account.ip_whitelisted,
        ),
        inventory=Inventory(
            rate_centers={k: list(v) for k, v in inv.rate_centers.items()},
            numbers={
                k: [NumberForSale(**n.model_dump()) for n in v]
                for k, v in inv.numbers.items()
            },
            provinces=set(inv.provinces),
        ),
        auto_register_after=scenario.auto_register_after_seconds,
        e911_refusal=scenario.e911_refusal,
        known_clients=set(scenario.known_clients),
        balances=dict(scenario.balances),
        dids=[Did(**d.model_dump()) for d in scenario.dids],
        # Lines in a scenario already existed: auto-registration counts from
        # an hour before the world began.
        sub_accounts=[
            SubAccount(**s.model_dump(), created_at=clock.now() - timedelta(hours=1))
            for s in scenario.sub_accounts
        ],
    )
    if scenario.servers is not None:
        world.servers = [Server(**s.model_dump()) for s in scenario.servers]
    return world
