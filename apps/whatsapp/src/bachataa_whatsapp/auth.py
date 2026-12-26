"""Dashboard login: users in SQLite, and a session cookie. For Google, see google_login.py.

Users with a password are created on the command line, so nobody can claim the first account
in the browser.
"""

import asyncio
import hashlib
import hmac
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import aiosqlite
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field

from bachataa_whatsapp.audit import AuditLog

if TYPE_CHECKING:
    from bachataa_whatsapp.second_factor import Login, SecondFactor

COOKIE = "bachataa_session"
# Of a login that still waits for the code, see second_factor.py.
LOGIN_COOKIE = "bachataa_login"
LOGIN_SECONDS = 10 * 60
SESSION_SECONDS = 12 * 3600
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 200
# After this many wrong passwords in a row, every login has to wait.
MAX_FAILURES = 5
LOCK_SECONDS = 60
# The only parts of the API that work without a login.
PUBLIC_PATHS = {
    "/api/login",
    "/api/login/cancel",
    "/api/login/code",
    "/api/login/code/send",
    "/api/login/google",
    "/api/session",
}


class User(NamedTuple):
    id: int
    name: str


class Session(NamedTuple):
    # Hash of the cookie, which is itself not stored.
    id: str
    user: User


class TooManyFailures(Exception):
    pass


