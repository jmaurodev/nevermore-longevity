"""Keeps messages in RabbitMQ until they are answered, so that a crash does not lose them.

Only messages of people the bot may answer get here, without recordings or images. While
RabbitMQ is not available, messages are handled right away instead. What was already done for
a message is noted in SQLite, because RabbitMQ delivers it again after a crash.
"""

import asyncio
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import aiosqlite
from aio_pika import DeliveryMode, Message, connect
from aio_pika.abc import (
    AbstractChannel,
    AbstractConnection,
    AbstractExchange,
    AbstractIncomingMessage,
)
from loguru import logger
from neonize.aioze.events import MessageEv
from opentelemetry import trace

from bachataa_whatsapp.config import WhatsAppConfig

tracer = trace.get_tracer(__name__)

QUEUE = "bachataa.messages"
# Includes attempts cut short by a crash.
MAX_ATTEMPTS = 3
RETRY_DELAY = 2
# Waits between attempts to send a reply while WhatsApp is disconnected.
SEND_DELAYS = (2, 5, 10, 20)
# Messages held here at a time, most of them waiting for an earlier one of their chat.
PREFETCH = 100
# RabbitMQ runs on this computer. Waiting longer would delay every reply when it hangs.
PUBLISH_TIMEOUT = 2
CONNECT_TIMEOUT = 5
RECONNECT_DELAY = 5
HEARTBEAT = 20
# How long to remember what was done for a message.
PROGRESS_SECONDS = 7 * 24 * 3600

# What is needed to download a file. Leaves out previews, which are images themselves.
MEDIA_FIELDS = (
    "URL",
    "directPath",
    "mediaKey",
    "mediaKeyTimestamp",
    "fileSHA256",
    "fileEncSHA256",
    "fileLength",
    "mimetype",
)

type Handler = Callable[[MessageEv], Awaitable[None]]


class Progress:
    """Notes in SQLite which steps are done for each message."""

    def __init__(self, db: aiosqlite.Connection) -> None:
        self._db = db

    async def record(self, key: str, step: str) -> bool:
        """Note a step. Return False if it was noted before."""
        cursor = await self._db.execute(
            "INSERT OR IGNORE INTO progress (message, step, at) VALUES (?, ?, ?)",
            (key, step, time.time()),
        )
        await self._db.commit()
        return cursor.rowcount == 1

    async def forget(self, key: str, step: str) -> None:
        await self._db.execute("DELETE FROM progress WHERE message = ? AND step = ?", (key, step))
        await self._db.commit()

    async def is_finished(self, key: str) -> bool:
        async with self._db.execute(
            "SELECT 1 FROM progress WHERE message = ? AND step IN ('reply', 'done')", (key,)
        ) as cursor:
            return await cursor.fetchone() is not None

    async def count_attempt(self, key: str) -> int:
        # Fetched in one call: a statement left open would make commits of other tasks fail.
        rows = await self._db.execute_fetchall(
            "INSERT INTO progress (message, step, at) VALUES (?, 'attempt', ?) "
            "ON CONFLICT (message, step) DO UPDATE SET count = count + 1 RETURNING count",
            (key, time.time()),
        )
        await self._db.commit()
        return next(iter(rows))[0]

    async def finished_since(self, at: float) -> tuple[int, float | None]:
        """Return how many messages were finished, and the seconds that took on average."""
        async with self._db.execute(
            "SELECT COUNT(*), AVG(done.at - attempt.at) FROM progress AS done "
            "LEFT JOIN progress AS attempt "
            "ON attempt.message = done.message AND attempt.step = 'attempt' "
            "WHERE done.step = 'done' AND done.at >= ?",
            (at,),
        ) as cursor:
            row = await cursor.fetchone()
        return (row[0], row[1]) if row else (0, None)

    async def uncount_attempt(self, key: str) -> None:
        await self._db.execute(
            "UPDATE progress SET count = count - 1 WHERE message = ? AND step = 'attempt'", (key,)
        )
        await self._db.commit()


# The message being handled. Unset when the app runs without a queue.
_current: ContextVar[tuple[Progress, str] | None] = ContextVar("current_message", default=None)


