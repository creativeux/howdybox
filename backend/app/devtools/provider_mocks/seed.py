"""``seed``: bring the app to a scenario's state through the app's own API
(spec §6.5). Never writes the database.

1. Loads the scenario on the mock (``POST /_mock/scenario/<name>``).
2. Signs up a new user (a generated ``@example.com`` address and password,
   written to ``<state dir>/dev-user.json`` and never printed); the sign-up
   cookie signs it in.
3. Walks the setup wizard in its real order, stopping after the scenario's
   ``app_seed.through`` step: welcome (choosing ``path``) → account
   connection (any credentials) → hardware guide (full path only) → line →
   number (the first one for sale) → adapter settings → 911 (an example
   address) → test call (the line registers through the mock's
   ``registration`` event) → complete. The number is the first for sale
   that the app does not already have (an earlier run may have bought it).
4. Applies ``app_seed.after`` through the control API: events (a missing
   ``account`` or ``did`` is the walk's line or number), faults, settings;
   ``repeat`` steps go further back in time.

A scenario without ``app_seed`` gets the user and no wizard. Re-running
makes a new user.
"""

import json
import os
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from pydantic import JsonValue

from app.devtools.provider_mocks import ProviderMock
from app.devtools.provider_mocks.plugins import scenario_dirs_for, scenario_model_for
from app.devtools.provider_mocks.scenarios import (
    AfterStep,
    AppSeed,
    ScenarioBase,
    discover,
    read_scenario,
)

# The wizard's steps, in order (``app.models.wizard``; a test keeps them in
# step). The hardware guide is on the full path only.
FULL_STEPS = (
    "welcome",
    "account_connection",
    "hardware_guide",
    "sub_account",
    "did_purchase",
    "ata_config",
    "e911_setup",
    "test_call",
    "complete",
)
HAS_HARDWARE_STEPS = tuple(s for s in FULL_STEPS if s != "hardware_guide")

DEV_USER_FILE = "dev-user.json"
WIZARD = "/api/v1/wizard"
# The app refuses a cookie-authenticated write without it (CSRF).
APP_HEADERS = {"X-Requested-With": "XMLHttpRequest"}
# Any credentials: the built-in scenarios that walk the wizard check none.
CONNECT = {"api_username": "dev@example.com", "api_password": "mock-api-password"}
E911_ADDRESS = {
    "full_name": "Example Family",
    "street_number": "100",
    "street_name": "Example Street",
    "city": "Denver",
    "state": "CO",
    "zip_code": "80202",
    "email": "family@example.com",
}
PHONE_NAME = "Kitchen phone"


class SeedError(RuntimeError):
    """The app or the mock refused a step; the message names it."""


@dataclass
class SeedResult:
    email: str
    password: str = field(repr=False)
    line: str | None = None
    did: str | None = None
    steps: list[str] = field(default_factory=list)
    after: int = 0


def read_app_seed(mock: ProviderMock, name: str) -> AppSeed | None:
    files = discover(scenario_dirs_for(mock))
    if name not in files:
        raise SeedError(f"No scenario {name!r}; available: {', '.join(sorted(files))}")
    model = scenario_model_for(mock)
    assert issubclass(model, ScenarioBase)
    return read_scenario(files[name], model).app_seed


def steps_through(seed: AppSeed) -> list[str]:
    steps = FULL_STEPS if seed.path == "full" else HAS_HARDWARE_STEPS
    if seed.through not in steps:
        raise SeedError(
            f"app_seed.through {seed.through!r} is not a step on the "
            f"{seed.path} path ({', '.join(steps)})"
        )
    return list(steps[: steps.index(seed.through) + 1])


def _check(response: httpx.Response, what: str) -> httpx.Response:
    if response.is_success:
        return response
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    raise SeedError(
        f"{what} failed: HTTP {response.status_code} {detail or ''}".strip()
    )


def _json(response: httpx.Response) -> dict[str, JsonValue]:
    body = response.json()
    if not isinstance(body, dict):
        raise SeedError(f"unexpected reply from {response.request.url.path}")
    return body


