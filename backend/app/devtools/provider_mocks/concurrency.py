"""A lock that works from whichever event loop is running.

A world is used from pytest's loop, from ``TestClient``'s portal loop and from
uvicorn's loop; an ``asyncio.Lock`` binds to the first loop that waits on it.
``LoopLock`` makes a fresh lock when the running loop changes.

It orders calls within one loop only; it does not exclude calls from two
loops in different threads at once. That is enough here: the engine never
awaits while holding it, so each call's work on the world runs whole.
"""

import asyncio


class LoopLock:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock: asyncio.Lock | None = None

    def get(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._loop = loop
            self._lock = asyncio.Lock()
        return self._lock
