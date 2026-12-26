"""Settings edited on the dashboard, kept in SQLite. For environment variables, see config.py."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite
from pydantic import BaseModel, Field, field_validator


def normalize_number(value: str) -> str:
    """Reduce a phone number to its digits."""
    digits = "".join(c for c in value if c in "0123456789")
    if not 8 <= len(digits) <= 15:
        raise ValueError("a phone number needs its country code and 8 to 15 digits")
    return digits


class Settings(BaseModel):
    responding: bool = True
    instructions: str = Field(default="", max_length=20_000)
    allowed_numbers: list[str] = Field(default=[], max_length=200)

    @field_validator("allowed_numbers")
    @classmethod
    def _normalize_numbers(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(normalize_number(value) for value in values))


def same_number(a: str, b: str) -> bool:
    """Compare phone numbers given as digits.

    WhatsApp knows some Brazilian mobiles without the ninth digit added to them later.
    """

    def canonical(number: str) -> str:
        if len(number) == 13 and number.startswith("55") and number[4] == "9":
            return number[:4] + number[5:]
        return number

    return canonical(a) == canonical(b)


class SettingsStore:
    """Holds the current settings in memory and writes changes to the database."""

    def __init__(
        self, db: aiosqlite.Connection, current: Settings, reconnect: bool = False
    ) -> None:
        self._db = db
        self.current = current
        # Whether to connect to WhatsApp when the server starts. Not one of the settings
        # because the dashboard does not edit it: it follows from connecting and stopping.
        self.reconnect = reconnect

    async def save(self, settings: Settings) -> None:
        await self._db.execute(
            "INSERT INTO settings (id, value) VALUES (1, ?) "
            "ON CONFLICT (id) DO UPDATE SET value = excluded.value",
            (settings.model_dump_json(),),
        )
        await self._db.commit()
        self.current = settings

    async def save_reconnect(self, reconnect: bool) -> None:
        await self._db.execute(
            "INSERT INTO connection (id, reconnect) VALUES (1, ?) "
            "ON CONFLICT (id) DO UPDATE SET reconnect = excluded.reconnect",
            (reconnect,),
        )
        await self._db.commit()
        self.reconnect = reconnect


@asynccontextmanager
async def open_settings(db_path: Path) -> AsyncIterator[SettingsStore]:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        await db.execute(
            "CREATE TABLE IF NOT EXISTS connection "
            "(id INTEGER PRIMARY KEY, reconnect INTEGER NOT NULL)"
        )
        async with db.execute("SELECT value FROM settings WHERE id = 1") as cursor:
            row = await cursor.fetchone()
        async with db.execute("SELECT reconnect FROM connection WHERE id = 1") as cursor:
            connection = await cursor.fetchone()
        yield SettingsStore(
            db,
            Settings.model_validate_json(row[0]) if row else Settings(),
            reconnect=bool(connection and connection[0]),
        )
