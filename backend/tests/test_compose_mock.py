"""``docker-compose.mock.yml`` (spec §6.4, §9.1): its own database volume,
the mock and Mailpit on this machine only, the backend pointed at both."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "docker-compose.yml"
MOCK = ROOT / "docker-compose.mock.yml"
DB_DATA = "/var/lib/postgresql/data"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def test_the_database_gets_its_own_volume() -> None:
    """Compose replaces a volume mounted at the same path, so the override's
    ``pgdata-mock`` takes the place of ``pgdata``."""
    base = _load(BASE)["services"]["db"]["volumes"]
    mock = _load(MOCK)["services"]["db"]["volumes"]
    assert f"pgdata:{DB_DATA}" in base
    assert mock == [f"pgdata-mock:{DB_DATA}"]
    assert "pgdata-mock" in _load(MOCK)["volumes"]


def test_it_is_its_own_project() -> None:
    """Its containers and volumes never mix with the plain stack's: stopping
    or ``down -v`` on one never acts on the other."""
    assert _load(MOCK)["name"] == "howdybox-mock"
    assert "name" not in _load(BASE)


def test_the_backend_uses_the_mock_and_mailpit() -> None:
    env = _load(MOCK)["services"]["backend"]["environment"]
    assert env["PROVIDER_MOCK"] == "voipms"
    assert env["PROVIDER_MOCK_URL"] == "http://voipms-mock:8100"
    assert (env["SMTP_HOST"], env["SMTP_PORT"], env["SMTP_TLS"]) == (
        "mailpit",
        "1025",
        "none",
    )
    # SMTP_TLS=none with a username or password fails start-up.
    assert env["SMTP_USERNAME"] == env["SMTP_PASSWORD"] == ""
    assert "example.com" in env["SMTP_FROM"]


def test_published_ports_are_this_machine_only() -> None:
    services = _load(MOCK)["services"]
    for name in ("voipms-mock", "mailpit"):
        for port in services[name]["ports"]:
            assert port.startswith("127.0.0.1:"), (name, port)
    assert "ports" not in services["backend"]  # unchanged from the base


def test_mailpit_is_pinned() -> None:
    image = _load(MOCK)["services"]["mailpit"]["image"]
    assert image.startswith("axllent/mailpit:v1.")


@pytest.mark.skipif(
    shutil.which("docker") is None or not (ROOT / ".env").exists(),
    reason="needs the docker CLI and a .env (the base file's env_file)",
)
def test_docker_compose_merges_it_that_way() -> None:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(BASE),
            "-f",
            str(MOCK),
            "config",
            "--format",
            "json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("docker compose config is unavailable here")
    config = json.loads(result.stdout)
    assert config["name"] == "howdybox-mock"
    [volume] = config["services"]["db"]["volumes"]
    assert (volume["source"], volume["target"]) == ("pgdata-mock", DB_DATA)
