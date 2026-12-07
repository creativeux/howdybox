import hashlib

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)


class KeyedRateLimit:
    """A rate limit on a value from the request body (an email address, say),
    which slowapi's per-route key functions cannot see.

    In memory, like ``limiter`` (CD-010): it resets on restart and is not
    shared across workers. Keys are hashed, so the store never holds the raw
    value.
    """

    def __init__(self, namespace: str, rate: str) -> None:
        self._namespace = namespace
        self._rate = parse(rate)
        self._storage = MemoryStorage()
        self._window = MovingWindowRateLimiter(self._storage)

    def hit(self, key: str) -> bool:
        """Count one attempt for ``key``; False when over the limit."""
        digest = hashlib.sha256(key.encode()).hexdigest()
        return self._window.hit(self._rate, self._namespace, digest)

    def reset(self) -> None:
        self._storage.reset()


# "Forgot password?": at most this many reset emails per address.
password_reset_email_limit = KeyedRateLimit("password_reset_email", "3/hour")
