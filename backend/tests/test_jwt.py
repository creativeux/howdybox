import uuid
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest

from app.jwt import ALGORITHM, create_access_token, decode_access_token


@pytest.fixture(autouse=True)
def _set_jwt_secret(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("SESSION_SECRET", secret)
    from app.config import Settings

    monkeypatch.setattr("app.jwt.settings", Settings())


class TestCreateAccessToken:
    def test_round_trip(self):
        uid = uuid.uuid4()
        token = create_access_token(uid)
        payload = decode_access_token(token)
        assert payload["sub"] == str(uid)

    def test_contains_exp_and_iat(self):
        token = create_access_token(uuid.uuid4())
        payload = decode_access_token(token)
        assert "exp" in payload
        assert "iat" in payload


class TestDecodeAccessToken:
    def test_expired_token_raises(self):
        secret = "x" * 48
        payload = {
            "sub": str(uuid.uuid4()),
            "exp": datetime.now(UTC) - timedelta(hours=1),
            "iat": datetime.now(UTC) - timedelta(hours=2),
        }
        token = pyjwt.encode(payload, secret, algorithm=ALGORITHM)
        with pytest.raises(pyjwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_wrong_secret_raises(self):
        payload = {
            "sub": str(uuid.uuid4()),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        token = pyjwt.encode(payload, "wrong-secret" * 3, algorithm="HS256")
        with pytest.raises(pyjwt.InvalidSignatureError):
            decode_access_token(token)

    def test_algorithm_confusion_rejected(self):
        """Token signed with HS384 should be rejected (only HS256 allowed)."""
        secret = "x" * 48
        payload = {
            "sub": str(uuid.uuid4()),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        token = pyjwt.encode(payload, secret, algorithm="HS384")
        with pytest.raises(pyjwt.InvalidAlgorithmError):
            decode_access_token(token)