async def once(step: str) -> bool:
    """Return whether the current message still needs this step, and note it as done."""
    current = _current.get()
    return current is None or await current[0].record(current[1], step)


async def send_once(send: Callable[[], Awaitable[Any]], allowed: Callable[[], bool]) -> bool:
    """Send the reply to the current message, unless an earlier attempt may have sent it.

    `allowed` is asked right before sending. Returns whether the reply was sent.
    """
    current = _current.get()
    for delay in (*SEND_DELAYS, None):
        # Noted first: after a crash in between, no reply is better than a second one.
        try:
            needed = await once("reply")
        except asyncio.CancelledError:
            # The bot is being stopped and nothing was sent yet: reply after the next start.
            if current is not None:
                await current[0].forget(current[1], "reply")
            raise
        if not needed or not allowed():
            return False
        try:
            await send()
            return True
        except Exception as error:
            # Only this error of whatsmeow is certain to mean that nothing was sent.
            if current is None or delay is None or "websocket not connected" not in str(error):
                raise
            logger.warning("WhatsApp is disconnected, will try to send the reply again")
            await current[0].forget(current[1], "reply")
            await asyncio.sleep(delay)
    return False


def _reduce(event: MessageEv) -> MessageEv:
    """Copy only what is needed to answer a message."""
    reduced = MessageEv()
    reduced.Info.ID = event.Info.ID
    reduced.Info.Timestamp = event.Info.Timestamp
    source, target = event.Info.MessageSource, reduced.Info.MessageSource
    target.Chat.CopyFrom(source.Chat)
    target.Sender.CopyFrom(source.Sender)
    target.SenderAlt.CopyFrom(source.SenderAlt)
    target.IsFromMe, target.IsGroup = source.IsFromMe, source.IsGroup

    if text := event.Message.conversation or event.Message.extendedTextMessage.text:
        reduced.Message.conversation = text
    for kind, extra in (("audioMessage", "seconds"), ("imageMessage", "caption")):
        if event.Message.HasField(kind):
            media, copy = getattr(event.Message, kind), getattr(reduced.Message, kind)
            copy.SetInParent()
            for field in (*MEDIA_FIELDS, extra):
                if media.HasField(field):
                    setattr(copy, field, getattr(media, field))
    return reduced


class Item(NamedTuple):
    """A message that is waiting or being handled."""

    thread_id: str
    accepted_at: float
    working: bool


