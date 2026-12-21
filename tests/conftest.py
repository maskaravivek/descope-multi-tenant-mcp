"""Test harness.

The server runs exactly as in production (DescopeProvider, the same tools,
the real HTTP stack, a real Postgres) except for one thing: its token verifier
trusts a locally generated RSA key instead of Descope's JWKS. That lets the
tests mint tokens shaped like Descope's (`dct`, `tenants`, `scope`) for any
tenant and scope combination without a browser login.
"""

import os
import subprocess
import sys
from pathlib import Path

import httpx2 as httpx
import psycopg
import pytest
from fastmcp.server.auth.providers.descope import DescopeProvider
from fastmcp.server.auth.providers.jwt import JWTVerifier, RSAKeyPair
from fastmcp.utilities.tests import asgi_server

from invoicehub.config import SCOPES, Settings
from invoicehub.server import create_server

ROOT = Path(__file__).resolve().parent.parent
PROJECT_ID = "Ptestproject000000000000000"
ISSUER = f"https://api.descope.com/v1/apps/{PROJECT_ID}"
ADMIN_DATABASE_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/invoicehub"
)
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://invoicehub_app:invoicehub_app@localhost:5433/invoicehub"
)
ACME = os.environ.get("ACME_TENANT_ID", "acme")
GLOBEX = os.environ.get("GLOBEX_TENANT_ID", "globex")
ALL_SCOPES = list(SCOPES)


@pytest.fixture(scope="session")
def keypair() -> RSAKeyPair:
    return RSAKeyPair.generate()


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    try:
        psycopg.connect(ADMIN_DATABASE_URL, connect_timeout=3).close()
    except psycopg.OperationalError:
        pytest.exit("Postgres is not running. Start it with: docker compose up -d", 1)
    subprocess.run([sys.executable, str(ROOT / "db" / "seed.py")], check=True)


@pytest.fixture(scope="session")
def invoice_ids(seeded_db) -> dict[tuple[str, str], int]:
    """(tenant, number) -> id, read with the admin role (bypasses RLS)."""
    with psycopg.connect(ADMIN_DATABASE_URL) as conn:
        rows = conn.execute("SELECT tenant_id, number, id FROM invoices").fetchall()
    return {(t, n): i for t, n, i in rows}


@pytest.fixture(scope="session")
async def server(keypair):
    settings = Settings(
        descope_config_url=f"{ISSUER}/.well-known/openid-configuration",
        server_url="http://127.0.0.1",
        database_url=DATABASE_URL,
    )
    auth = DescopeProvider(
        config_url=settings.descope_config_url,
        base_url=settings.server_url,
        scopes_supported=SCOPES,
        token_verifier=JWTVerifier(
            public_key=keypair.public_key,
            issuer=ISSUER,
            audience=PROJECT_ID,
            algorithm="RS256",
        ),
    )
    mcp = create_server(settings, auth=auth)
    async with asgi_server(mcp) as running:
        yield running


@pytest.fixture(scope="session")
def make_token(keypair):
    """Mint a Descope-shaped access token."""

    def _make(
        *,
        dct: str | None,
        scopes: list[str],
        tenants: list[str] | None = None,
        sub: str = "U-test-user",
        audience: str = PROJECT_ID,
        issuer: str = ISSUER,
        expires_in_seconds: int = 600,
    ) -> str:
        claims: dict = {}
        if dct is not None:
            claims["dct"] = dct
        member_of = tenants if tenants is not None else ([dct] if dct else [])
        claims["tenants"] = {t: {"roles": [], "permissions": []} for t in member_of}
        return keypair.create_token(
            subject=sub,
            issuer=issuer,
            audience=audience,
            scopes=scopes,
            expires_in_seconds=expires_in_seconds,
            additional_claims=claims,
        )

    return _make


@pytest.fixture(scope="session")
def connect(server, make_token):
    """`connect(dct=..., scopes=[...])` -> an MCP client for that token."""

    def _connect(*, headers: dict[str, str] | None = None, **token_kwargs):
        token = make_token(**token_kwargs)
        return server.client(
            headers={"Authorization": f"Bearer {token}", **(headers or {})}
        )

    return _connect


@pytest.fixture(scope="session")
def raw_http(server):
    """Plain HTTP client into the ASGI app, for testing 401s."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app), base_url="http://127.0.0.1"
    )
