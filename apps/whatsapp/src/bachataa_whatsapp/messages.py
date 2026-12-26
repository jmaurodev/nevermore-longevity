"""Messages with their English translations and recordings, and the replies, kept in SQLite."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple

import aiosqlite
from pydantic import BaseModel


class Media(NamedTuple):
    data: bytes
    mime_type: str


class Search(NamedTuple):
    # The digits of a phone number, or "self" for the owner's own chat.
    sender: str
    text: str
    english: str


class IncomingMessage(BaseModel):
    id: int
    sender: str
    received_at: float
    text: str
    # None when the translation failed.
    english: str | None
    has_audio: bool


class ConversationSummary(BaseModel):
    # A phone number, or "self" for the owner's own chat.
    contact: str
    # Messages and replies together.
    count: int
    last_at: float
    preview: str


class ConversationEntry(BaseModel):
    id: int
    # Whether this is a reply of the bot. Messages and replies are numbered separately.
    from_bot: bool
    at: float
    text: str
    # None when the translation failed, and for replies, which are not translated.
    english: str | None
    has_audio: bool


class MessageLog:
    def __init__(
        self, db: aiosqlite.Connection, on_change: Callable[[], None] = lambda: None
    ) -> None:
        self._db = db
        self._on_change = on_change

    async def add(
        self,
        sender: str,
        received_at: float,
        text: str,
        english: str | None,
        audio: Media | None = None,
    ) -> None:
        cursor = await self._db.execute(
            "INSERT INTO messages (sender, received_at, text, english) VALUES (?, ?, ?, ?)",
            (sender, received_at, text, english),
        )
        if audio is not None:
            await self._db.execute(
                "INSERT INTO recordings (message_id, mime_type, data) VALUES (?, ?, ?)",
                (cursor.lastrowid, audio.mime_type, audio.data),
            )
        await self._db.commit()
        self._on_change()

    async def add_reply(self, contact: str, sent_at: float, text: str) -> None:
        await self._db.execute(
            "INSERT INTO replies (contact, sent_at, text) VALUES (?, ?, ?)",
            (contact, sent_at, text),
        )
        await self._db.commit()
        self._on_change()

    async def conversations(self) -> list[ConversationSummary]:
        """Return every contact, the one with the newest message or reply first."""
        # Next to MAX(), SQLite takes the other columns from the row that has the maximum.
        async with self._db.execute(
            "SELECT contact, COUNT(*), MAX(at), substr(text, 1, 200) FROM ("
            "SELECT sender AS contact, received_at AS at, text FROM messages "
            "UNION ALL SELECT contact, sent_at, text FROM replies"
            ") GROUP BY contact ORDER BY MAX(at) DESC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            ConversationSummary(contact=r[0], count=r[1], last_at=r[2], preview=r[3]) for r in rows
        ]

    async def conversation(self, contact: str, limit: int = 200) -> list[ConversationEntry]:
        """Return the newest messages and replies of one contact, oldest first."""
        async with self._db.execute(
            "SELECT id, 0 AS from_bot, received_at AS at, text, english, "
            "EXISTS (SELECT 1 FROM recordings WHERE message_id = messages.id) "
            "FROM messages WHERE sender = ? "
            "UNION ALL SELECT id, 1, sent_at, text, NULL, 0 FROM replies WHERE contact = ? "
            "ORDER BY at DESC, from_bot DESC, id DESC LIMIT ?",
            (contact, contact, limit),
        ) as cursor:
            rows = list(await cursor.fetchall())
        return [
            ConversationEntry(
                id=r[0], from_bot=r[1], at=r[2], text=r[3], english=r[4], has_audio=r[5]
            )
            for r in reversed(rows)
        ]

    async def latest(self, limit: int = 50) -> list[IncomingMessage]:
        """Return the newest messages, newest first."""
        async with self._db.execute(
            "SELECT id, sender, received_at, text, english, "
            "EXISTS (SELECT 1 FROM recordings WHERE message_id = messages.id) FROM messages "
            "ORDER BY received_at DESC, id DESC LIMIT ?",
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            IncomingMessage(
                id=r[0],
                sender=r[1],
                received_at=r[2],
                text=r[3],
                english=r[4],
                has_audio=r[5],
            )
            for r in rows
        ]

    async def searches(self, since: float) -> list[Search]:
        """Return every translated message received after `since`, without replies."""
        async with self._db.execute(
            "SELECT sender, text, english FROM messages "
            "WHERE english IS NOT NULL AND received_at >= ?",
            (since,),
        ) as cursor:
            return [Search(*row) for row in await cursor.fetchall()]

    async def translations(self) -> list[tuple[str, str]]:
        """Return the text and translation of every translated message, without replies."""
        async with self._db.execute(
            "SELECT text, english FROM messages WHERE english IS NOT NULL"
        ) as cursor:
            return [(r[0], r[1]) for r in await cursor.fetchall()]

    async def audio(self, message_id: int) -> Media | None:
        async with self._db.execute(
            "SELECT data, mime_type FROM recordings WHERE message_id = ?", (message_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return Media(*row) if row else None


@asynccontextmanager
async def open_messages(
    db_path: Path, on_change: Callable[[], None] = lambda: None
) -> AsyncIterator[MessageLog]:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS messages ("
            "id INTEGER PRIMARY KEY, sender TEXT NOT NULL, received_at REAL NOT NULL, "
            "text TEXT NOT NULL, english TEXT)"
        )
        # Apart from the messages, so that listing those does not read the files.
        await db.execute(
            "CREATE TABLE IF NOT EXISTS recordings ("
            "message_id INTEGER PRIMARY KEY REFERENCES messages (id), "
            "mime_type TEXT NOT NULL, data BLOB NOT NULL)"
        )
        await db.execute(
            "CREATE TABLE IF NOT EXISTS replies ("
            "id INTEGER PRIMARY KEY, contact TEXT NOT NULL, sent_at REAL NOT NULL, "
            "text TEXT NOT NULL)"
        )
        yield MessageLog(db, on_change)
