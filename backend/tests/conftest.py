import uuid

import pytest

from app.dependencies import get_current_user_id
from app.main import app

TEST_USER_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture(autouse=True)
def _override_auth():
    """Override auth dependency for all tests so authenticated endpoints work."""
    app.dependency_overrides[get_current_user_id] = lambda: TEST_USER_ID
    yield
    app.dependency_overrides.pop(get_current_user_id, None)
