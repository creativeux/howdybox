import uuid
from datetime import UTC, datetime, timedelta
from typing import TypedDict

import jwt

from app.config import settings

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60


class TokenPayload(TypedDict):
    sub: str
    exp: int
    iat: int


def create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "iat": now,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> TokenPayload:
    return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])  # type: ignore[return-value]