class MessageQueue:
    def __init__(
        self,
        url: str,
        ttl: float,
        concurrency: int,
        progress: Progress,
        on_change: Callable[[], None] = lambda: None,
    ) -> None:
        self.concurrency = concurrency
        # Called when messages come, start or finish, and when the connection changes.
        self._on_change = on_change
        # What is waiting or being handled, in the order in which it arrived.
        self._items: dict[object, Item] = {}
        # Used to ask RabbitMQ how many messages it holds.
        self._channel: AbstractChannel | None = None
        self._url = url
        self._ttl = ttl
        self._progress = progress
        # Set while WhatsApp is connected.
        self._handler: Handler | None = None
        # Set while messages can be queued.
        self._exchange: AbstractExchange | None = None
        self._consumer: AbstractChannel | None = None
        self._failed = False
        # Wakes `run` after a change of the handler or a failure.
        self._changed = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()
        self._closing: set[asyncio.Task[None]] = set()
        # Keeps the order in which messages arrived.
        self._publishing = asyncio.Lock()
        # One message at a time per chat, and a limited number of chats at a time.
        self._chat_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._slots = asyncio.Semaphore(concurrency)

    @property
    def connected(self) -> bool:
        return self._exchange is not None

    @property
    def consuming(self) -> bool:
        return self._consumer is not None

    def items(self) -> list[Item]:
        return list(self._items.values())

    async def stored(self) -> int | None:
        """Return how many messages RabbitMQ has not handed over yet, or None if unknown."""
        channel = self._channel
        if channel is None or not self.connected:
            return None
        try:
            async with asyncio.timeout(PUBLISH_TIMEOUT):
                queue = await channel.declare_queue(QUEUE, durable=True)
        except Exception as error:
            logger.debug("Could not count queued messages: {}", type(error).__name__)
            return None
        return queue.declaration_result.message_count

    async def finished_since(self, at: float) -> tuple[int, float | None]:
        return await self._progress.finished_since(at)

    def resume(self, handler: Handler) -> None:
        """Start handling queued messages."""
        self._handler = handler
        self._changed.set()

    def pause(self) -> None:
        """Stop handling messages. Unfinished ones go back to the queue."""
        self._handler = None
        for task in self._tasks:
            task.cancel()
        self._close_consumer()
        self._changed.set()

    async def submit(self, thread_id: str, event: MessageEv) -> None:
        """Queue a message, or handle it right away if that fails."""
        event = _reduce(event)
        if not event.Message.ListFields():
            return
        accepted_at = time.time()
        if not await self._publish(thread_id, event, accepted_at):
            logger.warning("Handling a message without the queue")
            await self._work(thread_id, event, accepted_at)

    async def _publish(self, thread_id: str, event: MessageEv, accepted_at: float) -> bool:
        async with self._publishing:
            if self._exchange is None:
                return False
            message = Message(
                event.SerializePartialToString(),
                delivery_mode=DeliveryMode.PERSISTENT,
                expiration=self._ttl,
                message_id=event.Info.ID,
                headers={"thread": thread_id, "accepted_at": accepted_at},
            )
            try:
                async with asyncio.timeout(PUBLISH_TIMEOUT):
                    await self._exchange.publish(message, QUEUE)
            except Exception as error:
                logger.warning("Could not queue a message: {}", type(error).__name__)
                self._fail()
                return False
            return True

    async def _work(self, thread_id: str, event: MessageEv, accepted_at: float) -> bool:
        """Handle a message. Return False if it has to stay in the queue."""
        # Not the ID of the message: that can be here twice after a lost connection.
        token = object()
        self._items[token] = Item(thread_id, accepted_at, working=False)
        self._on_change()
        try:
            return await self._handle_in_turn(token, thread_id, event, accepted_at)
        finally:
            del self._items[token]
            self._on_change()

    def _mark(self, item: object, working: bool) -> None:
        self._items[item] = self._items[item]._replace(working=working)
        self._on_change()

    async def _handle_in_turn(
        self, item: object, thread_id: str, event: MessageEv, accepted_at: float
    ) -> bool:
        key = f"{thread_id}/{event.Info.ID}"
        async with self._chat_locks[thread_id]:
            while True:
                async with self._slots:
                    if (handler := self._handler) is None:
                        return False
                    if await self._progress.is_finished(key):
                        return True
                    if time.time() - accepted_at > self._ttl:
                        logger.info("Skipped a message that waited too long")
                        return True
                    if await self._progress.count_attempt(key) > MAX_ATTEMPTS:
                        logger.error("Dropped a message after {} attempts", MAX_ATTEMPTS)
                        return True
                    self._mark(item, working=True)
                    token = _current.set((self._progress, key))
                    try:
                        await handler(event)
                        await self._progress.record(key, "done")
                        return True
                    except asyncio.CancelledError:
                        # Stopping the bot is not the fault of the message.
                        await self._progress.uncount_attempt(key)
                        raise
                    except Exception:
                        logger.exception("Failed to handle a message")
                    finally:
                        _current.reset(token)
                        self._mark(item, working=False)
                await asyncio.sleep(RETRY_DELAY)

    async def _receive(self, channel: AbstractChannel, message: AbstractIncomingMessage) -> None:
        # A channel being closed can still deliver. Those messages come again on the next one,
        # and handling them now could overtake earlier ones.
        if self._handler is None or channel is not self._consumer:
            return
        # The library cancels its own tasks when the connection is lost. This one goes on, and
        # the message is skipped when it is delivered again.
        task = asyncio.create_task(self._deliver(message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _deliver(self, message: AbstractIncomingMessage) -> None:
        with tracer.start_as_current_span("whatsapp.message"):
            try:
                event = MessageEv.FromString(message.body)
                headers: dict[str, Any] = dict(message.headers)
                finished = await self._work(
                    str(headers["thread"]), event, float(headers["accepted_at"])
                )
            except Exception:
                logger.exception("Dropped a message that could not be processed")
                finished = True
            if finished:
                try:
                    await message.ack()
                except Exception as error:
                    # Delivered again after reconnecting, and skipped then.
                    logger.debug("Could not acknowledge a message: {}", type(error).__name__)

    async def run(self) -> None:
        """Stay connected to RabbitMQ until cancelled."""
        available = True
        while True:
            connection: AbstractConnection | None = None
            self._failed = False
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    connection = await connect(self._url, heartbeat=HEARTBEAT)
                    channel = await connection.channel(on_return_raises=True)
                    await channel.declare_queue(QUEUE, durable=True)
                channel.close_callbacks.add(lambda *_: self._fail())
                while not self._failed:
                    self._changed.clear()
                    async with asyncio.timeout(CONNECT_TIMEOUT):
                        await self._update_consumer(connection)
                    if self._exchange is None and not self._failed:
                        self._exchange, available = channel.default_exchange, True
                        self._channel = channel
                        logger.info("Connected to RabbitMQ")
                    self._on_change()
                    await self._changed.wait()
                raise ConnectionError
            except Exception as error:
                if available:
                    logger.warning(
                        "RabbitMQ is not available, messages are handled without it: {}",
                        type(error).__name__,
                    )
                available = False
            finally:
                self._exchange = self._consumer = self._channel = None
                self._on_change()
                if connection is not None:
                    await _close(connection)
            await asyncio.sleep(RECONNECT_DELAY)

    async def _update_consumer(self, connection: AbstractConnection) -> None:
        # Closing a channel returns its messages. Those must be back in the queue before
        # another one opens, or later messages would overtake them.
        if self._closing:
            await asyncio.wait(self._closing)
        handler = self._handler
        if handler is None or self._consumer is not None:
            return
        channel = await connection.channel()
        self._consumer = channel
        channel.close_callbacks.add(lambda *_: self._consumer is channel and self._fail())
        try:
            await channel.set_qos(PREFETCH)
            queue = await channel.get_queue(QUEUE, ensure=False)
            await queue.consume(partial(self._receive, channel))
        except Exception:
            # Fails too when `pause` has closed the channel. That is not a broken connection.
            if self._consumer is channel:
                raise
        if self._handler is not handler:
            # Paused meanwhile, so some messages may have been ignored.
            self._close_consumer()
            self._changed.set()

    def _close_consumer(self) -> None:
        channel, self._consumer = self._consumer, None
        if channel is not None:
            task = asyncio.create_task(_close(channel))
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    def _fail(self) -> None:
        """Handle messages directly until `run` has connected again."""
        self._exchange = None
        self._failed = True
        self._changed.set()

    async def drain(self) -> None:
        """Wait until the tasks cancelled by `pause` have ended."""
        if tasks := self._tasks | self._closing:
            await asyncio.wait(tasks)


async def _close(resource: AbstractConnection | AbstractChannel) -> None:
    with suppress(Exception):
        async with asyncio.timeout(PUBLISH_TIMEOUT):
            await resource.close()


@asynccontextmanager
async def open_queue(
    config: WhatsAppConfig, db_path: Path, on_change: Callable[[], None] = lambda: None
) -> AsyncIterator[MessageQueue | None]:
    if config.rabbitmq_url is None:
        logger.warning("RABBITMQ_URL is not set: messages are lost if the bot stops meanwhile")
        yield None
        return
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS progress (message TEXT NOT NULL, step TEXT NOT NULL, "
            "count INTEGER NOT NULL DEFAULT 1, at REAL NOT NULL, PRIMARY KEY (message, step))"
        )
        await db.execute("DELETE FROM progress WHERE at < ?", (time.time() - PROGRESS_SECONDS,))
        await db.commit()
        url = str(config.rabbitmq_url.get_secret_value())
        queue = MessageQueue(
            url, config.queue_ttl, config.queue_concurrency, Progress(db), on_change
        )
        runner = asyncio.create_task(queue.run())
        try:
            yield queue
        finally:
            queue.pause()
            await queue.drain()
            runner.cancel()
            await asyncio.wait([runner])
