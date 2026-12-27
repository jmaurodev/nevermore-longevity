# Build from the repository root: docker build --platform linux/amd64 -f apps/mcp/Dockerfile .
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY apps apps
RUN uv sync --frozen --no-dev --no-editable --no-cache --package nevermore-mcp
RUN useradd --system nevermore
USER nevermore
ENV PATH=/app/.venv/bin:$PATH MCP_HOST=0.0.0.0 MCP_PORT=8080
# Secrets (MCP_API_KEY, ANTHROPIC_API_KEY) are set where it runs, never here.
ENV BRAIN_MODEL=claude-haiku-5-5 BRAIN_EFFORT=high \
    CLAIM_FIELDS='["product", "claimed_effect", "target_condition", "claim_strength", "verbatim_quote", "risk_category"]' \
    VERDICTS='["SUPPORTED", "UNSUPPORTED", "EXAGGERATED", "CONTRADICTED", "DANGEROUS"]' \
    RISK_TIERS='["LOW", "MODERATE", "HIGH", "CRITICAL"]'
EXPOSE 8080
CMD ["nevermore-mcp"]
