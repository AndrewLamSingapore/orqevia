"""Verify a least-privilege quota boundary using actual separate PostgreSQL logins."""

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from psycopg import sql

from labs.csd.infrastructure.quota.qualify import connect


def runtime_connect():
    if os.environ.get("ORQEVIA_QUOTA_LAB") != "1":
        raise RuntimeError("Explicit disposable quota lab opt-in required")
    return psycopg.connect(
        host="127.0.0.1",
        port=55432,
        dbname="orqevia_csd_quota",
        user="csd_quota_runtime",
        password=os.environ["ORQEVIA_QUOTA_RUNTIME_PASSWORD"],
        connect_timeout=5,
        options="-c statement_timeout=5000",
        autocommit=True,
    )


def run():
    with connect() as admin:
        admin.execute(Path(__file__).with_name("restricted_schema.sql").read_text(encoding="utf-8"))
        admin.execute(
            sql.SQL(
                "CREATE ROLE csd_quota_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOINHERIT NOBYPASSRLS PASSWORD {}"
            ).format(sql.Literal(os.environ["ORQEVIA_QUOTA_RUNTIME_PASSWORD"]))
        )
        admin.execute("GRANT USAGE ON SCHEMA csd_quota_private TO csd_quota_runtime")
        admin.execute("GRANT EXECUTE ON FUNCTION csd_quota_private.admit(uuid) TO csd_quota_runtime")
        admin.execute("CREATE ROLE csd_quota_ungranted NOLOGIN")

    with runtime_connect() as runtime:
        flags = runtime.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        if flags != (False, False, False, False, False):
            raise RuntimeError("Runtime privilege flags invalid")
        denied = (
            "SELECT * FROM csd_quota_private.counter",
            "UPDATE csd_quota_private.counter SET admitted = 1",
            "DELETE FROM csd_quota_private.counter",
            "TRUNCATE csd_quota_private.counter",
            "CREATE TABLE csd_quota_private.unexpected (id integer)",
            "ALTER FUNCTION csd_quota_private.admit(uuid) OWNER TO csd_quota_runtime",
            "SET ROLE csd_quota_owner",
        )
        for statement in denied:
            try:
                runtime.execute(statement)
            except psycopg.errors.InsufficientPrivilege:
                continue
            raise RuntimeError("Restricted role unexpectedly gained direct authority")
    with connect() as admin:
        public_grant = admin.execute(
            "SELECT has_function_privilege('csd_quota_ungranted', 'csd_quota_private.admit(uuid)', 'EXECUTE')"
        ).fetchone()
        if public_grant != (False,):
            raise RuntimeError("Unassigned role can execute quota function")

    first, second = uuid.uuid4(), uuid.uuid4()

    def admit(tenant):
        with runtime_connect() as runtime:
            return runtime.execute("SELECT * FROM csd_quota_private.admit(%s)", (tenant,)).fetchone()

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda _: admit(first), range(100)))
    accepted = sum(allowed for allowed, _ in results)
    if accepted != 16 or any(
        (allowed and retry != 0) or (not allowed and not 1 <= retry <= 3600) for allowed, retry in results
    ):
        raise RuntimeError("Restricted quota contention failed or UTC hour crossed")
    if admit(second) != (True, 0) or admit(first)[0] is not False:
        raise RuntimeError("Independent identity or persistent quota failed")
    with connect() as admin:
        counts = admin.execute(
            "SELECT admitted FROM csd_quota_private.counter WHERE tenant_id = %s", (first,)
        ).fetchall()
    if counts != [(16,)]:
        raise RuntimeError("Unexpected durable count")

    print(
        json.dumps(
            {
                "status": "PASS",
                "scope": "DISPOSABLE_POSTGRES_RESTRICTED_ROLE_PROOF",
                "attempts": 100,
                "admitted": accepted,
                "refused": 100 - accepted,
                "direct_authority_denials": len(denied),
                "unassigned_execute_denied": True,
                "durable_count": counts[0][0],
                "production_ingress_enabled": False,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
