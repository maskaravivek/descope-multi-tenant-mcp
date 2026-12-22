# InvoiceHub: starter code

Starter code for the tutorial *How to Build a Multi-Tenant MCP Server With Isolated Auth Boundaries*. The finished version is on the [`main` branch](https://github.com/maskaravivek/descope-multi-tenant-mcp/tree/main).

InvoiceHub is an MCP server built with [FastMCP](https://gofastmcp.com) and PostgreSQL. Two demo organizations share it: Acme Corp (`acme`) and Globex Inc (`globex`).

> **This version is insecure on purpose.** It has no authentication, and every tool takes the tenant ID as an argument, so any client can read and create any organization's invoices. Run it only on your own machine. The tutorial fixes this step by step.

## What's included

| File | Contents |
|---|---|
| `invoicehub/server.py` | Four tools: `list_invoices`, `get_invoice`, `create_invoice`, `revenue_report` |
| `invoicehub/db.py` | Connection pool and queries |
| `invoicehub/config.py` | Settings and the OAuth scope names used in the tutorial |
| `db/schema.sql`, `db/seed.py` | The `invoices` table and demo data |
| `descope/mcp-tenant-consent.json` | The Descope consent flow you import in the tutorial |
| `tests/` | Isolation tests for the finished server. Most of them fail until you complete the tutorial. |

## Prerequisites

- Python 3.11 and [uv](https://docs.astral.sh/uv/) 0.8 or later
- Docker
- Node.js 22.23.4 or later, for MCP Inspector

## Run it

```bash
uv sync --frozen
cp .env.example .env
docker compose up -d --wait
set -a; source .env; set +a
uv run python db/seed.py
uv run fastmcp run server.py --transport http --port 8000
```

You can leave the placeholder in `DESCOPE_CONFIG_URL` until the tutorial asks you to replace it.

In another terminal, start MCP Inspector:

```bash
npx @modelcontextprotocol/inspector@2.13.0
```

Choose **Streamable HTTP**, enter `http://localhost:8000/mcp`, and connect. Call `list_invoices` with `acme`, then with `globex`: you can read both organizations' invoices without signing in.
