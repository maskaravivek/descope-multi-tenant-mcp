-- InvoiceHub schema. Every row carries the ID of the tenant it belongs to.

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

-- The server connects as this role. It is not the table owner or a superuser.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'invoicehub_app') THEN
        CREATE ROLE invoicehub_app LOGIN PASSWORD 'invoicehub_app';
    END IF;
END
$$;

GRANT SELECT, INSERT ON invoices TO invoicehub_app;
GRANT USAGE, SELECT ON SEQUENCE invoices_id_seq TO invoicehub_app;
