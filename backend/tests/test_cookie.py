from unittest.mock import MagicMock, patch

import pytest
from starlette.responses import Response

from app.cookie import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookie,
    clear_refresh_cookie,
    set_auth_cookie,
    set_refresh_cookie,
)


@pytest.fixture
def response():
    return MagicMock(spec=Response)


class TestSetAuthCookie:
    def test_httponly(self, response):
        set_auth_cookie(response, "tok")
        kw = response.set_cookie.call_args
        assert kw.kwargs.get("httponly") or kw[1].get("httponly")

    @patch("app.cookie.settings")
    def test_secure_flag_true(self, mock_settings, response):
        mock_settings.secure_cookies = True
        set_auth_cookie(response, "tok")
        kw = response.set_cookie.call_args
        assert kw.kwargs.get("secure") or kw[1].get("secure")

    @patch("app.cookie.settings")
    def test_secure_flag_false(self, mock_settings, response):
        mock_settings.secure_cookies = False
        set_auth_cookie(response, "tok")
        kw = response.set_cookie.call_args
        assert not (kw.kwargs.get("secure") or kw[1].get("secure"))

    def test_samesite_lax(self, response):
        set_auth_cookie(response, "tok")
        kw = response.set_cookie.call_args
        samesite = kw.kwargs.get("samesite") or kw[1].get("samesite")
        assert samesite == "lax"

    def test_max_age_set(self, response):
        set_auth_cookie(response, "tok")
        kw = response.set_cookie.call_args
        max_age = kw.kwargs.get("max_age") or kw[1].get("max_age")
        assert max_age is not None and max_age > 0


class TestSetRefreshCookie:
    def test_path_is_auth(self, response):
        set_refresh_cookie(response, "rtok")
        kw = response.set_cookie.call_args
        path = kw.kwargs.get("path") or kw[1].get("path")
        assert path == "/auth"

    def test_max_age_7_days(self, response):
        set_refresh_cookie(response, "rtok")
        kw = response.set_cookie.call_args
        max_age = kw.kwargs.get("max_age") or kw[1].get("max_age")
        assert max_age == 7 * 24 * 3600

    def test_httponly(self, response):
        set_refresh_cookie(response, "rtok")
        kw = response.set_cookie.call_args
        assert kw.kwargs.get("httponly") or kw[1].get("httponly")


class TestClearCookies:
    def test_clear_auth_cookie(self, response):
        clear_auth_cookie(response)
        response.delete_cookie.assert_called_once()
        kw = response.delete_cookie.call_args
        key = kw.kwargs.get("key") or kw[1].get("key") or kw[0][0]
        assert key == ACCESS_COOKIE_NAME

    def test_clear_refresh_cookie(self, response):
        clear_refresh_cookie(response)
        response.delete_cookie.assert_called_once()
        kw = response.delete_cookie.call_args
        key = kw.kwargs.get("key") or kw[1].get("key") or kw[0][0]
        assert key == REFRESH_COOKIE_NAME
