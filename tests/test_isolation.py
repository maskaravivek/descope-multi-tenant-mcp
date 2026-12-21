"""Tenant isolation tests.

Each test plays one scenario from the tutorial:
- Acme users get every scope; Globex users get `invoices:read` only (the
  Access Policy rules in Descope).
- Carol belongs to both tenants and picks one at consent.
- Attackers try to reach another tenant through IDs, arguments and headers.
"""

import pytest
from fastmcp.exceptions import ToolError

from tests.conftest import ACME, ALL_SCOPES, GLOBEX

ACME_SCOPES = ALL_SCOPES  # Access Policy rule 1
GLOBEX_SCOPES = ["invoices:read"]  # Access Policy rule 2


async def tool_names(client) -> set[str]:
    return {t.name for t in await client.list_tools()}


# --- Authentication --------------------------------------------------------


async def test_no_token_is_rejected_with_oauth_challenge(raw_http):
    resp = await raw_http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp.status_code == 401
    # The challenge points MCP clients at the protected resource metadata,
    # which is how they discover Descope as the authorization server.
    assert "resource_metadata=" in resp.headers["www-authenticate"]


async def test_protected_resource_metadata_points_at_descope(raw_http):
    resp = await raw_http.get("/.well-known/oauth-protected-resource/mcp")
    assert resp.status_code == 200
    body = resp.json()
    assert body["authorization_servers"][0].startswith("https://api.descope.com/v1/apps/")
    assert set(body["scopes_supported"]) == set(ALL_SCOPES)


@pytest.mark.parametrize(
    "bad",
    [
        {"audience": "some-other-project"},
        {"issuer": "https://evil.example.com"},
        {"expires_in_seconds": -60},
    ],
    ids=["wrong-audience", "wrong-issuer", "expired"],
)
async def test_invalid_tokens_are_rejected(raw_http, make_token, bad):
    token = make_token(dct=ACME, scopes=ACME_SCOPES, **bad)
    resp = await raw_http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 401


# --- Scopes: tool lists are filtered, and execution is enforced ------------


async def test_acme_sees_every_tool(connect):
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        assert await tool_names(client) == {
            "whoami",
            "list_invoices",
            "get_invoice",
            "create_invoice",
            "revenue_report",
        }


async def test_globex_only_sees_read_tools(connect):
    async with connect(dct=GLOBEX, scopes=GLOBEX_SCOPES) as client:
        assert await tool_names(client) == {"whoami", "list_invoices", "get_invoice"}


@pytest.mark.parametrize("tool,args", [
    ("create_invoice", {"customer": "Sneaky", "amount": 1}),
    ("revenue_report", {}),
])
async def test_hidden_tools_cannot_be_called_directly(connect, tool, args):
    """Hiding a tool isn't enough: calling it by name must fail too."""
    async with connect(dct=GLOBEX, scopes=GLOBEX_SCOPES) as client:
        with pytest.raises(ToolError):
            await client.call_tool(tool, args)


# --- Data isolation --------------------------------------------------------


async def test_each_tenant_lists_only_its_own_invoices(connect):
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        acme = (await client.call_tool("list_invoices", {})).structured_content["result"]
    async with connect(dct=GLOBEX, scopes=GLOBEX_SCOPES) as client:
        globex = (await client.call_tool("list_invoices", {})).structured_content["result"]

    acme_customers = {i["customer"] for i in acme}
    globex_customers = {i["customer"] for i in globex}
    assert {"Wayne Enterprises", "Stark Industries", "Wonka Industries"} <= acme_customers
    assert globex_customers == {"Initech", "Umbrella Corp"}
    assert not acme_customers & globex_customers


