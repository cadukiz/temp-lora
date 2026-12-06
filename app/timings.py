"""Where the time of one request went. Reported in the `meta` of each response."""

from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter

from app.schemas.meta import TimingsMs


class Timings:
    def __init__(self) -> None:
        self._started = perf_counter()
        self._database = 0.0
        self.model_ms = 0

    @contextmanager
    def database(self) -> Iterator[None]:
        started = perf_counter()
        try:
            yield
        finally:
            self._database += perf_counter() - started

    def report(self) -> TimingsMs:
        return TimingsMs(
            total=round((perf_counter() - self._started) * 1000),
            database=round(self._database * 1000),
            model=self.model_ms,
        )
