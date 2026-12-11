"""``python -m app.devtools.provider_mocks serve <provider>``: run a provider
mock for local development.

Binds 127.0.0.1 unless ``--host`` says otherwise (compose passes
``0.0.0.0`` inside its network). Needs none of the app's settings or
secrets. The starting scenario is ``--scenario``, else
``PROVIDER_MOCK_SCENARIO``, else the last one loaded (kept under
``PROVIDER_MOCK_STATE_DIR``, default ``.provider-mocks/``), else
``fresh-account``.
"""

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from app.devtools.provider_mocks import (
    ProviderMock,
    get_provider_mock,
    register_provider_mock,
)
from app.devtools.provider_mocks.scenarios import (
    DEFAULT_STATE_DIR,
    ScenarioError,
    choose_start_scenario,
    read_last_scenario,
    scenario_names,
)
from app.devtools.provider_mocks.server import (
    MockServer,
    MockUvicornServer,
    server_config,
)
from app.devtools.provider_mocks.voipms import VOIPMS_MOCK


def _register_built_in() -> None:
    if get_provider_mock(VOIPMS_MOCK.slug) is None:
        register_provider_mock(VOIPMS_MOCK)


def start_scenario(
    mock: ProviderMock,
    explicit: str | None,
    environment: Mapping[str, str],
    state_dir: Path,
) -> str:
    last = read_last_scenario(state_dir, mock.slug)
    if last is not None and last not in scenario_names(mock):
        last = None  # remembered, but no longer there: not an error
    return choose_start_scenario(explicit=explicit, environment=environment, last=last)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.devtools.provider_mocks")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run a provider mock")
    serve.add_argument("provider", help="the provider's slug, e.g. voipms")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8100)
    serve.add_argument("--scenario", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    _register_built_in()
    mock = get_provider_mock(args.provider)
    if mock is None:
        print(f"No provider mock {args.provider!r}", file=sys.stderr)
        return 2
    state_dir = Path(os.environ.get("PROVIDER_MOCK_STATE_DIR", DEFAULT_STATE_DIR))
    scenario = start_scenario(mock, args.scenario, os.environ, state_dir)
    try:
        server = MockServer(mock, scenario=scenario, state_dir=state_dir)
    except ScenarioError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    logging.getLogger(__name__).warning(
        "Provider mock for local development (provider=%s scenario=%s port=%d)",
        mock.slug,
        scenario,
        args.port,
    )
    config = server_config(server, host=args.host, port=args.port)
    MockUvicornServer(config, server).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
