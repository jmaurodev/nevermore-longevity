"""The MCP server: one tool, behind a key, with a daily limit."""

import asyncio
import hmac
import time
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from bachataa_agent import AgentConfig, BaseConfig, open_agent
from loguru import logger
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, SecretStr
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

DAY = 24 * 60 * 60
# Written by us, so that it is there whatever the model writes.
NOTICE = (
    "Information from Nevermore, written by an AI model from the sources above. It can be wrong "
    "and is not a diagnosis. Ask a doctor or pharmacist before you start or stop a treatment."
)


class MCPConfig(BaseConfig):
    # What callers send as "Authorization: Bearer <key>". There is no default on purpose.
    mcp_api_key: SecretStr = Field(min_length=32)
    mcp_host: str = "127.0.0.1"
    mcp_port: int = Field(default=8080, ge=1, le=65535)
    # Every check costs money at Anthropic. Counted since the start, in 24-hour periods.
    mcp_daily_limit: int = Field(default=200, ge=1)
    mcp_concurrency: int = Field(default=4, ge=1)
    # Seconds that one check may take.
    mcp_timeout: int = Field(default=90, ge=1)


class DailyLimit:
    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._started = time.monotonic()
        self._used = 0

    def take(self) -> bool:
        """Count one check. Return whether it is still allowed."""
        now = time.monotonic()
        if now - self._started >= DAY:
            self._started, self._used = now, 0
        if self._used >= self._limit:
            return False
        self._used += 1
        return True


class RequireKey:
    """Refuses requests without the key, except to /health."""

    def __init__(self, app: ASGIApp, key: SecretStr) -> None:
        self._app = app
        self._expected = f"Bearer {key.get_secret_value()}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            if scope["path"] == "/health":
                await PlainTextResponse("ok")(scope, receive, send)
                return
            sent = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(sent, self._expected):
                refusal = JSONResponse(
                    {"error": "Missing or wrong key"}, 401, {"WWW-Authenticate": "Bearer"}
                )
                await refusal(scope, receive, send)
                return
        await self._app(scope, receive, send)


def create_app(config: MCPConfig, agent_config: AgentConfig | None = None) -> ASGIApp:
    agent_config = agent_config or AgentConfig()
    limit = DailyLimit(config.mcp_daily_limit)
    slots = asyncio.Semaphore(config.mcp_concurrency)
    server = MCPServer(
        "nevermore",
        title="Nevermore",
        instructions="Checks health claims against PubMed, NCCIH fact sheets and openFDA.",
        # The HTTP client logs addresses at INFO, and those hold search words.
        log_level="WARNING",
    )

    @server.tool(
        title="Check a health claim",
        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True),
    )
    async def check_health_claim(
        claim: Annotated[
            str,
            Field(
                min_length=3,
                max_length=500,
                description="The claim or question, in any language, such as 'Does turmeric cure "
                "arthritis?'. Leave out names, document numbers and other personal details.",
            ),
        ],
    ) -> str:
        """Check a health claim against medical sources.

        Returns a verdict, the risk and links, in the language of the claim. Takes about
        10 to 40 seconds. Show the links and the notice at the end to the user.
        """
        if not limit.take():
            raise ToolError("The daily limit of checks is reached. Try again tomorrow.")
        started = time.monotonic()
        try:
            # In memory and only for this check: nothing of it is kept.
            async with (
                asyncio.timeout(config.mcp_timeout),
                slots,
                open_agent(Path(":memory:"), agent_config) as agent,
            ):
                reply = await agent.reply(uuid4().hex, claim, use_cache=False)
        except Exception as error:
            # Only the type: a message could quote the claim.
            logger.error("A check failed: {}", type(error).__name__)
            raise ToolError("The claim could not be checked now. Try again later.") from None
        logger.info("Checked a claim in {:.0f} s", time.monotonic() - started)
        return f"{reply.text}\n\n{NOTICE}"

    app = server.streamable_http_app(
        stateless_http=True, json_response=True, host=config.mcp_host
    )
    return RequireKey(app, config.mcp_api_key)
