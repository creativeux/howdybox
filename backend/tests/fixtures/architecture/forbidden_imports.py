# ruff: noqa
# type: ignore
"""Self-test fixture for tests/test_architecture.py — never imported.

Read as text and checked as if it were ``app/services/fixture_module.py``.
Every statement below is a forbidden provider import the checker must flag.
"""

import importlib

import app.clients.voipms
from app.clients.voipms import VoipMsClient
from app.repositories.voipms.adapter import VoipMsAdapter
from app.repositories import voipms
from ..clients import voipms as relative_client
from ..repositories.voipms import wizard

importlib.import_module("app.repositories.voipms.cdr")
__import__("app.clients.voipms")

# Allowed: core modules, which the checker must not flag.
from app.repositories.protocols import CdrRepository
from app.providers.base import BoundProvider
