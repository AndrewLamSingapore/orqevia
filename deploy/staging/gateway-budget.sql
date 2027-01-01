-- Disposable staging qualification only. No automatic reset or real money.
CREATE ROLE oq_gateway_budget_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA orqevia_gateway_budget AUTHORIZATION oq_gateway_budget_owner;
REVOKE ALL ON SCHEMA orqevia_gateway_budget FROM PUBLIC;
SET ROLE oq_gateway_budget_owner;

CREATE TABLE orqevia_gateway_budget.guard (
    id integer PRIMARY KEY CHECK (id = 1)
);
INSERT INTO orqevia_gateway_budget.guard VALUES (1);

CREATE TABLE orqevia_gateway_budget.reservation (
    tenant_id uuid NOT NULL,
    request_id uuid NOT NULL,
    binding text NOT NULL CHECK (binding ~ '^[0-9a-f]{64}$'),
    micro_usd integer NOT NULL CHECK (micro_usd = 10000),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (tenant_id, request_id)
);

CREATE FUNCTION orqevia_gateway_budget.reserve(p_tenant uuid, p_request uuid, p_binding text)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_prior text;
    v_global bigint;
    v_tenant bigint;
BEGIN
    IF p_tenant IS NULL OR p_request IS NULL OR p_binding IS NULL
       OR p_tenant = '00000000-0000-0000-0000-000000000000'::uuid
       OR p_request = '00000000-0000-0000-0000-000000000000'::uuid
       OR p_binding !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Invalid reservation identity' USING ERRCODE = '22023';
    END IF;
    -- Serialize all budget admissions, including replays. The runtime cannot
    -- modify or delete records. Lifetime caps deliberately do not renew.
    -- UPDATE (rather than just locking) also forces stale higher-isolation
    -- transactions to abort instead of reading an obsolete reservation sum.
    UPDATE orqevia_gateway_budget.guard SET id = 1 WHERE id = 1;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Missing budget guard';
    END IF;
    SELECT binding INTO v_prior FROM orqevia_gateway_budget.reservation
        WHERE tenant_id = p_tenant AND request_id = p_request;
    IF FOUND THEN
        IF v_prior = p_binding THEN RETURN 'REPLAY'; END IF;
        RETURN 'CONFLICT';
    END IF;
    SELECT coalesce(sum(micro_usd), 0),
        coalesce(sum(micro_usd) FILTER (WHERE tenant_id = p_tenant), 0)
        INTO v_global, v_tenant FROM orqevia_gateway_budget.reservation;
    IF v_global + 10000 > 100000 OR v_tenant + 10000 > 30000 THEN
        RETURN 'EXHAUSTED';
    END IF;
    INSERT INTO orqevia_gateway_budget.reservation (tenant_id, request_id, binding, micro_usd)
        VALUES (p_tenant, p_request, p_binding, 10000);
    RETURN 'RESERVED';
END;
$$;
REVOKE ALL ON FUNCTION orqevia_gateway_budget.reserve(uuid, uuid, text) FROM PUBLIC;
RESET ROLE;
-- Grant only USAGE and EXECUTE to a dedicated non-superuser runtime login.
