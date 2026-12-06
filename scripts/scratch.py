"""A scratch database for the evals and the benchmark.

They never touch the data of the running application: each gets a database of
its own, next to the configured one, made new at every run.
"""

import asyncio
import os
import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

SUFFIX = "_scratch"


def scratch_database(database_url: str, name: str) -> str:
    """Make an empty database called `<database>_<name>_scratch`, apply every
    migration, and return its URL."""
    url = make_url(database_url)
    scratch = url.set(database=f"{url.database}_{name}{SUFFIX}")
    asyncio.run(_recreate(scratch.render_as_string(hide_password=False)))
    as_text = scratch.render_as_string(hide_password=False)
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        capture_output=True,
        env={**os.environ, "DATABASE_URL": as_text},
    )
    return as_text


async def _recreate(scratch_url: str) -> None:
    url = make_url(scratch_url)
    assert url.database is not None
    assert url.database.endswith(SUFFIX), "only a scratch database is ever dropped"
    admin = create_async_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        await connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    await admin.dispose()
