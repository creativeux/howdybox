"""Tests for the CSRF header middleware."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from app.middleware import CSRFHeaderMiddleware

_app = FastAPI()
_app.add_middleware(CSRFHeaderMiddleware)


@_app.get("/safe")
def safe_get():
    return {"ok": True}


@_app.post("/unsafe")
def unsafe_post():
    return {"ok": True}


@_app.put("/unsafe-put")
def unsafe_put():
    return {"ok": True}


@_app.delete("/unsafe-delete")
def unsafe_delete():
    return JSONResponse(status_code=204, content=None)


@_app.patch("/unsafe-patch")
def unsafe_patch():
    return {"ok": True}


test_client = TestClient(_app)


class TestCSRFHeaderMiddleware:
    def test_get_without_header_passes(self):
        resp = test_client.get("/safe")
        assert resp.status_code == 200

    def test_post_without_header_returns_403(self):
        resp = test_client.post("/unsafe")
        assert resp.status_code == 403
        assert "X-Requested-With" in resp.json()["detail"]

    def test_post_with_header_passes(self):
        resp = test_client.post(
            "/unsafe",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status_code == 200

    def test_put_without_header_returns_403(self):
        resp = test_client.put("/unsafe-put")
        assert resp.status_code == 403

    def test_put_with_header_passes(self):
        resp = test_client.put(
            "/unsafe-put",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status_code == 200

    def test_delete_without_header_returns_403(self):
        resp = test_client.delete("/unsafe-delete")
        assert resp.status_code == 403

    def test_delete_with_header_passes(self):
        resp = test_client.delete(
            "/unsafe-delete",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status_code == 204

    def test_patch_without_header_returns_403(self):
        resp = test_client.patch("/unsafe-patch")
        assert resp.status_code == 403

    def test_patch_with_header_passes(self):
        resp = test_client.patch(
            "/unsafe-patch",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status_code == 200

    def test_wrong_header_value_returns_403(self):
        resp = test_client.post(
            "/unsafe",
            headers={"X-Requested-With": "WrongValue"},
        )
        assert resp.status_code == 403