async def test_other_tenants_invoice_ids_look_nonexistent(connect, invoice_ids):
    """IDOR: Acme guesses Globex's invoice ID."""
    globex_id = invoice_ids[(GLOBEX, "INV-0002")]
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        with pytest.raises(ToolError, match=f"Invoice {globex_id} not found"):
            await client.call_tool("get_invoice", {"invoice_id": globex_id})
        # ...and gets the same error as for an ID that doesn't exist at all.
        with pytest.raises(ToolError, match="Invoice 999999 not found"):
            await client.call_tool("get_invoice", {"invoice_id": 999999})


async def test_created_invoice_is_invisible_to_other_tenant(connect):
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        created = (
            await client.call_tool("create_invoice", {"customer": "Acme-only Ltd", "amount": 42.5})
        ).structured_content
        assert created["amount"] == "42.50 USD"

    async with connect(dct=GLOBEX, scopes=GLOBEX_SCOPES) as client:
        with pytest.raises(ToolError, match="not found"):
            await client.call_tool("get_invoice", {"invoice_id": created["id"]})
        rows = (await client.call_tool("list_invoices", {})).structured_content["result"]
        assert "Acme-only Ltd" not in {r["customer"] for r in rows}


async def test_revenue_report_covers_only_own_tenant(connect):
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        report = (await client.call_tool("revenue_report", {})).structured_content
    assert report["tenant_id"] == ACME
    # Umbrella Corp's 27,000.00 (Globex) must not be counted.
    assert all("27,000.00" not in row["total"] for row in report["breakdown"])


# --- Tenant selection: one user, two tenants -------------------------------


async def test_multi_tenant_user_sees_the_tenant_selected_at_consent(connect):
    """Carol is in both tenants; `dct` decides which one she's acting in."""
    carol = {"sub": "U-carol", "tenants": [ACME, GLOBEX]}

    async with connect(dct=ACME, scopes=ACME_SCOPES, **carol) as client:
        me = (await client.call_tool("whoami", {})).structured_content
        rows = (await client.call_tool("list_invoices", {})).structured_content["result"]
        assert me["tenant_id"] == ACME
        assert "Wayne Enterprises" in {r["customer"] for r in rows}
        assert "create_invoice" in await tool_names(client)

    async with connect(dct=GLOBEX, scopes=GLOBEX_SCOPES, **carol) as client:
        me = (await client.call_tool("whoami", {})).structured_content
        rows = (await client.call_tool("list_invoices", {})).structured_content["result"]
        assert me["tenant_id"] == GLOBEX
        assert {r["customer"] for r in rows} == {"Initech", "Umbrella Corp"}
        assert "create_invoice" not in await tool_names(client)


# --- The tenant can only come from the token --------------------------------


async def test_token_without_dct_is_refused(connect):
    async with connect(dct=None, scopes=ACME_SCOPES, tenants=[ACME, GLOBEX]) as client:
        with pytest.raises(ToolError, match="No tenant selected"):
            await client.call_tool("list_invoices", {})


async def test_dct_must_be_one_of_the_users_tenants(connect):
    async with connect(dct=GLOBEX, scopes=ACME_SCOPES, tenants=[ACME]) as client:
        with pytest.raises(ToolError, match="not one of your tenants"):
            await client.call_tool("list_invoices", {})


async def test_tenant_header_is_ignored(connect):
    async with connect(
        dct=ACME,
        scopes=ACME_SCOPES,
        headers={"X-Tenant-ID": GLOBEX, "X-Descope-Tenant": GLOBEX},
    ) as client:
        rows = (await client.call_tool("list_invoices", {})).structured_content["result"]
    assert "Initech" not in {r["customer"] for r in rows}


async def test_tenant_argument_is_not_accepted(connect):
    async with connect(dct=ACME, scopes=ACME_SCOPES) as client:
        tool = next(t for t in await client.list_tools() if t.name == "list_invoices")
        assert "tenant_id" not in tool.input_schema.get("properties", {})
        try:
            result = await client.call_tool("list_invoices", {"tenant_id": GLOBEX})
        except ToolError:
            return  # rejected outright: fine
        rows = result.structured_content["result"]
        assert "Initech" not in {r["customer"] for r in rows}
