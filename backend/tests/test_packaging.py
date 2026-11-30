"""WS2: core is an installable distribution with its migrations inside."""

import tomllib
from pathlib import Path

from packaging.requirements import Requirement

from app import __version__
from app.migrations import core_script_location

BACKEND = Path(__file__).resolve().parent.parent


def _pyproject() -> dict[str, object]:
    with (BACKEND / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


def _normalised(lines: list[str]) -> set[str]:
    return {str(Requirement(line)) for line in lines}


def test_declared_dependencies_match_requirements_txt() -> None:
    project = _pyproject()["project"]
    assert isinstance(project, dict)
    declared: list[str] = project["dependencies"]

    lines = (BACKEND / "requirements.txt").read_text().splitlines()
    pinned = [
        line.split("#", 1)[0].strip() for line in lines if line.split("#", 1)[0].strip()
    ]

    assert _normalised(declared) == _normalised(pinned)


def test_wheel_ships_app_package_and_migrations() -> None:
    data = _pyproject()
    build = data["build-system"]
    assert isinstance(build, dict)
    assert build["build-backend"] == "hatchling.build"

    wheel = data["tool"]["hatch"]["build"]["targets"]["wheel"]  # type: ignore[index]
    assert wheel["packages"] == ["app"]
    assert wheel["force-include"] == {"alembic": "app/alembic"}


def test_version_single_sourced() -> None:
    data = _pyproject()
    assert data["tool"]["hatch"]["version"]["path"] == "app/__init__.py"  # type: ignore[index]
    from app.main import app

    assert app.version == __version__


def test_core_script_location_in_source_checkout() -> None:
    location = core_script_location()
    assert location == BACKEND / "alembic"
    assert (location / "env.py").is_file()
