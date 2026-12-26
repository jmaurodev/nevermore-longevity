"""The second step of signing in: a code of 6 digits, sent over WhatsApp.

Each user turns it on in their profile, by entering a code sent to their number. From then on
a password or Google account alone no longer opens a session. If WhatsApp is not connected, the
command line can give out a code, so that nobody is locked out of the page that connects it.
"""

import asyncio
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, NamedTuple

import aiosqlite
from fastapi import FastAPI, HTTPException, Request, Response
from loguru import logger
from pydantic import AfterValidator, BaseModel, Field

from bachataa_whatsapp.audit import AuditLog
from bachataa_whatsapp.auth import (
    LOGIN_COOKIE,
    LOGIN_SECONDS as CODE_SECONDS,
    MAX_PASSWORD_LENGTH,
    Accounts,
    Session,
    SessionStatus,
    TooManyFailures,
    User,
    open_browser_session,
    session_status,
)
from bachataa_whatsapp.settings import normalize_number

MAX_ATTEMPTS = 5
# Per user. They bound how often somebody with a stolen password can guess or disturb.
MAX_SENDS = 5
SEND_WINDOW = 3600
SEND_INTERVAL = 30

type Send = Callable[[str, str], Awaitable[None]]


class CodeError(Exception):
    """The message is for the user."""


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_code() -> str:
    return f"{secrets.randbelow(10**6):06}"


class Login(NamedTuple):
    """A login that still waits for the code."""

    id: str
    user: User
    method: str
    number: str
    # False if the code could not be sent.
    sent: bool

    @property
    def hint(self) -> str:
        return self.number[-4:]


class _Enrollment(NamedTuple):
    number: str
    code: str
    expires_at: float


