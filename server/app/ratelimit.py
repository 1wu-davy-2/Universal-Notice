"""In-memory sliding-window rate limiter (single process)."""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque

_SWEEP_EVERY = 1024


class SlidingWindowLimiter:
    """Allow at most ``limit`` events per key within ``window_seconds``."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = max(1, int(limit))
        self.window = float(window_seconds)
        self._events: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()
        self._calls = 0

    def _live(self, key: str, now: float) -> deque[float]:
        dq = self._events.get(key)
        if not dq:
            return deque()
        cutoff = now - self.window
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if not dq:
            self._events.pop(key, None)
        return dq

    def _retry_after(self, dq: deque[float], now: float) -> int:
        # The oldest event still inside the window must expire before a new slot opens.
        return max(1, math.ceil(dq[0] + self.window - now))

    def _maybe_sweep(self, now: float) -> None:
        self._calls += 1
        if self._calls % _SWEEP_EVERY != 0:
            return
        for key in list(self._events.keys()):
            if not self._live(key, now):
                self._events.pop(key, None)

    async def peek(self, key: str) -> tuple[bool, int]:
        """Check without consuming a slot. Returns ``(allowed, retry_after_seconds)``."""
        async with self._lock:
            now = time.monotonic()
            self._maybe_sweep(now)
            dq = self._live(key, now)
            if len(dq) < self.limit:
                return True, 0
            return False, self._retry_after(dq, now)

    async def record(self, key: str) -> None:
        """Record an event (e.g. a failed login) without checking the limit."""
        async with self._lock:
            now = time.monotonic()
            dq = self._live(key, now)
            dq.append(now)
            self._events[key] = dq

    async def allow(self, key: str) -> tuple[bool, int]:
        """Consume a slot if available. Returns ``(allowed, retry_after_seconds)``."""
        async with self._lock:
            now = time.monotonic()
            self._maybe_sweep(now)
            dq = self._live(key, now)
            if len(dq) >= self.limit:
                return False, self._retry_after(dq, now)
            dq.append(now)
            self._events[key] = dq
            return True, 0

    async def reset(self, key: str) -> None:
        async with self._lock:
            self._events.pop(key, None)

    async def reset_all(self) -> None:
        async with self._lock:
            self._events.clear()