class _Walk:
    def __init__(self, app: httpx.Client, mock: httpx.Client, seed: AppSeed) -> None:
        self.app = app
        self.mock = mock
        self.seed = seed
        self.line: str | None = None
        self.did: str | None = None

    def post(self, path: str, what: str, body: object = None) -> httpx.Response:
        return _check(
            self.app.post(f"{WIZARD}{path}", json=body, headers=APP_HEADERS), what
        )

    def get(self, path: str, what: str, **params: str) -> dict[str, JsonValue]:
        return _json(_check(self.app.get(f"{WIZARD}{path}", params=params), what))

    def step(self, name: str) -> None:
        actions: dict[str, Callable[[], None]] = {
            "welcome": self.welcome,
            "account_connection": self.account_connection,
            "hardware_guide": lambda: self.post(
                "/hardware-complete", "the hardware guide"
            ).json(),
            "sub_account": self.sub_account,
            "did_purchase": self.did_purchase,
            "ata_config": lambda: self.post("/ata-complete", "adapter settings").json(),
            "e911_setup": lambda: self.post(
                "/configure-e911", "the 911 address", E911_ADDRESS
            ).json(),
            "test_call": self.test_call,
            "complete": lambda: self.post("/complete", "completing setup").json(),
        }
        actions[name]()

    def welcome(self) -> None:
        self.post("/start", "starting the wizard", {"path": self.seed.path})

    def account_connection(self) -> None:
        self.post("/connect-account", "connecting the account", CONNECT)
        self.post("/connect-account/continue", "leaving the account step")

    def sub_account(self) -> None:
        body = _json(
            self.post(
                "/create-sub-account",
                "creating the line",
                {"friendly_name": PHONE_NAME},
            )
        )
        self.line = str(body["sub_account_name"])

    def did_purchase(self) -> None:
        """Buy the first number for sale that the app accepts. The app keeps
        one owner per number across users, and loading a scenario resets the
        mock but not the app's database: a number an earlier run bought is
        refused (409), so the next is tried."""
        for did in self._numbers_for_sale():
            response = self.app.post(
                f"{WIZARD}/purchase-number",
                json={
                    "did": did,
                    "billing_type": "per_minute",
                    "friendly_name": PHONE_NAME,
                },
                headers=APP_HEADERS,
            )
            if response.status_code == 409:
                continue
            _check(response, "buying the number")
            self.did = did
            return
        raise SeedError(
            "no number is for sale in this scenario that the app does not "
            "already have (load it fresh, or use a new database)"
        )

    def _numbers_for_sale(self) -> Iterator[str]:
        for country in ("US", "CA"):
            places = self.get("/locations", "listing places", country=country)
            for place in _values(places.get("locations")):
                centres = self.get(
                    "/rate-centers",
                    "listing rate centres",
                    country=country,
                    location=place,
                )
                for centre in _values(centres.get("rate_centers")):
                    found = self.get(
                        "/available-numbers",
                        "searching numbers",
                        country=country,
                        location=place,
                        rate_center=centre,
                    )
                    numbers = found.get("numbers")
                    for number in numbers if isinstance(numbers, list) else []:
                        if isinstance(number, dict) and "did" in number:
                            yield str(number["did"])

    def test_call(self) -> None:
        _check(
            self.mock.post(
                "/_mock/events/registration",
                json={"account": self.line, "registered": True},
            ),
            "registering the line on the mock",
        )
        status = self.get("/registration-status", "the test call")
        if status.get("registered") is not True:
            raise SeedError("the line did not show as registered")


def _values(options: JsonValue) -> list[str]:
    if not isinstance(options, list):
        return []
    return [str(o["value"]) for o in options if isinstance(o, dict) and "value" in o]


def _after(
    mock: httpx.Client, step: AfterStep, line: str | None, did: str | None
) -> int:
    count = step.repeat.count if step.repeat else 1
    every = step.repeat.every_minutes if step.repeat else 0
    for i in range(count):
        if step.fault is not None:
            _check(
                mock.post("/_mock/faults", json=step.fault.model_dump(mode="json")),
                "adding a fault",
            )
        elif step.settings is not None:
            _check(mock.put("/_mock/settings", json=step.settings), "changing settings")
        else:
            body = step.event_body()
            if line is not None:
                body.setdefault("account", line)
            if did is not None and step.event == "call":
                body.setdefault("did", did)
            ago = body.get("ago_minutes")
            if isinstance(ago, int):
                body["ago_minutes"] = ago + i * every
            _check(
                mock.post(f"/_mock/events/{step.event}", json=body),
                f"the {step.event} event",
            )
    return count


def _new_user(app: httpx.Client) -> tuple[str, str]:
    email = f"dev-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(18)
    response = app.post(
        "/auth/register",
        json={"email": email, "password": password, "name": "Mock Developer"},
        headers=APP_HEADERS,
    )
    if response.status_code == 403:
        raise SeedError(
            "the app refused sign-up (invitation only or password sign-in "
            "off); seed needs open password sign-up"
        )
    _check(response, "signing up")
    return email, password


def write_dev_user(state_dir: Path, result: SeedResult, app_url: str) -> Path:
    """The new user's sign-in, readable by this user only."""
    path = state_dir / DEV_USER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        json.dump(
            {"email": result.email, "password": result.password, "app_url": app_url},
            out,
            indent=2,
        )
        out.write("\n")
    return path


def seed(
    mock: ProviderMock,
    scenario: str,
    *,
    app: httpx.Client,
    mock_api: httpx.Client,
    state_dir: Path,
    app_url: str,
) -> SeedResult:
    """Run ``scenario``'s ``app_seed`` against the app and the mock (clients
    whose base URLs are theirs)."""
    app_seed = read_app_seed(mock, scenario)
    response = mock_api.post(f"/_mock/scenario/{scenario}")
    _check(response, f"loading {scenario!r} on the mock")
    email, password = _new_user(app)
    result = SeedResult(email, password)
    write_dev_user(state_dir, result, app_url)
    if app_seed is None:
        return result
    walk = _Walk(app, mock_api, app_seed)
    for name in steps_through(app_seed):
        walk.step(name)
        result.steps.append(name)
    result.line, result.did = walk.line, walk.did
    for step in app_seed.after:
        result.after += _after(mock_api, step, walk.line, walk.did)
    return result
