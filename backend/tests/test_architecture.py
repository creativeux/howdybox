"""Architecture test: no provider import outside the adapter (WS8a).

Fails the quality gate if a module under ``app/services/``, ``app/routers/``,
``app/models/``, ``app/providers/``, or the files ``app/repositories/protocols.py``
and ``app/dependencies.py`` imports from ``app.clients`` or a provider package
(a sub-package of ``app/repositories/``, e.g. ``app.repositories.voipms``).
Absolute and relative ``import`` / ``from … import`` are checked, and so are
``importlib.import_module`` / ``__import__`` calls with a literal module path.

The allow-list is module-level, one reason per entry. It may shrink, never
grow, without a spec (see backend-layered-architecture.md).
"""

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
APP = BACKEND / "app"
FIXTURE = Path(__file__).parent / "fixtures" / "architecture" / "forbidden_imports.py"

SCANNED_DIRS = ("services", "routers", "models", "providers")
SCANNED_FILES = ("repositories/protocols.py", "dependencies.py")

ALLOW_LIST: dict[str, str] = {
    "app/services/snapshot.py": (
        "snapshot exemption: raw VoIP.ms capture over the client"
    ),
    "app/models/snapshot.py": (
        "snapshot exemption: the stored report embeds VoIP.ms raw shapes"
    ),
    "app/providers/registry.py": ("composition root: registers the in-tree adapters"),
}


def _provider_packages() -> tuple[str, ...]:
    """``app.clients`` plus every provider package under ``app/repositories``."""
    repos = APP / "repositories"
    packages = sorted(
        f"app.repositories.{d.name}"
        for d in repos.iterdir()
        if d.is_dir() and (d / "__init__.py").exists()
    )
    return ("app.clients", *packages)


FORBIDDEN = _provider_packages()


@dataclass(frozen=True)
class Violation:
    line: int
    target: str


def _is_forbidden(module: str) -> bool:
    return any(module == f or module.startswith(f"{f}.") for f in FORBIDDEN)


def _resolve_relative(module_name: str, is_package: bool, level: int, name: str) -> str:
    parts = module_name.split(".")
    base = parts if is_package else parts[:-1]
    base = base[: len(base) - (level - 1)] if level > 1 else base
    return ".".join([*base, name] if name else base)


def find_violations(
    source: str, module_name: str, *, is_package: bool = False
) -> list[Violation]:
    """Every forbidden import in ``source`` (parsed as ``module_name``)."""
    found: list[Violation] = []
    for node in ast.walk(ast.parse(source)):
        targets: list[str] = []
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            base = (
                _resolve_relative(module_name, is_package, node.level, name)
                if node.level
                else name
            )
            # ``from app.repositories import voipms`` imports the package too.
            targets = [base, *(f"{base}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Call):
            func = node.func
            name = (
                func.attr
                if isinstance(func, ast.Attribute)
                else func.id
                if isinstance(func, ast.Name)
                else ""
            )
            if (
                name in {"import_module", "__import__"}
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                targets = [node.args[0].value]
        for target in targets:
            if _is_forbidden(target):
                found.append(Violation(node.lineno, target))
                break
    return found


def _scanned_modules() -> list[Path]:
    paths = [p for d in SCANNED_DIRS for p in sorted((APP / d).rglob("*.py"))]
    paths += [APP / f for f in SCANNED_FILES]
    return paths


def _module_name(path: Path) -> str:
    rel = path.relative_to(BACKEND).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _rel(path: Path) -> str:
    return path.relative_to(BACKEND).as_posix()


def test_no_provider_import_outside_the_adapter() -> None:
    offenders: list[str] = []
    for path in _scanned_modules():
        if _rel(path) in ALLOW_LIST:
            continue
        for v in find_violations(
            path.read_text(),
            _module_name(path),
            is_package=path.name == "__init__.py",
        ):
            offenders.append(f"{_rel(path)}:{v.line} imports {v.target}")
    assert not offenders, "Provider import outside the adapter:\n" + "\n".join(
        offenders
    )


def test_allow_list_entries_are_still_needed() -> None:
    """A stale entry fails, so the allow-list can only shrink."""
    for rel, reason in ALLOW_LIST.items():
        path = BACKEND / rel
        assert path.exists(), f"allow-listed {rel} no longer exists; remove it"
        assert reason
        assert find_violations(path.read_text(), _module_name(path)), (
            f"{rel} no longer imports a provider package; remove it from the allow-list"
        )


def test_no_router_is_allow_listed() -> None:
    assert not [p for p in ALLOW_LIST if p.startswith("app/routers/")]


def test_scan_covers_the_contract_modules() -> None:
    scanned = {_rel(p) for p in _scanned_modules()}
    for required in (
        "app/providers/base.py",
        "app/repositories/protocols.py",
        "app/dependencies.py",
        "app/services/wizard.py",
        "app/routers/diagnostics.py",
        "app/models/diagnostics.py",
    ):
        assert required in scanned
    assert "app.repositories.voipms" in FORBIDDEN


def test_checker_flags_the_fixture_module() -> None:
    """The checker proves itself on a module full of forbidden imports."""
    violations = find_violations(FIXTURE.read_text(), "app.services.fixture_module")
    flagged = {v.target for v in violations}
    assert len(violations) == 8, violations
    assert "app.clients.voipms" in flagged  # import / __import__ / relative
    assert "app.repositories.voipms.adapter" in flagged
    assert "app.repositories.voipms.cdr" in flagged  # importlib literal
    assert "app.repositories.voipms" in flagged  # from app.repositories import …


@pytest.mark.parametrize(
    "source",
    [
        "from app.repositories.protocols import CdrRepository",
        "from app.providers.base import BoundProvider",
        "import httpx",
        "from . import helpers",
        "importlib.import_module(name)",
    ],
)
def test_checker_allows_core_imports(source: str) -> None:
    assert find_violations(source, "app.services.fixture_module") == []
