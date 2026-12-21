"""Seed demo invoices for the two tenants.

Tenant IDs come from the environment (ACME_TENANT_ID, GLOBEX_TENANT_ID) so they
match the tenant IDs in your Descope project. Run as the table owner, because
the app role can only see one tenant at a time:

    uv run python db/seed.py
"""

import os

import psycopg

ADMIN_DATABASE_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/invoicehub"
)
ACME = os.environ.get("ACME_TENANT_ID", "acme")
GLOBEX = os.environ.get("GLOBEX_TENANT_ID", "globex")

# Both tenants deliberately use the same invoice numbers, so a test that asks
# for "INV-0001" shows which tenant's invoice comes back.
INVOICES = [
    (ACME, "INV-0001", "Wayne Enterprises", 1_250_000, "paid", "2026-10-02"),
    (ACME, "INV-0002", "Stark Industries", 480_000, "open", "2026-11-14"),
    (ACME, "INV-0003", "Wonka Industries", 92_500, "open", "2026-12-01"),
    (GLOBEX, "INV-0001", "Initech", 310_000, "paid", "2026-09-20"),
    (GLOBEX, "INV-0002", "Umbrella Corp", 2_700_000, "open", "2026-12-05"),
]


def main() -> None:
    with psycopg.connect(ADMIN_DATABASE_URL, autocommit=True) as conn:
        conn.execute(
            "DELETE FROM invoices WHERE tenant_id = ANY(%s)", ([ACME, GLOBEX],)
        )
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO invoices
                    (tenant_id, number, customer, amount_cents, status, issued_on, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, 'seed')
                """,
                INVOICES,
            )
    print(f"Seeded {len(INVOICES)} invoices for tenants {ACME!r} and {GLOBEX!r}")


if __name__ == "__main__":
    main()
