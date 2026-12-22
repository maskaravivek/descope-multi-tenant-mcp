"""InvoiceHub: one MCP server shared by many tenants."""


from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AuthProvider
from pydantic import Field

from invoicehub import db
from invoicehub.config import Settings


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
            "Invoices for the organizations that use InvoiceHub. "
            "Pass the organization's tenant ID to each tool."
        ),
        auth=auth,
        lifespan=lifespan,
    )

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_invoices(
        tenant_id: str,
        status: Literal["draft", "open", "paid", "void"] | None = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> list[dict[str, Any]]:
        """List an organization's invoices, newest first."""
        rows = await db.list_invoices(tenant_id, status, limit)
        return [_invoice_out(r) for r in rows]

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_invoice(tenant_id: str, invoice_id: int) -> dict[str, Any]:
        """Get one of an organization's invoices by its numeric ID."""
        row = await db.get_invoice(tenant_id, invoice_id)
        if row is None:
            raise ToolError(f"Invoice {invoice_id} not found.")
        return _invoice_out(row)

    @mcp.tool
    async def create_invoice(
        tenant_id: str,
        customer: Annotated[str, Field(min_length=1, max_length=200)],
        amount: Annotated[float, Field(gt=0, description="Amount in major units, e.g. 1250.50")],
        currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] = "USD",
        due_on: date | None = None,
    ) -> dict[str, Any]:
        """Create an invoice for an organization."""
        row = await db.create_invoice(
            tenant_id,
            customer=customer,
            amount_cents=round(amount * 100),
            currency=currency,
            due_on=due_on,
            created_by="anonymous",
        )
        return _invoice_out(row)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def revenue_report(tenant_id: str) -> dict[str, Any]:
        """Summarize an organization's invoiced revenue by status."""
        report = await db.revenue_report(tenant_id)
        return {
            "tenant_id": tenant_id,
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

