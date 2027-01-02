import threading
import time

from fastapi import HTTPException

WINDOW = 15 * 60
MAX_ATTEMPTS = 5


class Attempts:
    """Failed logins per user and address. The portal runs as one process."""

    def __init__(self):
        self._seen: dict[tuple, list[float]] = {}
        self._lock = threading.Lock()

    def take(self, key: tuple) -> None:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._seen.get(key, []) if now - t < WINDOW]
            if len(recent) >= MAX_ATTEMPTS:
                raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
            self._seen[key] = recent + [now]

    def clear(self, key: tuple) -> None:
        with self._lock:
            self._seen.pop(key, None)


attempts = Attempts()
