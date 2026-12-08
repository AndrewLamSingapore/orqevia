-- Disposable CI only. Dedicated non-login owner and restricted runtime.
CREATE ROLE csd_quota_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA csd_quota_private AUTHORIZATION csd_quota_owner;
REVOKE ALL ON SCHEMA csd_quota_private FROM PUBLIC;
SET ROLE csd_quota_owner;

CREATE TABLE csd_quota_private.counter (
    tenant_id uuid NOT NULL,
    window_start timestamptz NOT NULL,
    admitted integer NOT NULL CHECK (admitted BETWEEN 1 AND 16),
    PRIMARY KEY (tenant_id, window_start)
);

CREATE FUNCTION csd_quota_private.admit(p_tenant uuid)
RETURNS TABLE(allowed boolean, retry_after integer)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_now timestamptz := statement_timestamp();
    v_window timestamptz := date_trunc('hour', v_now, 'UTC');
    v_count integer;
BEGIN
    IF p_tenant IS NULL THEN
        RAISE EXCEPTION 'Identity required' USING ERRCODE = '22004';
    END IF;
    INSERT INTO csd_quota_private.counter AS c (tenant_id, window_start, admitted)
    VALUES (p_tenant, v_window, 1)
    ON CONFLICT (tenant_id, window_start)
    DO UPDATE SET admitted = c.admitted + 1
    WHERE c.admitted < 16
    RETURNING c.admitted INTO v_count;
    RETURN QUERY SELECT v_count IS NOT NULL,
        CASE WHEN v_count IS NOT NULL THEN 0
        ELSE greatest(1, ceil(extract(epoch FROM (v_window + interval '1 hour' - v_now)))::integer)
        END;
END;
$$;
REVOKE ALL ON FUNCTION csd_quota_private.admit(uuid) FROM PUBLIC;
RESET ROLE;

-- Runtime login is created separately by the fixture using its synthetic password.
