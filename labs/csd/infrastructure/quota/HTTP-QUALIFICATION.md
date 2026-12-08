# HTTP admission contract — synthetic CSD qualification

Run only after the disposable PostgreSQL quota proof initializes its table in CI. The in-process ASGI fixture uses two independent app instances sharing the same PostgreSQL service, randomly generated synthetic bearer tokens mapped server-side to synthetic UUIDs, and database-derived UTC hour windows. This is a deliberately small test contract, not the public or owner gateway. No listening socket, external provider, paid request or real credential.

Acceptance: missing/invalid identity returns 401; 100 requests alternating across two instances with 16 in flight yield 16 HTTP 200 synthetic admissions and 84 HTTP 429 with bounded Retry-After; arbitrary X-Tenant-ID cannot influence the authenticated identity; a second identity has its own counter; persisted counts match; injected PostgreSQL outage returns sanitized 503 without admission. A rare UTC hour boundary crossing fails the deterministic count check rather than misreporting success.

The test does not implement production identity lifecycle, distributed deployment, network/TLS, real upstream dispatch, actual database outage/recovery, retention, configurable quotas, or least-privilege runtime SQL grants. Those are separate integration gates. Do not serve the fixture publicly. Keep SilverCare SG separate and the existing runtime unchanged.
