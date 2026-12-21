-- InvoiceHub schema.
--
-- Every row carries the Descope tenant ID it belongs to. The MCP server takes
-- that ID from the `dct` claim of the verified access token, never from tool
-- arguments or request headers.
--
-- Isolation is enforced twice:
--   1. Every query the server runs has an explicit `WHERE tenant_id = %s`.
--   2. Row-level security (RLS) on the table checks `app.tenant_id`, which the
--      server sets per transaction. A forgotten WHERE clause therefore returns
--      nothing instead of another tenant's rows.

CREATE TABLE IF NOT EXISTS invoices (
    id            BIGSERIAL PRIMARY KEY,
    tenant_id     TEXT        NOT NULL,
    number        TEXT        NOT NULL,
    customer      TEXT        NOT NULL,
    amount_cents  BIGINT      NOT NULL CHECK (amount_cents > 0),
    currency      CHAR(3)     NOT NULL DEFAULT 'USD',
    status        TEXT        NOT NULL DEFAULT 'open'
                  CHECK (status IN ('draft', 'open', 'paid', 'void')),
    issued_on     DATE        NOT NULL DEFAULT CURRENT_DATE,
    due_on        DATE,
    created_by    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, number)
);

CREATE INDEX IF NOT EXISTS invoices_tenant_idx ON invoices (tenant_id, issued_on DESC);

-- The server connects as this role. It is not the table owner and not a
-- superuser, so RLS applies to it.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'invoicehub_app') THEN
        CREATE ROLE invoicehub_app LOGIN PASSWORD 'invoicehub_app';
    END IF;
END
$$;

GRANT SELECT, INSERT ON invoices TO invoicehub_app;
GRANT USAGE, SELECT ON SEQUENCE invoices_id_seq TO invoicehub_app;

ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON invoices;
CREATE POLICY tenant_isolation ON invoices
    USING (tenant_id = current_setting('app.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true));
