# InvoiceHub: a multi-tenant MCP server with isolated auth boundaries

One MCP server, many customer organizations. Each organization (tenant) sees only its own invoices and gets only the tools its access policy allows. The tenant always comes from the verified access token, never from tool arguments or headers.

Built with [FastMCP](https://gofastmcp.com) and its built-in Descope integration, plus PostgreSQL.

## Architecture

```mermaid
sequenceDiagram
    autonumber
    participant C as MCP client<br/>(Inspector, Claude, IDE)
    participant D as Descope<br/>(authorization server)
    participant S as InvoiceHub<br/>(FastMCP + DescopeProvider)
    participant P as PostgreSQL<br/>(RLS on tenant_id)

    C->>S: POST /mcp (no token)
    S-->>C: 401 + resource_metadata URL
    C->>S: GET /.well-known/oauth-protected-resource/mcp
    S-->>C: authorization server = Descope, scopes
    C->>D: Dynamic client registration
    C->>D: Authorize (PKCE)
    Note over D: User signs in, picks an<br/>organization (Switch Tenant),<br/>approves scopes
    Note over D: Access Policy: rule for<br/>user.selectedTenantId<br/>decides which scopes are granted
    D-->>C: Access token: dct = selected tenant,<br/>scope = granted scopes
    C->>S: tools/list (Bearer token)
    Note over S: Verify signature, iss, aud, exp.<br/>require_scopes hides tools<br/>the token can't use
    S-->>C: Only the permitted tools
    C->>S: tools/call list_invoices
    S->>P: SET app.tenant_id = dct<br/>SELECT ... WHERE tenant_id = dct
    P-->>S: This tenant's rows only
    S-->>C: Result
```

Isolation is enforced in three places:

| Layer | Where | What it stops |
|---|---|---|
| Authentication | `DescopeProvider` | Unsigned, expired or foreign tokens (401) |
| Authorization | `require_scopes(...)` on each tool, scopes issued by Descope Access Policy per tenant | A tenant using tools its plan doesn't include. They're hidden from `tools/list`, and calling them by name fails with `Unknown tool` |
| Data | `invoicehub/tenant.py` reads `dct`; `invoicehub/db.py` filters by it; Postgres row-level security as a backstop | Reading or writing another tenant's rows, even with a guessed ID or a missing `WHERE` |

## Demo tenants

| Tenant | Users | Scopes (Descope Access Policy) | Tools visible |
|---|---|---|---|
| Acme Corp (`acme`) | Alice, Carol | `invoices:read`, `invoices:write`, `reports:read` | all five |
| Globex Inc (`globex`) | Bob, Carol | `invoices:read` | `whoami`, `list_invoices`, `get_invoice` |

Carol belongs to both tenants and picks one on the consent screen. The selected tenant becomes the `dct` claim.

## Prerequisites

| Tool | Version |
|---|---|
| Python | 3.11 (pinned in `.python-version`) |
| [uv](https://docs.astral.sh/uv/) | 0.8+ |
| FastMCP | 4.2.10 (pinned in `pyproject.toml` / `uv.lock`) |
| Node.js (for MCP Inspector) | 22.23.4+ (`.nvmrc`) |
| PostgreSQL | 16 (via `docker compose`) |
| Descope | A project with an MCP Server resource (Agentic Identity Hub) |

## Descope setup (summary)

1. **Tenants**: create `Acme Corp` (ID `acme`) and `Globex Inc` (ID `globex`).
2. **Users**: add test users to tenants (one user in both).
3. **Project → OIDC**: enable **DCR**, set the Dynamic Registration Template to `Default`.
4. **JWT template**: create a User JWT template with **Set active tenant claim automatically** on (adds `dct`).
5. **MCP Server**: audience `http://localhost:8000/mcp`, scopes `invoices:read`, `invoices:write`, `reports:read`.
6. **Consent flow**: in Build → Flows, click **Import** and select `descope/mcp-tenant-consent.json`. Users pick an organization on its own screen before the consent screen.
7. **Dynamic Registration Template → Default**: consent flow = your flow; Session Management → Custom → User JWT = your template.
8. **Access Policy**: one rule per tenant, condition `user.selectedTenantId = <tenant>`, grant type **User access**, allowed scopes per tenant. The Default rule becomes Block.

## Run it

```bash
cp .env.example .env              # fill in DESCOPE_CONFIG_URL
docker compose up -d              # Postgres on :5433 with schema + RLS
set -a; source .env; set +a
uv sync
uv run python db/seed.py          # demo invoices for both tenants
uv run fastmcp run server.py --transport http --port 8000
```

Connect with MCP Inspector:

```bash
npx @modelcontextprotocol/inspector
```

Transport **Streamable HTTP**, URL `http://localhost:8000/mcp`, then **Connect** and complete the Descope login.

## Tests

```bash
docker compose up -d
uv run pytest
```

The tests run the real server over its HTTP stack against the real database. Only the token verifier differs: it trusts a locally generated key, so the tests can mint Descope-shaped tokens (`dct`, `tenants`, `scope`) for any tenant and scope combination. They cover:

- Missing, expired, wrong-issuer and wrong-audience tokens → 401
- Tool lists filtered per tenant, and hidden tools refused when called directly
- Cross-tenant reads by guessed ID (IDOR) and cross-tenant visibility of new rows
- One user in two tenants acting in whichever tenant `dct` names
- Tokens without `dct`, or with a `dct` the user isn't a member of
- `X-Tenant-ID` headers and `tenant_id` arguments having no effect

## Deploy

```bash
docker build -t invoicehub-mcp .
docker run -p 8000:8000 \
  -e DESCOPE_CONFIG_URL=... \
  -e SERVER_URL=https://mcp.example.com \
  -e DATABASE_URL=postgresql://invoicehub_app:...@db:5432/invoicehub \
  invoicehub-mcp
```

Add `https://mcp.example.com/mcp` to the MCP server's **Audiences** in Descope. `SERVER_URL` must be the public URL clients use.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| 401 on every request after login | The token's `aud` doesn't include the project ID, or the issuer is from another project. Decode the token and check `aud` / `iss`. |
| `No tenant selected` | Token has no `dct`. Check the JWT template has *Set active tenant claim automatically* on, that it's selected in the Dynamic Registration Template, and that the consent flow has a Switch Tenant component. |
| Login works but no scopes / every tool hidden | No Access Policy rule matched. Rules default to the *Delegated access* grant type; MCP logins need **User access**. |
| A tool is missing from the list | Expected when the tenant's policy doesn't grant its scope. Calling it returns `Unknown tool`. |
| Inspector advertises `openid profile ...` instead of your scopes | Pass `scopes_supported` to `DescopeProvider`. Descope's project metadata doesn't list MCP server scopes. |
| Multi-tenant user can't switch tenants | Possibly: consent was already granted, so the flow skipped the tenant picker. Revoke the consent, or disconnect and reconnect. |
