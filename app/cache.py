"""A small in-memory cache with an expiry time (the free map servers ask us not to repeat queries)."""
import threading
import time


class TTLCache:
    """Stores (restaurants, stats) pairs. get() returns fresh copies, so callers can edit them safely."""

    def __init__(self, ttl_seconds: float = 30 * 60, max_items: int = 200):
        self.ttl_seconds = ttl_seconds
        self.max_items = max_items
        self._items: dict[tuple, tuple[float, tuple[list[dict], dict]]] = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._items.get(key)
            if hit and time.monotonic() - hit[0] < self.ttl_seconds:
                rows, stats = hit[1]
                return [dict(item) for item in rows], dict(stats)
            self._items.pop(key, None)
        return None

    def set(self, key, value):
        with self._lock:
            if len(self._items) >= self.max_items:
                self._items.pop(next(iter(self._items)))          # drop the oldest entry
            rows, stats = value
            self._items[key] = (time.monotonic(), ([dict(item) for item in rows], dict(stats)))

    def clear(self):
        with self._lock:
            self._items.clear()
