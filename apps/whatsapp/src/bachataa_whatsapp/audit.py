"""Audit trail: who did what and when, in SQLite, apart from the operational log.

Every entry holds the hash of the one before it, so changing or removing an entry breaks the
chain. Someone who can write the file could still rebuild the whole chain, or cut off its end.
To notice that, each hash also goes to the log, which can be exported to another computer.

Never record message text, instructions, passwords or phone numbers.
"""

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import NamedTuple

import aiosqlite
from loguru import logger
from opentelemetry import trace

GENESIS = "0" * 64
# The dashboard asks for messages every few seconds. Views are noted once in this time.
VIEW_INTERVAL = 15 * 60

# The contact whose message is being handled: a phone number or "self".
_contact: ContextVar[str | None] = ContextVar("audit_contact", default=None)

type Detail = dict[str, str | int | bool | list[str]]


@asynccontextmanager
async def concerning(contact: str) -> AsyncIterator[None]:
    """Link what is sent out inside to a contact."""
    token = _contact.set(contact)
    try:
        yield
    finally:
        _contact.reset(token)


class Verification(NamedTuple):
    entries: int
    # Hash of the newest entry that is intact.
    head: str
    # The first entry that does not fit, if any.
    broken_at: int | None


def _digest(previous: str, *fields: object) -> str:
    return hashlib.sha256(json.dumps([previous, *fields]).encode()).hexdigest()


class AuditLog:
    def __init__(self, db: aiosqlite.Connection, key: bytes) -> None:
        self._db = db
        self._key = key
        self._lock = asyncio.Lock()
        self._viewed: dict[tuple[str, str, str | None], float] = {}

    @property
    def key(self) -> bytes:
        return self._key

    def pseudonym(self, contact: str) -> str:
        """Return a stable code for a phone number, which only the key can link to it."""
        if contact == "self":
            return contact
        return hmac.new(self._key, contact.encode(), hashlib.sha256).hexdigest()[:16]

    async def record(
        self,
        actor: str,
        action: str,
        target: str | None = None,
        outcome: str = "success",
        detail: Detail | None = None,
    ) -> None:
        """Add an entry. Raises if it cannot be stored, so that nothing goes unrecorded."""
        context = trace.get_current_span().get_span_context()
        trace_id = trace.format_trace_id(context.trace_id) if context.is_valid else None
        details = json.dumps(detail or {}, sort_keys=True)
        async with self._lock:
            # The command line can write at the same time: lock the file before reading the end.
            await self._db.execute("BEGIN IMMEDIATE")
            try:
                async with self._db.execute(
                    "SELECT id, hash FROM events ORDER BY id DESC LIMIT 1"
                ) as cursor:
                    last = await cursor.fetchone()
                number, previous = (last[0] + 1, last[1]) if last else (1, GENESIS)
                fields = (number, time.time(), actor, action, target, outcome, trace_id, details)
                digest = _digest(previous, *fields)
                await self._db.execute(
                    "INSERT INTO events (id, at, actor, action, target, outcome, trace_id, "
                    "detail, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (*fields, digest),
                )
                await self._db.commit()
            except BaseException:
                await self._db.rollback()
                raise
        logger.info("Audit entry {}: {} {} {}", number, action, outcome, digest)

    async def record_sending(self, receiver: str, detail: dict[str, str | int]) -> None:
        """Record that data is about to be sent. The outcome is not known yet."""
        contact = _contact.get()
        target = self.pseudonym(contact) if contact else None
        await self.record("bot", "data.send", target, "attempt", {"to": receiver, **detail})

    async def record_view(
        self, session: str, actor: str, action: str, target: str | None = None
    ) -> None:
        """Record that data was shown, unless this session was noted for it recently."""
        now = time.monotonic()
        self._viewed = {k: at for k, at in self._viewed.items() if now - at < VIEW_INTERVAL}
        view = (session, action, target)
        if view not in self._viewed:
            await self.record(actor, action, target)
            self._viewed[view] = now

    @asynccontextmanager
    async def action(
        self, actor: str, action: str, target: str | None = None, detail: Detail | None = None
    ) -> AsyncIterator[None]:
        """Record what happens inside, and whether it worked."""
        try:
            yield
        except BaseException:
            await self.record(actor, action, target, "failure", detail)
            raise
        await self.record(actor, action, target, detail=detail)

    async def verify(self) -> Verification:
        """Recompute the chain from its start."""
        count, previous = 0, GENESIS
        async with self._db.execute(
            "SELECT id, at, actor, action, target, outcome, trace_id, detail, hash "
            "FROM events ORDER BY id"
        ) as cursor:
            async for *fields, digest in cursor:
                if fields[0] != count + 1 or _digest(previous, *fields) != digest:
                    return Verification(count, previous, count + 1)
                count, previous = count + 1, digest
        return Verification(count, previous, None)


def _load_key(path: Path) -> bytes:
    try:
        # Created with its content private from the start. Fails if it exists.
        file = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return bytes.fromhex(path.read_text())
    key = secrets.token_bytes(32)
    with os.fdopen(file, "w") as stream:
        stream.write(key.hex())
    return key


@asynccontextmanager
async def open_audit(data_dir: Path) -> AsyncIterator[AuditLog]:
    key = await asyncio.to_thread(_load_key, data_dir / "audit.key")
    async with aiosqlite.connect(data_dir / "audit.sqlite3") as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL, "
            "action TEXT NOT NULL, target TEXT, outcome TEXT NOT NULL, trace_id TEXT, "
            "detail TEXT NOT NULL, hash TEXT NOT NULL)"
        )
        # Against mistakes, not attackers: those can drop the triggers.
        for change in ("UPDATE", "DELETE"):
            await db.execute(
                f"CREATE TRIGGER IF NOT EXISTS no_{change.lower()} BEFORE {change} ON events "
                "BEGIN SELECT RAISE(ABORT, 'the audit trail is append-only'); END"
            )
        await db.commit()
        yield AuditLog(db, key)