class SecondFactor:
    def __init__(self, db: aiosqlite.Connection, key: bytes, send: Send) -> None:
        self._db = db
        self._key = key
        self._send = send
        self._sends: defaultdict[int, deque[float]] = defaultdict(deque)
        self._enrollments: dict[int, _Enrollment] = {}
        self._enroll_attempts: defaultdict[int, int] = defaultdict(int)
        # Makes the count of attempts exact.
        self._checking = asyncio.Lock()

    def _digest(self, code: str) -> str:
        # Six digits are quickly tried out: without the key, the file does not give them away.
        return hmac.new(self._key, code.encode(), hashlib.sha256).hexdigest()

    async def number(self, user: User) -> str | None:
        """Return the number that gets the codes, or None if this is off."""
        async with self._db.execute(
            "SELECT number FROM second_factors WHERE user_id = ?", (user.id,)
        ) as cursor:
            row = await cursor.fetchone()
        return row[0] if row else None

    def _count_send(self, user: User) -> None:
        now = time.monotonic()
        sends = self._sends[user.id]
        while sends and now - sends[0] > SEND_WINDOW:
            sends.popleft()
        if sends and now - sends[-1] < SEND_INTERVAL:
            raise CodeError("A code was sent just now. Wait half a minute for another one.")
        if len(sends) >= MAX_SENDS:
            raise CodeError("Too many codes were sent. Try again in an hour.")
        sends.append(now)

    async def _send_code(self, user: User, number: str) -> str:
        self._count_send(user)
        code = _new_code()
        try:
            await self._send(number, code)
        except CodeError:
            # Nothing was sent, so it does not count.
            self._sends[user.id].pop()
            raise
        except Exception as error:
            logger.warning("Could not send a login code: {}", type(error).__name__)
            raise CodeError("The code could not be sent over WhatsApp.") from error
        return code

    async def begin(self, user: User, method: str) -> str:
        """Start a login that needs a code. Return the value of its cookie."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        await self._db.execute("DELETE FROM pending_logins WHERE expires_at < ?", (now,))
        await self._db.execute(
            "INSERT INTO pending_logins (id, user_id, method, expires_at) VALUES (?, ?, ?, ?)",
            (_hash_token(token), user.id, method, now + CODE_SECONDS),
        )
        await self._db.commit()
        return token

    async def pending(self, token: str | None) -> Login | None:
        if not token:
            return None
        async with self._db.execute(
            "SELECT pending_logins.id, users.id, name, method, number, code IS NOT NULL "
            "FROM pending_logins JOIN users ON users.id = pending_logins.user_id "
            "JOIN second_factors ON second_factors.user_id = users.id "
            "WHERE pending_logins.id = ? AND expires_at > ?",
            (_hash_token(token), time.time()),
        ) as cursor:
            row = await cursor.fetchone()
        return Login(row[0], User(row[1], row[2]), row[3], row[4], bool(row[5])) if row else None

    async def send(self, login: Login) -> None:
        """Send a new code, which replaces the one before it. Raises CodeError."""
        code = await self._send_code(login.user, login.number)
        await self._db.execute(
            # Attempts are not reset: asking for a new code must not allow more guesses.
            "UPDATE pending_logins SET code = ?, expires_at = ? WHERE id = ?",
            (self._digest(code), time.time() + CODE_SECONDS, login.id),
        )
        await self._db.commit()

    async def check(self, login: Login, code: str) -> bool:
        """Return whether the code is right. A login ends after too many wrong ones."""
        async with self._checking:
            rows = list(
                await self._db.execute_fetchall(
                    "UPDATE pending_logins SET attempts = attempts + 1 "
                    "WHERE id = ? AND expires_at > ? RETURNING code, attempts",
                    (login.id, time.time()),
                )
            )
            right = bool(rows and rows[0][0]) and hmac.compare_digest(
                rows[0][0], self._digest(code)
            )
            if right or (rows and rows[0][1] >= MAX_ATTEMPTS):
                await self._db.execute("DELETE FROM pending_logins WHERE id = ?", (login.id,))
            await self._db.commit()
        return right

    async def cancel(self, login: Login) -> None:
        await self._db.execute("DELETE FROM pending_logins WHERE id = ?", (login.id,))
        await self._db.commit()

    async def code_for_terminal(self, user: User) -> str | None:
        """Return a code for the logins of a user that wait for one, or None without any."""
        code = _new_code()
        cursor = await self._db.execute(
            "UPDATE pending_logins SET code = ?, attempts = 0, expires_at = ? "
            "WHERE user_id = ? AND expires_at > ?",
            (self._digest(code), time.time() + CODE_SECONDS, user.id, time.time()),
        )
        await self._db.commit()
        return code if cursor.rowcount else None

    async def enroll(self, user: User, number: str) -> None:
        """Send a code to a number, to see that the user reads its messages."""
        code = await self._send_code(user, number)
        self._enrollments[user.id] = _Enrollment(number, code, time.monotonic() + CODE_SECONDS)
        self._enroll_attempts[user.id] = 0

    async def confirm(self, user: User, code: str) -> None:
        """Turn the second step on. Raises CodeError."""
        enrollment = self._enrollments.get(user.id)
        if enrollment is None or time.monotonic() > enrollment.expires_at:
            raise CodeError("This code is no longer valid. Ask for a new one.")
        self._enroll_attempts[user.id] += 1
        if not hmac.compare_digest(enrollment.code, code):
            if self._enroll_attempts[user.id] >= MAX_ATTEMPTS:
                del self._enrollments[user.id]
                raise CodeError("Too many wrong codes. Ask for a new one.")
            raise CodeError("The code is wrong")
        await self._db.execute(
            "INSERT INTO second_factors (user_id, number) VALUES (?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET number = excluded.number",
            (user.id, enrollment.number),
        )
        await self._db.commit()
        del self._enrollments[user.id]

    async def turn_off(self, user: User) -> None:
        await self._db.execute("DELETE FROM second_factors WHERE user_id = ?", (user.id,))
        await self._db.execute("DELETE FROM pending_logins WHERE user_id = ?", (user.id,))
        await self._db.commit()


@asynccontextmanager
async def open_second_factor(
    data_dir: Path, key: bytes, send: Send
) -> AsyncIterator[SecondFactor]:
    """Open it next to the users. Open the accounts first."""
    async with aiosqlite.connect(data_dir / "accounts.sqlite3") as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS second_factors ("
            "user_id INTEGER PRIMARY KEY REFERENCES users (id), number TEXT NOT NULL)"
        )
        await db.commit()
        yield SecondFactor(db, key, send)


Code = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class CodeInput(BaseModel):
    code: Code


class PasswordInput(BaseModel):
    # Ignored for users without one.
    password: str = Field(default="", max_length=MAX_PASSWORD_LENGTH)


class NumberInput(PasswordInput):
    number: Annotated[str, Field(max_length=40), AfterValidator(normalize_number)]


class SecondFactorStatus(BaseModel):
    # Digits, or None while it is off.
    number: str | None


def add_second_factor(app: FastAPI) -> None:
    """Add the routes. Expects `accounts`, `audit` and `second_factor` in the state of the app."""

    async def waiting(request: Request) -> Login:
        factor: SecondFactor = app.state.second_factor
        login = await factor.pending(request.cookies.get(LOGIN_COOKIE))
        if login is None:
            raise HTTPException(410, "This login took too long. Start again.")
        return login

    @app.post("/api/login/code")
    async def enter_code(body: CodeInput, request: Request, response: Response) -> SessionStatus:
        factor: SecondFactor = app.state.second_factor
        audit: AuditLog = app.state.audit
        login = await waiting(request)
        if not await factor.check(login, body.code):
            await audit.record(login.user.name, "login.code", outcome="failure")
            if await factor.pending(request.cookies.get(LOGIN_COOKIE)) is None:
                raise HTTPException(410, "Too many wrong codes. Start again.")
            raise HTTPException(403, "The code is wrong")
        await audit.record(
            login.user.name, "login", detail={"method": login.method, "code": True}
        )
        response.delete_cookie(LOGIN_COOKIE, httponly=True, samesite="strict")
        await open_browser_session(app, login.user, response)
        return await session_status(app, user=login.user)

    @app.post("/api/login/code/send")
    async def send_code(request: Request) -> SessionStatus:
        login = await waiting(request)
        try:
            async with app.state.audit.action(login.user.name, "login.code.send"):
                await app.state.second_factor.send(login)
        except CodeError as error:
            raise HTTPException(409, str(error)) from None
        return await session_status(app, login=await waiting(request))

    @app.post("/api/login/cancel")
    async def cancel(request: Request, response: Response) -> SessionStatus:
        factor: SecondFactor = app.state.second_factor
        if login := await factor.pending(request.cookies.get(LOGIN_COOKIE)):
            await factor.cancel(login)
        response.delete_cookie(LOGIN_COOKIE, httponly=True, samesite="strict")
        return await session_status(app)

    async def require_password(user: User, password: str, action: str) -> None:
        """An open session is not enough: somebody else could be at the keyboard."""
        accounts: Accounts = app.state.accounts
        if not await accounts.has_password(user):
            return
        try:
            checked = await accounts.check(user.name, password)
        except TooManyFailures:
            await app.state.audit.record(user.name, action, outcome="locked")
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.") from None
        if checked is None:
            await app.state.audit.record(user.name, action, outcome="failure")
            raise HTTPException(403, "The password is wrong")

    @app.get("/api/profile/second-factor")
    async def get_second_factor(request: Request) -> SecondFactorStatus:
        session: Session = request.state.session
        await app.state.audit.record_view(session.id, session.user.name, "profile.view")
        return SecondFactorStatus(number=await app.state.second_factor.number(session.user))

    @app.post("/api/profile/second-factor", status_code=204)
    async def enroll(body: NumberInput, request: Request) -> None:
        user: User = request.state.session.user
        audit: AuditLog = app.state.audit
        await require_password(user, body.password, "second_factor.code.send")
        try:
            async with audit.action(
                user.name, "second_factor.code.send", audit.pseudonym(body.number)
            ):
                await app.state.second_factor.enroll(user, body.number)
        except CodeError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/profile/second-factor/confirm")
    async def confirm(body: CodeInput, request: Request) -> SecondFactorStatus:
        user: User = request.state.session.user
        try:
            async with app.state.audit.action(user.name, "second_factor.on"):
                await app.state.second_factor.confirm(user, body.code)
        except CodeError as error:
            raise HTTPException(409, str(error)) from None
        return SecondFactorStatus(number=await app.state.second_factor.number(user))

    @app.post("/api/profile/second-factor/off")
    async def turn_off(body: PasswordInput, request: Request) -> SecondFactorStatus:
        user: User = request.state.session.user
        await require_password(user, body.password, "second_factor.off")
        async with app.state.audit.action(user.name, "second_factor.off"):
            await app.state.second_factor.turn_off(user)
        return SecondFactorStatus(number=None)
