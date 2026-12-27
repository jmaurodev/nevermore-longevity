# Nevermore as an MCP service

Lets other assistants, such as an existing chatbot, check health claims with Nevermore. It speaks MCP (Streamable HTTP) at `/mcp` and has one tool, `check_health_claim`, which returns a verdict, the risk and links to the sources. `/health` answers `ok` without a key.

It is separate from the WhatsApp app: it has no access to its chats, and opens no disputes. The text of a claim goes to Anthropic, and search words go to PubMed, NCCIH and openFDA. Nothing is kept after a check, and claims are never logged.

## Run

From the repository root, with `ANTHROPIC_API_KEY` and the three lists for assessing claims in `.env` (see `.env.example`):

```sh
export MCP_API_KEY=$(openssl rand -hex 32)
uv run --package nevermore-mcp nevermore-mcp   # http://127.0.0.1:8080/mcp
```

As a container, which holds the lists already:

```sh
docker build --platform linux/amd64 -f apps/mcp/Dockerfile -t nevermore-mcp .
docker run -p 8080:8080 -e MCP_API_KEY -e ANTHROPIC_API_KEY nevermore-mcp
```

Callers send `Authorization: Bearer <MCP_API_KEY>`. Use HTTPS in front of it, or the key can be read on the way.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MCP_API_KEY` | none | Key that callers must send, at least 32 characters. Required |
| `MCP_HOST`, `MCP_PORT` | `127.0.0.1`, `8080` | Where it listens. The container uses `0.0.0.0` |
| `MCP_DAILY_LIMIT` | `200` | Checks per 24 hours, because each one costs money. A restart resets the count |
| `MCP_CONCURRENCY` | `4` | Checks at the same time |
| `MCP_TIMEOUT` | `90` | Seconds one check may take |
