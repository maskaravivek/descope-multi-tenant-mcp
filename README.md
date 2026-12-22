# InvoiceHub: a multi-tenant MCP server

An MCP server that several organizations share, built with [FastMCP](https://gofastmcp.com), [Descope](https://www.descope.com) and PostgreSQL. Users choose an organization when they sign in, and see only its invoices and the tools its access policy allows.

This is the finished code. To build it step by step, start from the [`starter` branch](https://github.com/maskaravivek/descope-multi-tenant-mcp/tree/starter).

## Prerequisites

- Python 3.11 and [uv](https://docs.astral.sh/uv/) 0.8 or later
- Docker
- Node.js 22.23.4 or later, for MCP Inspector
- A Descope project

## Set up Descope

1. **Tenants:** create `Acme Corp` (ID `acme`) and `Globex Inc` (ID `globex`), and add a test user to each.
2. **JWT template:** create a User JWT template with **Set active tenant claim automatically** turned on.
3. **MCP server:** set the audience to `http://localhost:8000/mcp` and add the scopes `invoices:read`, `invoices:write` and `reports:read`.
4. **Consent flow:** in **Build → Flows**, import `descope/mcp-tenant-consent.json`.
5. **Dynamic registration:** in the `Default` template, select the consent flow and the JWT template. In the project's OIDC settings, enable DCR and select the `Default` template.
6. **Access policy:** add a rule for each tenant on `user.selectedTenantId`, with the **User access** grant type. Allow all three scopes for Acme and only `invoices:read` for Globex.

## Run it

```bash
uv sync --frozen
cp .env.example .env    # then set DESCOPE_CONFIG_URL
docker compose up -d --wait
set -a; source .env; set +a
uv run python db/seed.py
uv run fastmcp run server.py --transport http --port 8000
```

In another terminal, start MCP Inspector:

```bash
npx @modelcontextprotocol/inspector@2.13.0
```

Choose **Streamable HTTP**, enter `http://localhost:8000/mcp`, and connect.
