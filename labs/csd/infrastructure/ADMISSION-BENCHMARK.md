# Provider admission contention — CSD Python and CI laboratory

Run from the reviewed checkout root with Python 3.12:

    python -m labs.csd.infrastructure.provider_admission_benchmark

The script exercises the existing ProviderCircuits with 100 synthetic acquisition attempts across 16 threads while holding accepted permits. Exactly 16 admissions and 84 local refusals are expected, followed by permit release, three injected provider timeouts, an open circuit, one exclusive recovery probe and return to CLOSED. A simulated clock avoids a real cooldown delay.

The JSON receipt records measured p95 acquisition/refusal overhead and batch elapsed time, plus explicit synthetic scope. Do not interpret these values as API latency, throughput, upstream reliability, tenant quota enforcement or production SLO. A process-local inflight cap is not a distributed rate limiter. No network calls, credentials, production state or paid resources are needed. Keep live provider activation and SilverCare SG outside this exercise.
