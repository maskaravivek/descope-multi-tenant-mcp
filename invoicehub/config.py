"""Settings, read from the environment once at startup."""

import os
from dataclasses import dataclass

SCOPES = ["invoices:read", "invoices:write", "reports:read"]


@dataclass(frozen=True)
class Settings:
    descope_config_url: str
    server_url: str
    database_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            # Agentic Identity Hub -> MCP Servers -> your server -> Connection Information
            descope_config_url=os.environ["DESCOPE_CONFIG_URL"],
            # Public URL of this server, without the /mcp path.
            server_url=os.environ.get("SERVER_URL", "http://localhost:8000"),
            # Connect as the non-owner app role so row-level security applies.
            database_url=os.environ.get(
                "DATABASE_URL",
                "postgresql://invoicehub_app:invoicehub_app@localhost:5433/invoicehub",
            ),
        )
