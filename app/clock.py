"""The application clock. Every rule that depends on the date reads it (D9)."""

from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def clinic_now(clock: Clock, timezone: str, today: date | None) -> datetime:
    """The current time in the clinic's zone.

    The clinic row can hold a date to treat as today: the example data sets it to
    12 March 2026. Then the date is pinned and the time of day stays real, so calls
    still arrive one after the other.
    """
    now = clock.now().astimezone(ZoneInfo(timezone))
    if today is None:
        return now
    return datetime.combine(today, now.timetz())