def _hash_password(password: str, salt: bytes) -> bytes:
    # Uses 128 MB, to make guessing expensive.
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=2**28, dklen=32
    )


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, db: aiosqlite.Connection) -> None:
        self._db = db
        # One password check at a time, which also makes the count of failures exact.
        self._checking = asyncio.Lock()
        self._failures = 0
        self._locked_until = 0.0

    async def exist(self) -> bool:
        """Return whether anyone can sign in with a password."""
        async with self._db.execute("SELECT 1 FROM users WHERE password != x'' LIMIT 1") as cursor:
            return await cursor.fetchone() is not None

    async def find(self, name: str) -> User | None:
        async with self._db.execute("SELECT id, name FROM users WHERE name = ?", (name,)) as cursor:
            row = await cursor.fetchone()
        return User(*row) if row else None

    async def resolve(self, login: str) -> str:
        """Return the name of the user with this name or, in their profile, e-mail address.

        Only users with a password count: a Google account can have the same address. Returns
        `login` itself if there is no such user, or if more than one has the address.
        """
        async with self._db.execute(
            "SELECT name, name = ? FROM users LEFT JOIN profiles ON user_id = users.id "
            "WHERE password != x'' AND (name = ? OR lower(email) = lower(?))",
            (login, login, login),
        ) as cursor:
            rows = list(await cursor.fetchall())
        exact = [row[0] for row in rows if row[1]]
        return exact[0] if exact else rows[0][0] if len(rows) == 1 else login

    async def has_password(self, user: User) -> bool:
        """Return whether this user can sign in with a password."""
        async with self._db.execute(
            "SELECT 1 FROM users WHERE id = ? AND password != x''", (user.id,)
        ) as cursor:
            return await cursor.fetchone() is not None

    async def set_password(
        self, name: str, password: str, *, keep: Session | None = None
    ) -> None:
        """Create a user, or change their password and end their sessions, except `keep`."""
        salt = secrets.token_bytes(16)
        hashed = await asyncio.to_thread(_hash_password, password, salt)
        await self._db.execute(
            "INSERT INTO users (name, salt, password) VALUES (?, ?, ?) ON CONFLICT (name) "
            "DO UPDATE SET salt = excluded.salt, password = excluded.password",
            (name, salt, hashed),
        )
        await self._db.execute(
            "DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE name = ?) "
            "AND id != ?",
            (name, keep.id if keep else ""),
        )
        await self._db.execute(
            "DELETE FROM pending_logins WHERE user_id = (SELECT id FROM users WHERE name = ?)",
            (name,),
        )
        await self._db.commit()

    async def google_user(self, subject: str, email: str) -> User | None:
        """Return the user of a Google account, created at the first login.

        Returns None if the address belongs to the user of another Google account.
        """
        async with self._db.execute(
            "SELECT users.id, name FROM users JOIN google_accounts ON user_id = users.id "
            "WHERE subject = ?",
            (subject,),
        ) as cursor:
            row = await cursor.fetchone()
        if row:
            await self._db.execute(
                "UPDATE google_accounts SET email = ? WHERE subject = ?", (email, subject)
            )
            await self._db.commit()
            return User(*row)
        try:
            # Without a password: an empty hash never matches.
            await self._db.execute(
                "INSERT INTO users (name, salt, password) VALUES (?, ?, x'') "
                "ON CONFLICT (name) DO NOTHING",
                (email, secrets.token_bytes(16)),
            )
            await self._db.execute(
                "INSERT INTO google_accounts (subject, user_id, email) "
                "SELECT ?, id, ? FROM users WHERE name = ?",
                (subject, email, email),
            )
            await self._db.commit()
        except aiosqlite.IntegrityError:
            await self._db.rollback()
            return None
        return await self.find(email)

    async def end_google_sessions(self, admins: Collection[str]) -> None:
        """End the sessions of Google accounts that are no longer admins."""
        async with self._db.execute("SELECT user_id, email FROM google_accounts") as cursor:
            removed = [(row[0],) async for row in cursor if row[1] not in admins]
        await self._db.executemany("DELETE FROM sessions WHERE user_id = ?", removed)
        await self._db.executemany("DELETE FROM pending_logins WHERE user_id = ?", removed)
        await self._db.commit()

    async def check(self, name: str, password: str) -> User | None:
        """Return the user if the password is right. Raises TooManyFailures."""
        async with self._checking:
            if time.monotonic() < self._locked_until:
                raise TooManyFailures
            async with self._db.execute(
                "SELECT id, name, salt, password FROM users WHERE name = ?", (name,)
            ) as cursor:
                row = await cursor.fetchone()
            # Hashes for unknown names too, or the time taken would tell which ones exist.
            salt, expected = (row[2], row[3]) if row else (bytes(16), bytes(32))
            hashed = await asyncio.to_thread(_hash_password, password, salt)
            if row and hmac.compare_digest(hashed, expected):
                self._failures = 0
                return User(row[0], row[1])
            self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures = 0
                self._locked_until = time.monotonic() + LOCK_SECONDS
            return None

    async def open_session(self, user: User) -> str:
        """Return the value of the session cookie."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        await self._db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        await self._db.execute(
            "INSERT INTO sessions (id, user_id, expires_at) VALUES (?, ?, ?)",
            (_hash_token(token), user.id, now + SESSION_SECONDS),
        )
        await self._db.commit()
        return token

    async def session(self, token: str | None) -> Session | None:
        if not token:
            return None
        async with self._db.execute(
            "SELECT sessions.id, users.id, users.name FROM sessions "
            "JOIN users ON users.id = user_id WHERE sessions.id = ? AND expires_at > ?",
            (_hash_token(token), time.time()),
        ) as cursor:
            row = await cursor.fetchone()
        return Session(row[0], User(row[1], row[2])) if row else None

    async def close_session(self, session: Session) -> None:
        await self._db.execute("DELETE FROM sessions WHERE id = ?", (session.id,))
        await self._db.commit()


@asynccontextmanager
async def open_accounts(data_dir: Path) -> AsyncIterator[Accounts]:
    async with aiosqlite.connect(data_dir / "accounts.sqlite3") as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, "
            "salt BLOB NOT NULL, password BLOB NOT NULL)"
        )
        await db.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            "id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), "
            "expires_at REAL NOT NULL)"
        )
        await db.execute(
            "CREATE TABLE IF NOT EXISTS google_accounts ("
            "subject TEXT PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE REFERENCES users (id), "
            "email TEXT NOT NULL)"
        )
        # Logins that wait for the code. Here because changing a password ends them too.
        await db.execute(
            "CREATE TABLE IF NOT EXISTS pending_logins ("
            "id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), "
            "method TEXT NOT NULL, code TEXT, attempts INTEGER NOT NULL DEFAULT 0, "
            "expires_at REAL NOT NULL)"
        )
        await db.commit()
        yield Accounts(db)


class Credentials(BaseModel):
    # The name of the user, or the e-mail address in their profile.
    username: str = Field(max_length=254)
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class CodeStatus(BaseModel):
    # The last digits of the number it goes to.
    number_end: str
    # False if it could not be sent.
    sent: bool


class SessionStatus(BaseModel):
    username: str | None
    # Whether anyone has a password. Set on the command line.
    has_users: bool
    # Whether signing in with Google is set up.
    google: bool
    # Set while a login waits for the code from WhatsApp.
    code: CodeStatus | None = None


def set_session_cookie(response: Response, token: str, *, secure: bool) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        # Only with HTTPS: Safari drops secure cookies on plain HTTP, also on localhost.
        secure=secure,
    )


async def session_status(
    app: FastAPI, *, user: User | None = None, login: "Login | None" = None
) -> SessionStatus:
    return SessionStatus(
        username=user.name if user else None,
        has_users=await app.state.accounts.exist(),
        google=app.state.google is not None,
        code=CodeStatus(number_end=login.hint, sent=login.sent) if login else None,
    )


async def open_browser_session(app: FastAPI, user: User, response: Response) -> None:
    token = await app.state.accounts.open_session(user)
    set_session_cookie(response, token, secure=app.state.https)


async def finish_first_step(
    app: FastAPI, user: User, method: str, response: Response
) -> "Login | None":
    """Open a session or, if the user has turned that on, ask for the code first.

    Every way to sign in must end here, or it would skip the code. Returns the waiting login.
    """
    factor: SecondFactor = app.state.second_factor
    audit: AuditLog = app.state.audit
    if await factor.number(user) is None:
        await audit.record(user.name, "login", detail={"method": method})
        await open_browser_session(app, user, response)
        return None
    await audit.record(user.name, "login.first_step", detail={"method": method})
    token = await factor.begin(user, method)
    response.set_cookie(
        LOGIN_COOKIE,
        token,
        max_age=LOGIN_SECONDS,
        httponly=True,
        samesite="strict",
        secure=app.state.https,
    )
    login = await factor.pending(token)
    assert login is not None
    try:
        async with audit.action(user.name, "login.code.send"):
            await factor.send(login)
    except Exception as error:
        # The page says so. The command line can give out a code instead.
        logger.warning("No login code was sent: {}", type(error).__name__)
    return await factor.pending(token)


def add_login(app: FastAPI) -> None:
    """Add the login routes, and refuse every other API request without a session.

    Expects `accounts`, `audit`, `google`, `second_factor` and `https` in the state of the app.
    """

    @app.middleware("http")
    async def require_login(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if path.startswith("/api/"):
            accounts: Accounts = app.state.accounts
            request.state.session = await accounts.session(request.cookies.get(COOKIE))
            if request.state.session is None and path not in PUBLIC_PATHS:
                return JSONResponse({"detail": "Sign in first"}, status_code=401)
        response = await call_next(request)
        if path.startswith("/api/"):
            # Private data must not be readable from the browser cache after signing out.
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/session")
    async def get_session(request: Request) -> SessionStatus:
        if session := request.state.session:
            return await session_status(app, user=session.user)
        login = await app.state.second_factor.pending(request.cookies.get(LOGIN_COOKIE))
        return await session_status(app, login=login)

    @app.post("/api/login")
    async def login(credentials: Credentials, response: Response) -> SessionStatus:
        accounts: Accounts = app.state.accounts
        audit: AuditLog = app.state.audit
        name = await accounts.resolve(credentials.username.strip())
        try:
            user = await accounts.check(name, credentials.password)
        except TooManyFailures:
            await audit.record("unknown", "login", outcome="locked")
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.") from None
        if user is None:
            # People sometimes type a password as the name: note it only if it is a real one.
            known = await accounts.find(name)
            await audit.record("unknown", "login", known.name if known else None, "failure")
            raise HTTPException(401, "Wrong user name or password")
        login = await finish_first_step(app, user, "password", response)
        return await session_status(app, user=None if login else user, login=login)

    @app.post("/api/logout")
    async def logout(request: Request, response: Response) -> SessionStatus:
        session: Session = request.state.session
        async with app.state.audit.action(session.user.name, "logout"):
            await app.state.accounts.close_session(session)
        response.delete_cookie(COOKIE, httponly=True, samesite="strict")
        return await session_status(app)
