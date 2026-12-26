"""Creates Claude chat models."""

from typing import Any

from langchain_anthropic import ChatAnthropic

from bachataa_agent.config import AgentConfig
from bachataa_agent.outgoing import ModelCalls, OnSend


def claude(
    config: AgentConfig,
    model: str,
    effort: str,
    purpose: str,
    on_send: OnSend | None = None,
    **options: Any,
) -> ChatAnthropic:
    """Create a model. `on_send` is told of each call, with its `purpose`."""
    callbacks = [ModelCalls(on_send, model, purpose)] if on_send else None
    credentials = {"api_key": config.anthropic_api_key} if config.anthropic_api_key else {}
    return ChatAnthropic(
        model=model,
        effort=effort,
        max_tokens=16000,
        callbacks=callbacks,
        **credentials,
        **options,
    )
