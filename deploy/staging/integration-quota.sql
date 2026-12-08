-- Isolated staging qualification only. Execute as an approved database administrator.
CREATE ROLE oq_integration_quota_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA orqevia_integration_quota AUTHORIZATION oq_integration_quota_owner;
REVOKE ALL ON SCHEMA orqevia_integration_quota FROM PUBLIC;
SET ROLE oq_integration_quota_owner;

CREATE TABLE orqevia_integration_quota.counter (
    client_id uuid NOT NULL,
    window_start timestamptz NOT NULL,
    admitted integer NOT NULL CHECK (admitted BETWEEN 1 AND 16),
    PRIMARY KEY (client_id, window_start)
);

CREATE FUNCTION orqevia_integration_quota.admit(p_client uuid)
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
    IF p_client IS NULL THEN
        RAISE EXCEPTION 'Identity required' USING ERRCODE = '22004';
    END IF;
    INSERT INTO orqevia_integration_quota.counter AS c (client_id, window_start, admitted)
    VALUES (p_client, v_window, 1)
    ON CONFLICT (client_id, window_start)
    DO UPDATE SET admitted = c.admitted + 1
    WHERE c.admitted < 16
    RETURNING c.admitted INTO v_count;
    RETURN QUERY SELECT v_count IS NOT NULL,
        CASE WHEN v_count IS NOT NULL THEN 0
        ELSE greatest(1, ceil(extract(epoch FROM (v_window + interval '1 hour' - v_now)))::integer)
        END;
END;
$$;
REVOKE ALL ON FUNCTION orqevia_integration_quota.admit(uuid) FROM PUBLIC;
RESET ROLE;

-- Grant only schema usage and function execution to an independently provisioned runtime login.
