"""Local HTTP API and static files of the control dashboard."""

import asyncio
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Annotated

from bachataa_agent import (
    AgentConfig,
    ImageReader,
    ToxicityChecker,
    Transcriber,
    Translator,
    open_agent,
)
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel

from bachataa_whatsapp.audit import AuditLog, Detail, open_audit
from bachataa_whatsapp.auth import COOKIE, Session, add_login, open_accounts
from bachataa_whatsapp.bot import Bot, State
from bachataa_whatsapp.config import WhatsAppConfig
from bachataa_whatsapp.disputes import KlerosConfig, add_disputes, open_disputes
from bachataa_whatsapp.events import Changes
from bachataa_whatsapp.keywords import Keyword, top_keywords
from bachataa_whatsapp.google_login import GoogleConfig, add_google_login, open_google_login
from bachataa_whatsapp.message_queue import open_queue
from bachataa_whatsapp.messages import (
    ConversationEntry,
    ConversationSummary,
    IncomingMessage,
    Media,
    open_messages,
)
from bachataa_whatsapp.profile import add_profile, open_profiles
from bachataa_whatsapp.reviews import Reviews
from bachataa_whatsapp.searches import Searches, count_searches
from bachataa_whatsapp.second_factor import add_second_factor, open_second_factor
from bachataa_whatsapp.settings import Settings, SettingsStore, open_settings
from bachataa_whatsapp.system import add_system, open_cache_counter


class Status(BaseModel):
    state: State
    qr: str | None
    account: str | None
    error: str | None
    # Whether the dashboard has the Searches and Keywords pages.
    show_searches: bool
    show_keywords: bool


def media_response(media: Media, range_header: str | None) -> Response:
    """Serve a recording, or the part of it that the browser asks for.

    Safari plays audio only from servers that answer range requests, and seeking needs them.
    """
    size = len(media.data)
    headers = {
        # The bytes come from outside: never let the browser take them for a page. They are
        # private too, so it keeps no copy.
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Accept-Ranges": "bytes",
    }
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", range_header or "")
    if match is None or not any(match.groups()):
        return Response(media.data, media_type=media.mime_type, headers=headers)
    first, last = match.groups()
    # "-500" means the last 500 bytes.
    start = int(first) if first else max(size - int(last), 0)
    end = min(int(last), size - 1) if first and last else size - 1
    if start > end:
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(
        media.data[start : end + 1], status_code=206, media_type=media.mime_type, headers=headers
    )


def settings_changes(audit: AuditLog, old: Settings, new: Settings) -> Detail:
    """Describe a change for the audit trail, without the instructions or phone numbers."""
    before, after = set(old.allowed_numbers), set(new.allowed_numbers)
    detail: Detail = {}
    if old.responding != new.responding:
        detail["responding"] = new.responding
    if old.instructions != new.instructions:
        detail["instructions_changed"] = True
    if added := after - before:
        detail["numbers_added"] = sorted(map(audit.pseudonym, added))
    if removed := before - after:
        detail["numbers_removed"] = sorted(map(audit.pseudonym, removed))
    return detail


