"""Resolve the caller's tenant from the verified access token.

This is the only place the server learns which tenant a request belongs to.
The tenant ID comes from the `dct` (Descope Current Tenant) claim, which
Descope sets when the user picks an organization on the consent screen. By the
time a tool runs, FastMCP's DescopeProvider has already checked the token's
signature, issuer, audience and expiry, so these claims can be trusted.

Tool arguments and HTTP headers are never consulted: a client could put any
value there.
"""

from dataclasses import dataclass

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token


@dataclass(frozen=True)
class Caller:
    tenant_id: str
    user_id: str
    scopes: frozenset[str]


def current_caller() -> Caller:
    token = get_access_token()
    if token is None:
        # Unreachable behind DescopeProvider (unauthenticated requests get a
        # 401 before any tool runs), but fail closed anyway.
        raise ToolError("Not authenticated.")

    claims = token.claims or {}
    tenant_id = claims.get("dct")
    if not isinstance(tenant_id, str) or not tenant_id:
        raise ToolError(
            "No tenant selected. Reconnect and choose an organization on the "
            "consent screen."
        )

    # Defence in depth: if the token lists the user's tenants, the selected one
    # must be among them.
    tenants = claims.get("tenants")
    if isinstance(tenants, dict) and tenant_id not in tenants:
        raise ToolError("The selected tenant is not one of your tenants.")

    return Caller(
        tenant_id=tenant_id,
        user_id=str(claims.get("sub", "")),
        scopes=frozenset(token.scopes),
    )
