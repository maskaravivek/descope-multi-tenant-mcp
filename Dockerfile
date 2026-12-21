FROM python:3.11.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.0 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first, so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY invoicehub ./invoicehub
COPY server.py ./

# Required at runtime: DESCOPE_CONFIG_URL, SERVER_URL (public HTTPS URL), DATABASE_URL
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "fastmcp", "run", "server.py", "--transport", "http", "--host", "0.0.0.0", "--port", "8000"]
