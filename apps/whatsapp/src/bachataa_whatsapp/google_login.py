"""Sign in to the dashboard with Google, through OpenID Connect.

Only the addresses in ADMIN_EMAILS get in. Google is asked who somebody is, and nothing else:
its tokens are not kept.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, NamedTuple, Self
from urllib.parse import urlencode

import httpx2
from bachataa_agent import BaseConfig
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from loguru import logger
from pydantic import AfterValidator, SecretStr, model_validator

from bachataa_whatsapp.audit import AuditLog
from bachataa_whatsapp.auth import Accounts, finish_first_step

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
# Not below /api/, where requests that come from another site are refused.
CALLBACK_PATH = "/auth/google/callback"
COOKIE = "bachataa_google"
# How long somebody can take to sign in at Google.
FLOW_SECONDS = 600
MAX_FLOWS = 100
TIMEOUT = 10


def _normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if email.count("@") != 1 or email.startswith("@") or email.endswith("@"):
        raise ValueError("not an email address")
    return email


class GoogleConfig(BaseConfig):
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Google accounts that may sign in.
    admin_emails: list[Annotated[str, AfterValidator(_normalize_email)]] = []

    @model_validator(mode="after")
    def _check_complete(self) -> Self:
        values = (self.google_client_id, self.google_client_secret, self.admin_emails)
        if any(values) and not all(values):
            raise ValueError(
                "set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and ADMIN_EMAILS together, "
                "or none of them"
            )
        return self


class LoginError(Exception):
    pass


class Identity(NamedTuple):
    # Google's permanent ID of the account. An address can pass to somebody else.
    subject: str
    email: str


class Flow(NamedTuple):
    nonce: str
    verifier: str
    expires_at: float


def _url_safe(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class GoogleLogin:
    def __init__(
        self, http: httpx2.AsyncClient, client_id: str, client_secret: SecretStr, redirect_uri: str
    ) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        # Logins under way, by state.
        self._flows: dict[str, Flow] = {}

    def begin(self) -> tuple[str, str]:
        """Return the state of a new login, and the Google page to send the browser to."""
        now = time.monotonic()
        self._flows = {s: f for s, f in self._flows.items() if f.expires_at > now}
        while len(self._flows) >= MAX_FLOWS:
            del self._flows[next(iter(self._flows))]
        state = secrets.token_urlsafe(32)
        flow = Flow(secrets.token_urlsafe(32), secrets.token_urlsafe(48), now + FLOW_SECONDS)
        self._flows[state] = flow
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": flow.nonce,
            "code_challenge": _url_safe(hashlib.sha256(flow.verifier.encode()).digest()),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return state, f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def finish(self, state: str, code: str) -> Identity:
        """Ask Google who signed in. Raises LoginError."""
        flow = self._flows.pop(state, None)
        if flow is None or flow.expires_at < time.monotonic():
            raise LoginError("expired")
        try:
            async with asyncio.timeout(TIMEOUT):
                response = await self._http.post(
                    TOKEN_URL,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret.get_secret_value(),
                        "code": code,
                        "code_verifier": flow.verifier,
                        "grant_type": "authorization_code",
                        "redirect_uri": self._redirect_uri,
                    },
                )
            claims = _claims(response.raise_for_status().json()["id_token"])
            # The signature needs no check: the token comes from Google itself over TLS, not
            # through the browser (OpenID Connect Core 1.0, section 3.1.3.7).
            valid = (
                claims["iss"] in ISSUERS
                and claims["aud"] == self._client_id
                and claims["exp"] > time.time()
                and hmac.compare_digest(claims["nonce"], flow.nonce)
                and claims["email_verified"] is True
            )
            identity = Identity(str(claims["sub"]), _normalize_email(claims["email"]))
        except (httpx2.HTTPError, TimeoutError, ValueError, LookupError, TypeError) as error:
            logger.warning("Google login failed: {}", type(error).__name__)
            raise LoginError("failed") from error
        if not valid:
            logger.warning("Google login failed: the token does not fit this login")
            raise LoginError("failed")
        return identity


def _claims(token: str) -> dict[str, Any]:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


@asynccontextmanager
async def open_google_login(
    config: GoogleConfig, dashboard_url: str
) -> AsyncIterator[GoogleLogin | None]:
    if config.google_client_id is None or config.google_client_secret is None:
        yield None
        return
    async with httpx2.AsyncClient(timeout=TIMEOUT) as http:
        yield GoogleLogin(
            http,
            config.google_client_id,
            config.google_client_secret,
            f"{dashboard_url}{CALLBACK_PATH}",
        )


def add_google_login(app: FastAPI, admins: frozenset[str]) -> None:
    """Add the routes. Expects `google`, `accounts`, `audit` and `https` in the state of the app."""

    @app.get("/api/login/google")
    async def begin() -> RedirectResponse:
        google: GoogleLogin | None = app.state.google
        if google is None:
            return RedirectResponse("/", 303)
        state, url = google.begin()
        response = RedirectResponse(url, 303)
        response.set_cookie(
            COOKIE,
            state,
            max_age=FLOW_SECONDS,
            path=CALLBACK_PATH,
            httponly=True,
            # "strict" would hold it back when Google sends the browser here.
            samesite="lax",
            secure=app.state.https,
        )
        return response

    async def sign_in(request: Request) -> RedirectResponse:
        google: GoogleLogin | None = app.state.google
        accounts: Accounts = app.state.accounts
        audit: AuditLog = app.state.audit
        query = request.query_params
        state = query.get("state", "")
        # Only the browser that began this login may finish it.
        if google is None or not hmac.compare_digest(
            state.encode(), request.cookies.get(COOKIE, "").encode()
        ):
            raise LoginError("expired")
        if "code" not in query:
            raise LoginError("cancelled")
        identity = await google.finish(state, query["code"])
        user = None
        if identity.email in admins:
            user = await accounts.google_user(identity.subject, identity.email)
        if user is None:
            # Not the address: it can belong to somebody who has nothing to do with this.
            await audit.record(
                "unknown",
                "login",
                audit.pseudonym(identity.email),
                "failure",
                {"method": "google", "reason": "not an admin"},
            )
            raise LoginError("not_admin")
        response = RedirectResponse("/", 303)
        await finish_first_step(app, user, "google", response)
        return response

    @app.get(CALLBACK_PATH)
    async def callback(request: Request) -> RedirectResponse:
        try:
            response = await sign_in(request)
        except LoginError as error:
            if str(error) != "not_admin":
                await app.state.audit.record(
                    "unknown",
                    "login",
                    outcome="failure",
                    detail={"method": "google", "reason": str(error)},
                )
            response = RedirectResponse(f"/?login_error={error}", 303)
        response.delete_cookie(COOKIE, path=CALLBACK_PATH, httponly=True, samesite="lax")
        response.headers["Cache-Control"] = "no-store"
        return response
