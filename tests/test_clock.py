"""D9. Every rule that depends on the date reads one clock, and the clinic can pin its date."""

from datetime import UTC, date, datetime, timedelta

from app.clock import clinic_now


class FixedClock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


REAL = datetime(2026, 12, 5, 20, 30, 15, tzinfo=UTC)  # 15:30:15 in Bogota


def test_without_a_pinned_date_the_time_is_the_real_time_in_the_zone_of_the_clinic() -> None:
    now = clinic_now(FixedClock(REAL), "America/Bogota", None)

    assert now == REAL
    assert now.utcoffset() == timedelta(hours=-5)
    assert now.isoformat() == "2026-12-05T15:30:15-05:00"


def test_a_pinned_date_replaces_the_date_and_keeps_the_time_of_day() -> None:
    """The time of day stays real, so two calls still arrive one after the other."""
    now = clinic_now(FixedClock(REAL), "America/Bogota", date(2026, 3, 12))

    assert now.isoformat() == "2026-03-12T15:30:15-05:00"


def test_the_pinned_date_is_the_local_date_not_the_date_in_utc() -> None:
    late_evening = datetime(2026, 12, 6, 3, 0, tzinfo=UTC)  # 22:00 on 5 December in Bogota

    now = clinic_now(FixedClock(late_evening), "America/Bogota", date(2026, 3, 12))

    assert now.isoformat() == "2026-03-12T22:00:00-05:00"
