"""Tenant-scoped data access.

Every function takes the tenant ID as its first argument and uses it twice:
in the WHERE clause, and as the `app.tenant_id` setting that the row-level
security policy checks (see db/schema.sql). Neither function accepts a
tenant from anywhere else.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

_pool: AsyncConnectionPool | None = None


async def open_pool(database_url: str) -> None:
    global _pool
    _pool = AsyncConnectionPool(
        database_url, min_size=1, max_size=10, open=False, kwargs={"row_factory": dict_row}
    )
    await _pool.open(wait=True)


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def tenant_tx(tenant_id: str) -> AsyncIterator[AsyncConnection]:
    """A transaction in which RLS only exposes `tenant_id`'s rows."""
    if _pool is None:
        raise RuntimeError("Database pool is not open")
    async with _pool.connection() as conn:
        async with conn.transaction():
            # `true` = local to this transaction, so the setting never leaks to
            # the next request that reuses this pooled connection.
            await conn.execute(
                "SELECT set_config('app.tenant_id', %s, true)", (tenant_id,)
            )
            yield conn


_COLUMNS = "id, number, customer, amount_cents, currency, status, issued_on, due_on"


async def list_invoices(
    tenant_id: str, status: str | None, limit: int
) -> list[dict[str, Any]]:
    async with tenant_tx(tenant_id) as conn:
        cur = await conn.execute(
            f"""
            SELECT {_COLUMNS} FROM invoices
            WHERE tenant_id = %s AND (%s::text IS NULL OR status = %s)
            ORDER BY issued_on DESC, id DESC
            LIMIT %s
            """,
            (tenant_id, status, status, limit),
        )
        return await cur.fetchall()


async def get_invoice(tenant_id: str, invoice_id: int) -> dict[str, Any] | None:
    async with tenant_tx(tenant_id) as conn:
        cur = await conn.execute(
            f"SELECT {_COLUMNS} FROM invoices WHERE tenant_id = %s AND id = %s",
            (tenant_id, invoice_id),
        )
        return await cur.fetchone()


async def create_invoice(
    tenant_id: str,
    *,
    customer: str,
    amount_cents: int,
    currency: str,
    due_on: date | None,
    created_by: str,
) -> dict[str, Any]:
    async with tenant_tx(tenant_id) as conn:
        cur = await conn.execute(
            "SELECT count(*) AS n FROM invoices WHERE tenant_id = %s", (tenant_id,)
        )
        n = (await cur.fetchone())["n"]
        cur = await conn.execute(
            f"""
            INSERT INTO invoices
                (tenant_id, number, customer, amount_cents, currency, due_on, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNS}
            """,
            (tenant_id, f"INV-{n + 1:04d}", customer, amount_cents, currency, due_on, created_by),
        )
        return await cur.fetchone()


async def revenue_report(tenant_id: str) -> dict[str, Any]:
    async with tenant_tx(tenant_id) as conn:
        cur = await conn.execute(
            """
            SELECT currency, status, count(*) AS invoices, sum(amount_cents) AS total_cents
            FROM invoices
            WHERE tenant_id = %s
            GROUP BY currency, status
            ORDER BY currency, status
            """,
            (tenant_id,),
        )
        return {"breakdown": await cur.fetchall()}
