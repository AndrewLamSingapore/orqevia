# ORQEVIA — China provider qualification laboratory

This Python/Linux/CI coursework tests actual existing provider adapters, not a separate gateway. Synthetic fixture entries marked QUALIFIED are in-memory test data only; no production catalog is modified. All attempted HTTP in the new tests uses httpx.MockTransport, not real providers. No API keys, paid inference, customer data or public deployment.

The four tests exercise each of DeepSeek, Qwen, Kimi and GLM: pinned endpoint and credential reference, bounded request shape, denied qualification and data/budget/fallback policies, offline precedence, denial before credential access, authorized mock dispatch, sanitized upstream authentication error and cleanup of admission scope.

Run locally with Python 3.12 and httpx==0.28.1:

    python -m unittest discover -s tests -p test_china_gateway_boundaries.py -v

Source implementation and passing mocked tests, if recorded, establish only the tested boundaries. They do not prove actual provider availability, model quality, billing, regional compliance, latency, throughput or production readiness. Actual qualification requires separately approved scoped requests, reviewed models and rates, measured error and latency, usage reconciliation and explicit consent/budget. No automatic cross-provider fallback in China cloud mode.

Maintain existing local-only precedence. Keep SilverCare SG independent. Record exact source revision, CI result, learner reproduction and remaining gates.
