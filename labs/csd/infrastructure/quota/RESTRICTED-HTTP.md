# Restricted HTTP admission integration — CSD laboratory

Reuses the previous ASGI HTTP qualification harness with two app instances using the restricted runtime login and the single approved SQL function. The administrator connection is used only by the test harness to inspect persisted counters; the HTTP route does not use it in the restricted test. Missing or invalid authentication, header spoofing, shared quota contention, independent identities, Retry-After and injected database unavailability are covered. No listener, real tenant identity, production provider call or cloud resource.

The fixture remains a laboratory, not an integrated production gateway. It uses synthetic identity mapping, fixed quotas and separate disposable database logins. Actual ingress authentication, retention, bounded connection pooling, real outage/recovery, role migration and live deployment remain open. A rare UTC-hour crossing may fail the count assertion. SilverCare SG is excluded.
