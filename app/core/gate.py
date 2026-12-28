"""Lets a few through at once. Whoever is urgent goes first, then whoever came first."""

import heapq
import itertools
import threading
from collections.abc import Iterator
from contextlib import contextmanager


class Gate:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._numbers = itertools.count()
        self._line: list[tuple[bool, int]] = []
        self._inside = 0

    @contextmanager
    def turn(self, places: int, urgent: bool) -> Iterator[None]:
        with self._changed:
            me = (not urgent, next(self._numbers))
            heapq.heappush(self._line, me)
            self._changed.wait_for(lambda: self._inside < places and self._line[0] == me)
            heapq.heappop(self._line)
            self._inside += 1
            self._changed.notify_all()  # there may be room for the next one too
        try:
            yield
        finally:
            with self._changed:
                self._inside -= 1
                self._changed.notify_all()
