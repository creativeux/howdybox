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
    FULL_STEPS,
    HAS_HARDWARE_STEPS,
    REPEAT_FIELD,
    AfterStep,
    AppSeed,
    ScenarioBase,
    ScenarioError,
    check_scenario,
    discover,
    read_scenario,
)
from app.local_origin import is_local_mock_origin

__all__ = ["FULL_STEPS", "HAS_HARDWARE_STEPS", "SeedError", "SeedResult", "seed"]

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
    """The scenario's ``app_seed``, fully checked before anything is done
    (a bad one would leave a half-seeded user)."""
    files = discover(scenario_dirs_for(mock))
    if name not in files:
        raise SeedError(f"No scenario {name!r}; available: {', '.join(sorted(files))}")
    model = scenario_model_for(mock)
    assert issubclass(model, ScenarioBase)
    scenario = read_scenario(files[name], model)
    check_scenario(mock, files[name], scenario)
    return scenario.app_seed


def check_local(url: str, what: str) -> None:
    """``seed`` only drives an app and a mock on this machine: it signs up
    users and sends made-up account credentials."""
    if not is_local_mock_origin(url):
        raise SeedError(f"{what} {url!r} is not a local address")


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail if isinstance(detail, str) else ""


def _check(response: httpx.Response, what: str) -> httpx.Response:
    if response.is_success:
        return response
    raise SeedError(
        f"{what} failed: HTTP {response.status_code} {_detail(response)}".strip()
    )


def _json(response: httpx.Response) -> dict[str, JsonValue]:
    try:
        body = response.json()
    except ValueError:
        body = None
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
        response = self.app.post(
            f"{WIZARD}/start", json={"path": self.seed.path}, headers=APP_HEADERS
        )
        if response.status_code == 401 and self.app.base_url.scheme == "http":
            # Signed up, yet not signed in: the session cookie is Secure, and
            # an http client never sends it back.
            raise SeedError(
                "the app did not see the new user's session: over http it "
                "needs SECURE_COOKIES=false (as in .env.example)"
            )
        _check(response, "starting the wizard")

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
        refused = 0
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
                refused += 1
                continue
            _check(response, "buying the number")
            self.did = did
            return
        if refused == 0:
            raise SeedError("no number is for sale in this scenario")
        raise SeedError(
            f"the app refused all {refused} numbers for sale as unavailable "
            "(an earlier run may have bought them: use a new database)"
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
        # Only events repeat (``AfterStep``); a fault or settings step is
        # sent once.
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
            if step.repeat is not None:
                ago = body.get(REPEAT_FIELD, 0)
                if not isinstance(ago, int | float):
                    raise SeedError(f"{REPEAT_FIELD} is not a number")
                body[REPEAT_FIELD] = int(ago) + i * every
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
    """The new user's sign-in, readable by this user only: an earlier file
    of any mode is replaced, and a link in its place is not followed."""
    path = state_dir / DEV_USER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{DEV_USER_FILE}.{secrets.token_hex(4)}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)  # whatever the umask
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(
                {
                    "email": result.email,
                    "password": result.password,
                    "app_url": app_url,
                },
                out,
                indent=2,
            )
            out.write("\n")
        # Replaces the name itself: a link there is replaced, not followed.
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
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
    try:
        app_seed = read_app_seed(mock, scenario)
    except ScenarioError as exc:
        raise SeedError(str(exc)) from None
    health = _json(_check(mock_api.get("/_mock/health"), "reaching the mock"))
    if health.get("provider") != mock.slug:
        raise SeedError(f"the mock at {mock_api.base_url} is not the {mock.slug} mock")
    response = mock_api.post(f"/_mock/scenario/{scenario}")
    _check(response, f"loading {scenario!r} on the mock")
    email, password = _new_user(app)
    result = SeedResult(email, password)
    write_dev_user(state_dir, result, app_url)
    if app_seed is None:
        return result
    walk = _Walk(app, mock_api, app_seed)
    for name in app_seed.steps():
        walk.step(name)
        result.steps.append(name)
    result.line, result.did = walk.line, walk.did
    for step in app_seed.after:
        result.after += _after(mock_api, step, walk.line, walk.did)
    return result
