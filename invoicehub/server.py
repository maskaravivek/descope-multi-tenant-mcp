"""InvoiceHub: one MCP server shared by many tenants.

Three layers keep tenants apart:

1. Authentication: DescopeProvider verifies every bearer token (signature,
   issuer, audience, expiry) before a request reaches a tool.
2. Authorization: each tool declares the scope it needs with `require_scopes`.
   FastMCP hides tools the token lacks scopes for from `tools/list` and
   refuses to run them. Descope issues those scopes per tenant through
   Access Policy rules on `user.selectedTenantId`.
3. Data isolation: tools read the tenant from the token's `dct` claim and
   pass it to tenant-scoped queries, backed by Postgres row-level security.
"""

from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AuthProvider, require_scopes
from fastmcp.server.auth.providers.descope import DescopeProvider
from pydantic import Field

from invoicehub import db
from invoicehub.config import SCOPES, Settings
from invoicehub.tenant import current_caller


def _money(cents: int, currency: str) -> str:
    return f"{cents / 100:,.2f} {currency}"


def _invoice_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "number": row["number"],
        "customer": row["customer"],
        "amount": _money(row["amount_cents"], row["currency"]),
        "status": row["status"],
        "issued_on": row["issued_on"].isoformat(),
        "due_on": row["due_on"].isoformat() if row["due_on"] else None,
    }


def create_server(settings: Settings, auth: AuthProvider | None = None) -> FastMCP:
    if auth is None:
        auth = DescopeProvider(
            config_url=settings.descope_config_url,
            base_url=settings.server_url,
            scopes_supported=SCOPES,
        )

    @asynccontextmanager
    async def lifespan(_server: FastMCP):
        await db.open_pool(settings.database_url)
        try:
            yield {}
        finally:
            await db.close_pool()

    mcp = FastMCP(
        "InvoiceHub",
        instructions=(
            "Invoices for the organization you selected when you connected. "
            "Each organization only ever sees its own data."
        ),
        auth=auth,
        lifespan=lifespan,
    )

    @mcp.tool(annotations={"readOnlyHint": True})
    def whoami() -> dict[str, Any]:
        """Show the organization (tenant) and scopes of the current connection."""
        caller = current_caller()
        return {
            "tenant_id": caller.tenant_id,
            "user_id": caller.user_id,
            "scopes": sorted(caller.scopes),
        }

    @mcp.tool(auth=require_scopes("invoices:read"), annotations={"readOnlyHint": True})
    async def list_invoices(
        status: Literal["draft", "open", "paid", "void"] | None = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> list[dict[str, Any]]:
        """List your organization's invoices, newest first."""
        caller = current_caller()
        rows = await db.list_invoices(caller.tenant_id, status, limit)
        return [_invoice_out(r) for r in rows]

    @mcp.tool(auth=require_scopes("invoices:read"), annotations={"readOnlyHint": True})
    async def get_invoice(invoice_id: int) -> dict[str, Any]:
        """Get one of your organization's invoices by its numeric ID."""
        caller = current_caller()
        row = await db.get_invoice(caller.tenant_id, invoice_id)
        if row is None:
            # Same answer whether the invoice doesn't exist or belongs to
            # another tenant, so IDs from other tenants can't be probed.
            raise ToolError(f"Invoice {invoice_id} not found.")
        return _invoice_out(row)

    @mcp.tool(auth=require_scopes("invoices:write"))
    async def create_invoice(
        customer: Annotated[str, Field(min_length=1, max_length=200)],
        amount: Annotated[float, Field(gt=0, description="Amount in major units, e.g. 1250.50")],
        currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] = "USD",
        due_on: date | None = None,
    ) -> dict[str, Any]:
        """Create an invoice for your organization."""
        caller = current_caller()
        row = await db.create_invoice(
            caller.tenant_id,
            customer=customer,
            amount_cents=round(amount * 100),
            currency=currency,
            due_on=due_on,
            created_by=caller.user_id,
        )
        return _invoice_out(row)

    @mcp.tool(auth=require_scopes("reports:read"), annotations={"readOnlyHint": True})
    async def revenue_report() -> dict[str, Any]:
        """Summarize your organization's invoiced revenue by status."""
        caller = current_caller()
        report = await db.revenue_report(caller.tenant_id)
        return {
            "tenant_id": caller.tenant_id,
            "breakdown": [
                {
                    "status": r["status"],
                    "invoices": r["invoices"],
                    "total": _money(int(r["total_cents"]), r["currency"]),
                }
                for r in report["breakdown"]
            ],
        }

    return mcp

