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
import os
import subprocess
import sys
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


# --- provider mocks (app/devtools) and how VoIP.ms clients are made -------------
#
# The provider mock ships inside ``app`` so a deployment can extend it, but the
# application never uses it: nothing outside ``app/devtools`` imports it, and it
# never builds the app's settings (so the mock runs without the app's secrets).
# The app makes every VoIP.ms client through one factory, which is how tests
# and a local mock reach it: no test patches ``VoipMsClient`` where it is
# used, and no second client-shaped fake of VoIP.ms is kept beside the mock.

DEVTOOLS = APP / "devtools"
TESTS = BACKEND / "tests"


def _imported_modules(path: Path) -> list[tuple[int, str]]:
    module_name = _module_name(path)
    is_package = path.name == "__init__.py"
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            base = (
                _resolve_relative(module_name, is_package, node.level, name)
                if node.level
                else name
            )
            found.append((node.lineno, base))
            found += [(node.lineno, f"{base}.{alias.name}") for alias in node.names]
    return found


def _under(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


def test_the_application_never_imports_devtools() -> None:
    offenders = [
        f"{_rel(path)}:{line} imports {target}"
        for path in sorted(APP.rglob("*.py"))
        if not path.is_relative_to(DEVTOOLS)
        for line, target in _imported_modules(path)
        if _under(target, "app.devtools")
    ]
    assert not offenders, "\n".join(offenders)


def test_devtools_never_imports_the_apps_settings() -> None:
    offenders = [
        f"{_rel(path)}:{line} imports {target}"
        for path in sorted(DEVTOOLS.rglob("*.py"))
        for line, target in _imported_modules(path)
        if _under(target, "app.config") or _under(target, "app.main")
    ]
    assert not offenders, "\n".join(offenders)


def test_the_mock_loads_without_building_settings() -> None:
    """Transitively too: importing the mock and its test helpers never
    imports ``app.config`` (whose import builds ``Settings()``)."""
    code = (
        "import sys\n"
        "import app.devtools.provider_mocks.engine\n"
        "import app.devtools.provider_mocks.voipms.testing\n"
        "assert 'app.config' not in sys.modules, sorted(sys.modules)\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("JWT_SECRET",)}
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**env, "PYTHONPATH": str(BACKEND)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]


CLIENT_FACTORY = APP / "repositories" / "voipms" / "client_factory.py"
MOCK_TESTING = DEVTOOLS / "provider_mocks" / "voipms" / "testing.py"


def test_voipms_clients_are_made_only_by_the_factory() -> None:
    offenders: list[str] = []
    for path in sorted(APP.rglob("*.py")):
        if path in (CLIENT_FACTORY, MOCK_TESTING):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "VoipMsClient"
            ):
                offenders.append(f"{_rel(path)}:{node.lineno}")
    assert not offenders, "Build VoIP.ms clients with make_client:\n" + "\n".join(
        offenders
    )


def _test_modules() -> list[Path]:
    return sorted(TESTS.rglob("*.py"))


def test_no_test_patches_voipms_client_where_it_is_used() -> None:
    """Such a patch stops intercepting when construction moves (and an
    ``assert_not_called`` would then pass without testing anything). Use
    ``set_client_factory`` or ``use_world``."""
    offenders = [
        f"{_rel(path)}:{line}"
        for path in _test_modules()
        for line in _client_patch_targets(path.read_text())
    ]
    assert not offenders, "\n".join(offenders)


def _client_patch_targets(source: str) -> list[int]:
    """Lines with a dotted path to ``VoipMsClient`` (a ``patch`` target)."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and "." in node.value
        and node.value.rsplit(".", 1)[1] == "VoipMsClient"
    ]


def test_the_patch_check_flags_a_patch() -> None:
    source = 'patch("app.repositories.voipms.adapter.VoipMsClient")\n'
    assert _client_patch_targets(source) == [1]
    assert _client_patch_targets('MagicMock(name="VoipMsClient")') == []


def _client_method_names() -> set[str]:
    from app.clients.voipms import VoipMsClient

    return {
        name
        for name, value in vars(VoipMsClient).items()
        if not name.startswith("_") and callable(value) and name != "close"
    }


def test_no_second_client_shaped_fake_of_voipms() -> None:
    """VoIP.ms behaviour lives once, in the provider mock. A class that
    reimplements the client's methods is a second copy that can drift."""
    methods = _client_method_names()
    offenders: list[str] = []
    for path in _test_modules():
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.ClassDef):
                continue
            defined = {
                item.name
                for item in node.body
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
            }
            if len(defined & methods) >= 3:
                offenders.append(f"{_rel(path)}:{node.lineno} {node.name}")
    assert not offenders, "Use the provider mock instead:\n" + "\n".join(offenders)


def test_the_client_method_scan_sees_the_client() -> None:
    names = _client_method_names()
    assert {"get_balance", "order_did", "e911_info"} <= names
    assert "close" not in names
