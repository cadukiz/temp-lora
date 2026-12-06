"""The clinic's current time, read from its row and the application clock."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app import queries
from app.clock import Clock, clinic_now


async def now_at_the_clinic(session: AsyncSession, clock: Clock) -> datetime:
    """The current time in the clinic's zone. Its `tzinfo` is that zone.

    With no clinic loaded there is no zone to use, so the time is given in UTC.
    """
    clinic = await queries.get_clinic(session)
    if clinic is None:
        return clinic_now(clock, "UTC", None)
    return clinic_now(clock, clinic.timezone, clinic.today)
