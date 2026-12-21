"""Entry point: `uv run fastmcp run server.py --transport http --port 8000`."""

from invoicehub.config import Settings
from invoicehub.server import create_server

mcp = create_server(Settings.from_env())

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)
