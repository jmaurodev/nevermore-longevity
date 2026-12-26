"""Tells the app about data that is about to leave this computer, for its audit trail.

It hooks into the Claude models and the HTTP clients, so that every request is noticed. If the
app raises an error, nothing is sent.
"""

from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import BaseMessage

# Gets the receiver, and details that never include what is sent.
type OnSend = Callable[[str, dict[str, str | int]], Awaitable[None]]


class ModelCalls(AsyncCallbackHandler):
    """Reports every call of a Claude model."""

    # Without this, LangChain logs errors and sends anyway.
    raise_error = True

    def __init__(self, on_send: OnSend, model: str, purpose: str) -> None:
        self._on_send = on_send
        self._model = model
        self._purpose = purpose

    async def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[BaseMessage]], **kwargs: Any
    ) -> None:
        await self._on_send(
            "Anthropic",
            {
                "purpose": self._purpose,
                "model": self._model,
                # Shows how much of the conversation goes along. Leaves out the system prompt.
                "messages": sum(m.type != "system" for batch in messages for m in batch),
            },
        )


def request_hooks(on_send: OnSend | None) -> dict[str, list[Callable[..., Any]]]:
    """Return the event hooks for an HTTP client that report each of its requests."""
    if on_send is None:
        return {}

    async def report(request: httpx2.Request) -> None:
        # Only the host: the rest of an address can hold the search words.
        await on_send(request.url.host, {"purpose": "lookup"})

    return {"request": [report]}
