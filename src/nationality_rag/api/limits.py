"""In-memory request limits, to stop one visitor using up the free-tier quota.

Counts reset when the server restarts and are per server process.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

_DAY = 24 * 60 * 60


class RateLimiter:
    def __init__(
        self, *, per_minute: int, per_day_total: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._per_minute = per_minute
        self._per_day_total = per_day_total
        self._clock = clock
        self._by_client: dict[str, deque[float]] = defaultdict(deque)
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, client: str) -> bool:
        with self._lock:
            now = self._clock()
            recent = self._by_client[client]
            while recent and now - recent[0] >= 60:
                recent.popleft()
            while self._all and now - self._all[0] >= _DAY:
                self._all.popleft()
            if len(recent) >= self._per_minute or len(self._all) >= self._per_day_total:
                return False
            recent.append(now)
            self._all.append(now)
            return True
