"""Loads `clinic.json` into the database. Loading it twice changes nothing."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Appointment,
    Base,
    Client,
    Clinic,
    Direction,
    Invoice,
    Message,
    Pet,
    StaffNote,
)


async def load_clinic_data(
    session: AsyncSession, data: dict[str, Any], automatic_openings: tuple[str, ...]
) -> None:
    """Insert or update every row of the file, by its id.

    Times in the file have no zone. They are the clinic's local times, so each one
    gets the clinic's zone here, once, and is stored with it.
    """
    zone = ZoneInfo(data["clinic"]["timezone"])

    def local(value: str) -> datetime:
        return datetime.fromisoformat(value).replace(tzinfo=zone)

    clinic = Clinic(
        id=1,
        name=data["clinic"]["name"],
        timezone=data["clinic"]["timezone"],
        today=date.fromisoformat(data["today"]),
    )
    clients = [
        Client(
            id=c["id"],
            name=c["name"],
            phone=c["phone"],
            client_since=date.fromisoformat(c["client_since"]),
        )
        for c in data["clients"]
    ]
    pets = [
        Pet(
            id=p["id"],
            client_id=p["client_id"],
            name=p["name"],
            species=p["species"],
            status=p["status"],
            status_date=date.fromisoformat(p["status_date"]) if p.get("status_date") else None,
        )
        for p in data["pets"]
    ]
    appointments = [
        Appointment(
            id=a["id"],
            pet_id=a["pet_id"],
            scheduled_at=local(f"{a['date']}T{a['time']}"),
            reason=a["reason"],
            status=a["status"],
            cancelled_at=local(a["cancelled_at"]) if a.get("cancelled_at") else None,
            cancelled_by=a.get("cancelled_by"),
        )
        for a in data["appointments"]
    ]
    invoices = [
        Invoice(
            id=i["id"],
            client_id=i["client_id"],
            issued=date.fromisoformat(i["issued"]),
            total_cents=i["total_cents"],
            paid_cents=i["paid_cents"],
        )
        for i in data["invoices"]
    ]
    notes = [
        StaffNote(id=n["id"], client_id=n["client_id"], visibility=n["visibility"], body=n["text"])
        for n in data["staff_notes"]
    ]
    messages = [
        Message(
            id=m["id"],
            client_id=m["client_id"],
            direction=m["direction"],
            sent_at=local(m["sent_at"]),
            body=m["text"],
            automated=m["direction"] == Direction.OUTBOUND
            and m["text"].startswith(automatic_openings),
        )
        for m in data["messages"]
    ]
    # Parents first, with a flush after each table, so a foreign key always finds its row.
    tables: list[Sequence[Base]] = [
        [clinic],
        clients,
        pets,
        appointments,
        invoices,
        notes,
        messages,
    ]
    for rows in tables:
        for row in rows:
            await session.merge(row)
        await session.flush()
