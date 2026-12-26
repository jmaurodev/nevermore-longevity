"""Tells open dashboards that something changed, so that they need not keep asking.

Only the kind of change is sent. The dashboard then gets the data from the API as usual, where
the login is checked and the audit trail is written.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Literal, get_args

type Topic = Literal["status", "messages", "system"]
TOPICS: frozenset[Topic] = frozenset(get_args(Topic.__value__))
# How often to check that a dashboard is still signed in while nothing happens.
CHECK_INTERVAL = 15


class _Listener:
    def __init__(self) -> None:
        # Everything counts as changed at first: a dashboard that reconnects missed events.
        self.pending: set[Topic] = set(TOPICS)
        self.wake = asyncio.Event()
        self.wake.set()


class Changes:
    def __init__(self) -> None:
        self._listeners: set[_Listener] = set()
        self._closed = False

    def notify(self, topic: Topic) -> None:
        for listener in self._listeners:
            listener.pending.add(topic)
            listener.wake.set()

    def close(self) -> None:
        """End all streams. The server waits for open ones before it shuts down."""
        self._closed = True
        for listener in tuple(self._listeners):
            listener.wake.set()

    async def listen(self, allowed: Callable[[], Awaitable[bool]]) -> AsyncIterator[list[Topic]]:
        """Yield what changed, until `allowed` says no or the server shuts down.

        Changes that come faster than they are read are combined.
        """
        listener = _Listener()
        self._listeners.add(listener)
        try:
            while True:
                try:
                    async with asyncio.timeout(CHECK_INTERVAL):
                        await listener.wake.wait()
                except TimeoutError:
                    pass
                if self._closed or not await allowed():
                    return
                listener.wake.clear()
                topics, listener.pending = sorted(listener.pending), set()
                if topics:
                    yield topics
        finally:
            self._listeners.discard(listener)
