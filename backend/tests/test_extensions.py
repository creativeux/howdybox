"""WS2: app factory + extension protocol + discovery."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from starlette.responses import Response

import app.main as main_module
from app import entry_points as entry_points_module
from app.config import Settings
from app.extensions import (
    ENTRY_POINT_GROUP,
    ExtensionLoadError,
    HowdyBoxExtension,
    load_configured_extensions,
    load_extensions,
)
from app.main import create_app


class DummyError(Exception):
    pass


@dataclass
class DummyExtension:
    """Registers a router, middleware, exception handler and lifespan."""

    name: str = "dummy"
    events: list[str] = field(default_factory=list)

    def register(self, app: FastAPI) -> None:
        @asynccontextmanager
        async def lifespan(_: FastAPI) -> AsyncIterator[None]:
            self.events.append("startup")
            yield
            self.events.append("shutdown")

        router = APIRouter(lifespan=lifespan)

        @router.get("/api/dummy")
        def dummy() -> dict[str, str]:
            return {"extension": "dummy"}

        @router.get("/api/dummy/boom")
        def boom() -> dict[str, str]:
            raise DummyError

        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=418, content={"detail": "dummy"})

        async def tag(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            response = await call_next(request)
            response.headers["X-Dummy-Extension"] = "1"
            return response

        app.include_router(router)
        app.add_exception_handler(DummyError, handle)
        app.middleware("http")(tag)


@dataclass
class _FakeEntryPoint:
    name: str
    value: str
    target: object
    group: str = ENTRY_POINT_GROUP

    def load(self) -> object:
        if isinstance(self.target, Exception):
            raise self.target
        return self.target


def _install(monkeypatch: pytest.MonkeyPatch, *eps: _FakeEntryPoint) -> None:
    def fake_entry_points(*, group: str) -> list[_FakeEntryPoint]:
        assert group == ENTRY_POINT_GROUP
        return list(eps)

    monkeypatch.setattr(entry_points_module, "entry_points", fake_entry_points)


# --- create_app -----------------------------------------------------------


class TestCreateApp:
    def test_extension_router_middleware_handler_and_lifespan_live(self) -> None:
        ext = DummyExtension()
        app = create_app((ext,))

        with TestClient(app) as client:
            ok = client.get("/api/dummy")
            assert ok.status_code == 200
            assert ok.json() == {"extension": "dummy"}
            assert ok.headers["X-Dummy-Extension"] == "1"

            boom = client.get("/api/dummy/boom")
            assert boom.status_code == 418
            assert boom.json() == {"detail": "dummy"}
            assert ext.events == ["startup"]
        assert ext.events == ["startup", "shutdown"]
        assert app.state.extensions == ("dummy",)

    def test_all_absent_without_extensions(self) -> None:
        app = create_app()
        client = TestClient(app)

        resp = client.get("/api/dummy")
        assert resp.status_code == 404
        assert "X-Dummy-Extension" not in resp.headers
        assert DummyError not in app.exception_handlers
        assert app.state.extensions == ()

    def test_extension_middleware_wraps_core_middleware(self) -> None:
        # The CSRF middleware (core) rejects this POST before routing; the
        # extension's header still appears, so extension middleware is outside.
        client = TestClient(create_app((DummyExtension(),)))

        resp = client.post("/api/v1/wizard/start")
        assert resp.status_code == 403
        assert resp.headers["X-Dummy-Extension"] == "1"

    def test_extension_routes_registered_after_core_routes(self) -> None:
        app = create_app((DummyExtension(),))
        paths = list(app.openapi()["paths"])

        assert paths.index("/api/dummy") > paths.index("/api/health")
        assert paths[-2:] == ["/api/dummy", "/api/dummy/boom"]

    def test_extensions_register_in_order(self) -> None:
        order: list[str] = []

        @dataclass
        class Recording:
            name: str

            def register(self, app: FastAPI) -> None:
                order.append(self.name)

        app = create_app((Recording("first"), Recording("second")))
        assert order == ["first", "second"]
        assert app.state.extensions == ("first", "second")

    def test_duplicate_extension_name_rejected(self) -> None:
        with pytest.raises(ExtensionLoadError, match="enabled twice"):
            create_app((DummyExtension(), DummyExtension()))

    @pytest.mark.parametrize("name", ["", "Cloud", "1cloud", "cl-oud", "a" * 33])
    def test_invalid_slug_rejected(self, name: str) -> None:
        with pytest.raises(ExtensionLoadError, match="Invalid extension name"):
            create_app((DummyExtension(name=name),))

    def test_non_extension_rejected(self) -> None:
        with pytest.raises(ExtensionLoadError, match="not a HowdyBox extension"):
            create_app((object(),))  # type: ignore[arg-type]

    def test_default_module_app_is_plain_core_app(self) -> None:
        # The suite's `app.main.app` is create_app() output with no
        # extensions, and has exactly the routes of a fresh create_app().
        def signature(app: FastAPI) -> dict[str, list[str]]:
            return {path: sorted(ops) for path, ops in app.openapi()["paths"].items()}

        assert main_module.app.state.extensions == ()
        assert signature(main_module.app) == signature(create_app())

    def test_dummy_satisfies_protocol(self) -> None:
        assert isinstance(DummyExtension(), HowdyBoxExtension)


# --- configuration --------------------------------------------------------


def _settings(monkeypatch: pytest.MonkeyPatch, value: str | None) -> Settings:
    if value is None:
        monkeypatch.delenv("ENABLED_EXTENSIONS", raising=False)
    else:
        monkeypatch.setenv("ENABLED_EXTENSIONS", value)
    return Settings(testing=True, _env_file=None)  # type: ignore[call-arg]


class TestEnabledExtensionsSetting:
    def test_default_is_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert _settings(monkeypatch, None).enabled_extensions == []

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("cloud", ["cloud"]),
            ("cloud, analytics", ["cloud", "analytics"]),
            ('["cloud", "analytics"]', ["cloud", "analytics"]),
            ("", []),
        ],
    )
    def test_parses_comma_list_and_json(
        self, monkeypatch: pytest.MonkeyPatch, raw: str, expected: list[str]
    ) -> None:
        assert _settings(monkeypatch, raw).enabled_extensions == expected


# --- discovery ------------------------------------------------------------


class TestDiscovery:
    def test_unknown_extension_fails_startup(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch)
        settings = _settings(monkeypatch, "nonexistent")

        with pytest.raises(ExtensionLoadError, match="unknown extension.*nonexistent"):
            load_configured_extensions(settings)

    def test_unknown_extension_with_real_entry_points(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # No monkeypatching of entry points: the real environment has none.
        settings = _settings(monkeypatch, "nonexistent")
        with pytest.raises(ExtensionLoadError, match="nonexistent"):
            load_configured_extensions(settings)

    def test_empty_config_loads_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def explode(*, group: str) -> list[_FakeEntryPoint]:
            raise AssertionError("entry points must not be scanned")

        monkeypatch.setattr(entry_points_module, "entry_points", explode)
        assert load_extensions([]) == ()

    def test_installed_but_not_enabled_is_not_loaded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        loaded: list[str] = []

        def factory() -> DummyExtension:
            loaded.append("other")
            return DummyExtension(name="other")

        _install(
            monkeypatch,
            _FakeEntryPoint("dummy", "pkg:Dummy", DummyExtension),
            _FakeEntryPoint("other", "pkg:Other", factory),
        )

        result = load_extensions(["dummy"])
        assert [e.name for e in result] == ["dummy"]
        assert loaded == []

    def test_enabled_extension_resolved_via_entry_point(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, _FakeEntryPoint("dummy", "pkg:Dummy", DummyExtension))
        settings = _settings(monkeypatch, "dummy")

        app = create_app(load_configured_extensions(settings))

        assert app.state.extensions == ("dummy",)
        assert TestClient(app).get("/api/dummy").status_code == 200

    def test_entry_point_name_must_match_extension_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, _FakeEntryPoint("cloud", "pkg:Dummy", DummyExtension))
        with pytest.raises(ExtensionLoadError, match="must equal"):
            load_extensions(["cloud"])

    def test_ambiguous_entry_point_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(
            monkeypatch,
            _FakeEntryPoint("dummy", "a:Dummy", DummyExtension),
            _FakeEntryPoint("dummy", "b:Dummy", DummyExtension),
        )
        with pytest.raises(ExtensionLoadError, match="more than one"):
            load_extensions(["dummy"])

    def test_import_failure_wrapped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(
            monkeypatch,
            _FakeEntryPoint("dummy", "pkg:Dummy", ImportError("secret path")),
        )
        with pytest.raises(ExtensionLoadError, match="failed to load") as info:
            load_extensions(["dummy"])
        assert isinstance(info.value.__cause__, ImportError)

    def test_entry_point_returning_non_extension_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, _FakeEntryPoint("dummy", "pkg:Dummy", dict))
        with pytest.raises(ExtensionLoadError, match="did not return"):
            load_extensions(["dummy"])