def create_app(
    config: WhatsAppConfig,
    agent_config: AgentConfig,
    google_config: GoogleConfig,
    kleros_config: KlerosConfig,
    dashboard_dir: Path,
) -> FastAPI:
    data_dir = config.bachataa_data_dir
    admins = frozenset(google_config.admin_emails)
    changes = Changes()

    async def send_code(number: str, code: str) -> None:
        # The bot is created last.
        await app.state.bot.send_code(number, code)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The session file grants access to the WhatsApp account: keep it private.
        await asyncio.to_thread(data_dir.mkdir, mode=0o700, parents=True, exist_ok=True)
        async with (
            open_audit(data_dir) as audit,
            open_accounts(data_dir) as accounts,
            open_profiles(data_dir) as profiles,
            open_second_factor(data_dir, audit.key, send_code) as second_factor,
            open_google_login(google_config, config.dashboard_url) as google,
            open_settings(data_dir / "settings.sqlite3") as settings,
            open_messages(
                data_dir / "messages.sqlite3", partial(changes.notify, "messages")
            ) as messages,
            open_cache_counter(
                data_dir / "stats.sqlite3", partial(changes.notify, "system")
            ) as cache_counter,
            open_agent(
                data_dir / "agent.sqlite3",
                agent_config,
                on_send=audit.record_sending,
                on_cache=cache_counter.add,
            ) as agent,
            open_disputes(
                data_dir / "disputes.sqlite3",
                kleros_config,
                audit.record_sending,
                ToxicityChecker(agent_config, on_send=audit.record_sending).check,
            ) as disputes,
            # Last, so that it stops handling messages before the others close.
            open_queue(
                config, data_dir / "queue.sqlite3", partial(changes.notify, "system")
            ) as queue,
        ):
            app.state.audit, app.state.accounts = audit, accounts
            app.state.google, app.state.profiles = google, profiles
            app.state.second_factor = second_factor
            app.state.agent, app.state.queue = agent, queue
            app.state.cache_counter, app.state.disputes = cache_counter, disputes
            await accounts.end_google_sessions(admins)
            if google is None and not await accounts.exist():
                logger.warning("Nobody can sign in yet. Run: bachataa-whatsapp set-password NAME")
            allowed = settings.current.allowed_numbers
            missing = [n for n in config.user_whatsapp if n not in allowed]
            if missing:
                updated = settings.current.model_copy(
                    update={"allowed_numbers": allowed + missing}
                )
                detail = settings_changes(audit, settings.current, updated)
                async with audit.action("system", "settings.change", detail=detail):
                    await settings.save(updated)
            checker = ToxicityChecker(agent_config, on_send=audit.record_sending)
            reviews = Reviews(disputes, audit, checker.check)
            bot = Bot(
                data_dir / "whatsapp.sqlite3",
                agent,
                Translator(agent_config, on_send=audit.record_sending),
                Transcriber(agent_config),
                ImageReader(agent_config, on_send=audit.record_sending),
                settings,
                messages,
                config.server_whatsapp,
                queue,
                partial(changes.notify, "status"),
                reviews,
            )
            app.state.bot, app.state.settings, app.state.messages = bot, settings, messages
            following = asyncio.create_task(reviews.run(bot.may_notify, bot.notify))
            try:
                if settings.reconnect:
                    logger.info("Reconnecting to WhatsApp")
                    try:
                        await bot.start()
                    except Exception:
                        # The dashboard shows the error and can start the bot again.
                        logger.exception("Could not reconnect to WhatsApp")
                yield
            finally:
                following.cancel()
                await asyncio.wait([following])
                await bot.stop()

    app = FastAPI(title="Nevermore", lifespan=lifespan)
    app.state.changes = changes
    app.state.https = config.https

    # Added first, so that it runs after the two checks below.
    add_login(app)
    add_google_login(app, admins)
    add_second_factor(app)
    add_profile(app)
    add_system(app)
    add_disputes(app, agent_config)

    # Keep other websites open in the same browser out, also from the login itself:
    # the host check stops DNS rebinding, the second check stops cross-site requests.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def reject_cross_site(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        site = request.headers.get("sec-fetch-site", "none")
        if request.url.path.startswith("/api/") and site not in ("same-origin", "none"):
            return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
        return await call_next(request)

    async def record_view(request: Request, action: str, target: str | None = None) -> None:
        # Before the data is returned: what cannot be recorded is not shown.
        session: Session = request.state.session
        await app.state.audit.record_view(session.id, session.user.name, action, target)

    def current_status() -> Status:
        bot: Bot = app.state.bot
        return Status(
            state=bot.state,
            qr=bot.qr,
            account=bot.account,
            error=bot.error,
            show_searches=config.show_searches,
            show_keywords=config.show_keywords,
        )

    @app.get("/api/events", response_class=EventSourceResponse)
    async def get_events(request: Request) -> AsyncIterator[ServerSentEvent]:
        """Stream what changed. Nothing private is in it, so it is not in the audit trail."""

        async def signed_in() -> bool:
            # Asked again each time: signing out must end the stream too.
            return await app.state.accounts.session(request.cookies.get(COOKIE)) is not None

        async for topics in changes.listen(signed_in):
            # After losing the connection, browsers try again after `retry` milliseconds.
            yield ServerSentEvent(event="change", data=topics, retry=2000)

    @app.get("/api/status")
    async def get_status() -> Status:
        return current_status()

    @app.post("/api/start")
    async def start(request: Request) -> Status:
        async with app.state.audit.action(request.state.session.user.name, "bot.start"):
            await app.state.bot.start()
        return current_status()

    @app.post("/api/stop")
    async def stop(request: Request) -> Status:
        async with app.state.audit.action(request.state.session.user.name, "bot.stop"):
            await app.state.bot.stop()
            # Stopped on purpose: stay so after a restart. A shutdown does not come through here.
            await app.state.settings.save_reconnect(False)
        return current_status()

    @app.get("/api/settings")
    async def get_settings(request: Request) -> Settings:
        await record_view(request, "settings.view")
        return app.state.settings.current

    @app.put("/api/settings")
    async def put_settings(settings: Settings, request: Request) -> Settings:
        store: SettingsStore = app.state.settings
        audit: AuditLog = app.state.audit
        detail = settings_changes(audit, store.current, settings)
        async with audit.action(
            request.state.session.user.name, "settings.change", detail=detail
        ):
            await store.save(settings)
        return store.current

    @app.get("/api/messages")
    async def get_messages(request: Request) -> list[IncomingMessage]:
        await record_view(request, "messages.view")
        return await app.state.messages.latest()

    @app.get("/api/conversations")
    async def get_conversations(request: Request) -> list[ConversationSummary]:
        await record_view(request, "conversations.view")
        return await app.state.messages.conversations()

    @app.get("/api/conversations/{contact}")
    async def get_conversation(contact: str, request: Request) -> list[ConversationEntry]:
        await record_view(request, "conversation.view", app.state.audit.pseudonym(contact))
        return await app.state.messages.conversation(contact)

    @app.get("/api/keywords")
    async def get_keywords(request: Request) -> list[Keyword]:
        if not config.show_keywords:
            raise HTTPException(404, "Keywords are turned off")
        await record_view(request, "keywords.view")
        messages = await app.state.messages.translations()
        # It goes through every message: not on the event loop.
        return await asyncio.to_thread(top_keywords, messages)

    @app.get("/api/searches")
    async def get_searches(
        request: Request,
        # 0 means all time.
        days: Annotated[int, Query(ge=0, le=3650)] = 0,
        place: Annotated[str | None, Query(pattern="^[A-Z]{2}(-[A-Z]{2})?$")] = None,
    ) -> Searches:
        if not config.show_searches:
            raise HTTPException(404, "Searches are turned off")
        await record_view(request, "searches.view")
        since = time.time() - days * 24 * 3600 if days else 0
        messages = await app.state.messages.searches(since)
        own_number = app.state.bot.account or config.server_whatsapp
        return await asyncio.to_thread(count_searches, messages, own_number, place)

    @app.get("/api/messages/{message_id}/audio")
    async def get_audio(message_id: int, request: Request) -> Response:
        audio = await app.state.messages.audio(message_id)
        if audio is None:
            raise HTTPException(404, "This message has no recording")
        await record_view(request, "recording.view", str(message_id))
        return media_response(audio, request.headers.get("range"))

    if dashboard_dir.is_dir():
        app.mount("/", StaticFiles(directory=dashboard_dir, html=True))
    else:
        logger.warning("No dashboard at {}. Build it: npm run build in frontend/", dashboard_dir)
    return app
