"""Lets other assistants check health claims with Nevermore, over MCP."""

import uvicorn

from nevermore_mcp.server import MCPConfig, create_app


def main() -> None:
    config = MCPConfig()
    # The host is a container: only its own port is open to the outside.
    uvicorn.run(create_app(config), host=config.mcp_host, port=config.mcp_port)
