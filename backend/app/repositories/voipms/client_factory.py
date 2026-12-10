"""The one place VoIP.ms clients are made.

The adapter and the wizard repository build their clients through
``make_client``. A local provider mock or a test points every client the app
builds at somewhere other than VoIP.ms by registering a factory, instead of
patching the modules that build them (extension-architecture.md: register,
never monkeypatch; ``reset_client_factory`` for tests).
"""

from collections.abc import Callable

from app.clients.voipms import VoipMsClient

ClientFactory = Callable[[str, str], VoipMsClient]


def _real_client(username: str, password: str) -> VoipMsClient:
    return VoipMsClient(username, password)


_factory: ClientFactory = _real_client


def make_client(username: str, password: str) -> VoipMsClient:
    """A client for these credentials (the real one unless a factory is set)."""
    return _factory(username, password)


def set_client_factory(factory: ClientFactory) -> ClientFactory:
    """Use ``factory`` from now on; returns the one it replaces, so a
    caller can put it back."""
    global _factory
    previous = _factory
    _factory = factory
    return previous


def reset_client_factory() -> None:
    global _factory
    _factory = _real_client
