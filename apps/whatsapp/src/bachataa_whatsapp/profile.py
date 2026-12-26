"""The personal details of dashboard users, their photo, and changing their own password.

The details are only for the dashboard. They are not given to the agent.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import aiosqlite
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from bachataa_whatsapp.audit import AuditLog
from bachataa_whatsapp.auth import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    Accounts,
    Session,
    TooManyFailures,
    User,
)
from bachataa_whatsapp.messages import Media

# The dashboard makes photos smaller before it sends them, so they stay far below this.
MAX_PHOTO_BYTES = 2 * 1024 * 1024


class Details(BaseModel):
    """What a user can edit. Empty means not given."""

    full_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=254, pattern=r"^([^@\s]+@[^@\s]+)?$"
        ),
    ] = ""
    phone: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=30, pattern=r"^(\+?[0-9 ()-]+)?$"),
    ] = ""


class Profile(Details):
    username: str
    # Changes with every new photo. None without a photo.
    photo_version: str | None
    # Whoever signs in only with Google has no password to change.
    has_password: bool


class PasswordChange(BaseModel):
    current: str = Field(max_length=MAX_PASSWORD_LENGTH)
    new: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


def image_type(data: bytes) -> str | None:
    """Recognize an image by its first bytes, whatever the sender calls it."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class Profiles:
    def __init__(self, db: aiosqlite.Connection) -> None:
        self._db = db

    async def get(self, user: User) -> tuple[Details, str | None]:
        """Return the details, and the version of the photo if there is one."""
        async with self._db.execute(
            "SELECT full_name, email, phone, photo_at FROM profiles WHERE user_id = ?", (user.id,)
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return Details(), None
        details = Details(full_name=row[0], email=row[1], phone=row[2])
        return details, None if row[3] is None else str(row[3])

    async def save(self, user: User, details: Details) -> None:
        await self._db.execute(
            "INSERT INTO profiles (user_id, full_name, email, phone) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET full_name = excluded.full_name, "
            "email = excluded.email, phone = excluded.phone",
            (user.id, details.full_name, details.email, details.phone),
        )
        await self._db.commit()

    async def photo(self, user: User) -> Media | None:
        async with self._db.execute(
            "SELECT photo, photo_type FROM profiles WHERE user_id = ? AND photo IS NOT NULL",
            (user.id,),
        ) as cursor:
            row = await cursor.fetchone()
        return Media(data=row[0], mime_type=row[1]) if row else None

    async def save_photo(self, user: User, photo: Media | None) -> None:
        """Replace the photo, or remove it with None."""
        values = (photo.data, photo.mime_type, time.time_ns()) if photo else (None, None, None)
        await self._db.execute(
            "INSERT INTO profiles (user_id, photo, photo_type, photo_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET photo = excluded.photo, "
            "photo_type = excluded.photo_type, photo_at = excluded.photo_at",
            (user.id, *values),
        )
        await self._db.commit()


@asynccontextmanager
async def open_profiles(data_dir: Path) -> AsyncIterator[Profiles]:
    """Open the profiles, which are next to the users. Open the accounts first."""
    async with aiosqlite.connect(data_dir / "accounts.sqlite3") as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS profiles ("
            "user_id INTEGER PRIMARY KEY REFERENCES users (id), "
            "full_name TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', "
            "phone TEXT NOT NULL DEFAULT '', photo BLOB, photo_type TEXT, photo_at INTEGER)"
        )
        await db.commit()
        yield Profiles(db)


async def _read_photo(request: Request) -> Media:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "The photo is too large")
    mime_type = image_type(data)
    if mime_type is None:
        raise HTTPException(415, "The photo must be a JPEG, PNG or WebP image")
    return Media(data=bytes(data), mime_type=mime_type)


def add_profile(app: FastAPI) -> None:
    """Add the routes, each for the user who is signed in, never for another one.

    Expects `accounts`, `audit` and `profiles` in the state of the app.
    """

    async def current(user: User) -> Profile:
        profiles: Profiles = app.state.profiles
        accounts: Accounts = app.state.accounts
        details, photo_version = await profiles.get(user)
        return Profile(
            **details.model_dump(),
            username=user.name,
            photo_version=photo_version,
            has_password=await accounts.has_password(user),
        )

    async def record_view(session: Session, action: str) -> None:
        audit: AuditLog = app.state.audit
        await audit.record_view(session.id, session.user.name, action)

    @app.get("/api/profile")
    async def get_profile(request: Request) -> Profile:
        session: Session = request.state.session
        await record_view(session, "profile.view")
        return await current(session.user)

    @app.put("/api/profile")
    async def put_profile(details: Details, request: Request) -> Profile:
        user: User = request.state.session.user
        profiles: Profiles = app.state.profiles
        old, _ = await profiles.get(user)
        # Only which fields changed, not what is in them.
        before, after = old.model_dump(), details.model_dump()
        changed = [name for name in after if after[name] != before[name]]
        async with app.state.audit.action(
            user.name, "profile.change", detail={"fields": changed}
        ):
            await profiles.save(user, details)
        return await current(user)

    @app.get("/api/profile/photo")
    async def get_photo(request: Request) -> Response:
        session: Session = request.state.session
        photo = await app.state.profiles.photo(session.user)
        if photo is None:
            raise HTTPException(404, "There is no photo")
        await record_view(session, "profile.photo.view")
        return Response(
            photo.data,
            media_type=photo.mime_type,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.put("/api/profile/photo")
    async def put_photo(request: Request) -> Profile:
        user: User = request.state.session.user
        photo = await _read_photo(request)
        async with app.state.audit.action(user.name, "profile.photo.change"):
            await app.state.profiles.save_photo(user, photo)
        return await current(user)

    @app.delete("/api/profile/photo")
    async def delete_photo(request: Request) -> Profile:
        user: User = request.state.session.user
        async with app.state.audit.action(user.name, "profile.photo.remove"):
            await app.state.profiles.save_photo(user, None)
        return await current(user)

    @app.post("/api/profile/password", status_code=204)
    async def change_password(change: PasswordChange, request: Request) -> None:
        session: Session = request.state.session
        name = session.user.name
        accounts: Accounts = app.state.accounts
        audit: AuditLog = app.state.audit
        if not await accounts.has_password(session.user):
            raise HTTPException(409, "This user signs in with Google and has no password")
        # An open session is not enough: somebody else could be at the keyboard.
        try:
            user = await accounts.check(name, change.current)
        except TooManyFailures:
            await audit.record(name, "password.change", name, "locked")
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.") from None
        if user is None:
            await audit.record(name, "password.change", name, "failure")
            # Not 401, which means that the session has ended.
            raise HTTPException(403, "The current password is wrong")
        async with audit.action(name, "password.change", name):
            await accounts.set_password(name, change.new, keep=session)
