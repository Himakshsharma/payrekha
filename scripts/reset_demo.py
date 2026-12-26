"""Empty the demo database and seed it again. Everything in it is deleted.

The risk model remembers earlier runs, so reset before a live demo. Money tables are
append-only, which is why this rebuilds the schema with the owner role instead of
deleting rows. It refuses to run unless DEMO_CONTROLS is on.
"""

import asyncio
import os
import subprocess
import sys

from sqlalchemy import text

from core.config import get_settings
from core.db import Database
from scripts import seed

OWNER_URL = os.environ.get(
    "MIGRATION_DATABASE_URL",
    "postgresql+asyncpg://payrekha_owner:payrekha_owner@localhost:5432/payrekha")


async def drop() -> None:
    db = Database(OWNER_URL)
    async with db.engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await db.close()


def main() -> None:
    if not get_settings().demo_controls:
        raise SystemExit("DEMO_CONTROLS is off, so nothing was deleted.")
    asyncio.run(drop())
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    asyncio.run(seed.main())


if __name__ == "__main__":
    main()
