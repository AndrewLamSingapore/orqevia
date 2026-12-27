"""Local retirement checks: historical data preserved; no provider requests."""

from contextlib import closing, contextmanager
import asyncio
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.compute_ledger import ComputeLedger
from app.job_queue import EXTERNAL_EXECUTION_RETIRED, JobQueue, Provider, QueuePolicy, WorkerPool
from app.outcome_metrics import OutcomeMetrics
from app.provider_usage import usage_projection
from app.local_inference_policy import cloud_stream_allowed


class RetirementTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(
            os.environ,
            {
                "ORQEVIA_DATA_DIR": str(self.root),
                "ORQEVIA_RESOURCE_GUARDIAN_PROFILE": "",
                "ORQEVIA_DAILY_COST_USD": "1000",
                "ORQEVIA_MAX_JOB_COST_USD": "1000",
            },
        )
        environment.start()
        self.addCleanup(environment.stop)
        self.policy = QueuePolicy.from_env()
        self.queue = JobQueue(self.root / "queue.db", self.policy)
        self.local = Provider("ollama-fast", "local", "local", 8192, 0, 1)

    def test_local_finish_and_metrics_never_aggregate_historical_cost(self):
        historical = self.queue.submit(agent="a02", prompt="historical fixture")
        with self.queue.connect() as db:
            db.execute(
                """UPDATE compute_jobs SET status='completed',
                estimated_cost_usd=12, actual_cost_usd=11, completed_at='2026-01-01T00:00:00+00:00'
                WHERE id=?""",
                (historical["id"],),
            )
        job = self.queue.submit(agent="a02", prompt="local fixture")
        self.assertEqual(self.queue.claim("worker", [self.local])["id"], job["id"])
        statements = []
        original = self.queue.connect

        @contextmanager
        def traced_connect(**kwargs):
            with original(**kwargs) as db:
                db.set_trace_callback(statements.append)
                yield db

        with patch.object(self.queue, "connect", side_effect=traced_connect):
            completed = self.queue.finish(
                job["id"], result="fixture", input_tokens=2, output_tokens=3, actual_cost_usd=999
            )
            metrics = self.queue.metrics()
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["output_tokens"], 3)
        self.assertNotIn("daily_spend_usd", metrics)
        self.assertNotIn("max_job_cost_usd", metrics["policy"])
        self.assertFalse(any("SUM(" in q.upper() and "COST" in q.upper() for q in statements))
        with self.queue.connect() as db:
            old = db.execute(
                "SELECT estimated_cost_usd,actual_cost_usd FROM compute_jobs WHERE id=?", (historical["id"],)
            ).fetchone()
            self.assertEqual(tuple(old), (12, 11))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_unknown_or_paid_cloud_cannot_be_claimed_or_reserved(self):
        for name, rate in (("paid", 1.0), ("unverified-zero", 0.0)):
            with self.subTest(provider=name):
                provider = Provider(name, "cloud", "external", 0, 0, 1, rate, rate)
                job = self.queue.submit(
                    agent="a02", prompt="fixture", preferred_provider=name, allow_cloud=True, max_cost_usd=1000
                )
                self.assertEqual(job["status"], "failed")
                self.assertEqual(job["error"], EXTERNAL_EXECUTION_RETIRED)
                self.assertIsNone(self.queue.claim("worker", [provider]))
                self.assertIsNone(self.queue.claim_direct(job["id"], [provider]))
                self.assertEqual(self.queue.get(job["id"])["attempts"], 0)
                with self.assertRaisesRegex(ValueError, "EXTERNAL_PROVIDER_EXECUTION_RETIRED"):
                    self.queue.reserve_cloud_chain(
                        agent="a02", requests=[{"provider": provider}], timeout_seconds=20, binding={}
                    )

    def test_legacy_client_amount_never_grants_or_denies_restricted_mission(self):
        import hashlib
        import json
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app import interface_contract as contract

        app = FastAPI()
        app.add_api_route("/fixture", contract.submit_sha256_mission, methods=["POST"], status_code=202)
        scope = "mcp.mission.sha256"
        baseline = {
            "token_sha256": hashlib.sha256(b"synthetic-token").hexdigest(),
            "expires_at": time.time() + 60,
            "capabilities": [scope, "objective.submit"],
            "data_classification": "LOCAL_ONLY",
        }
        headers = {"X-Client-ID": "mission", "Authorization": "Bearer synthetic-token"}
        body = {"content": "fixture", "idempotency_key": "one"}

        def publish(policy):
            os.environ["ORQEVIA_INTERFACE_CLIENTS_JSON"] = json.dumps({"mission": policy})

        with (
            patch.dict(os.environ, {"ORQEVIA_OPEN_ACCESS": "0", "ORQEVIA_INTERFACE_CLIENTS_JSON": "{}"}),
            TestClient(app, base_url="https://testserver") as client,
            patch.object(contract.node, "submit", return_value={"task_id": "fixture"}) as dispatch,
        ):
            publish(baseline)
            self.assertEqual(client.post("/fixture", headers=headers, json=body).status_code, 202)
            for legacy in (False, True, 1, -1, "invalid", None, {"legacy": 1}):
                valid = dict(baseline, max_cost_usd=legacy)
                publish(valid)
                self.assertNotIn("max_cost_usd", contract.node.client_policy("mission"))
                self.assertEqual(client.post("/fixture", headers=headers, json=body).status_code, 202)
                self.assertEqual(dispatch.call_args.args[0].deterministic_operation, "sha256")
                count = dispatch.call_count
                for changes in (
                    {"capabilities": [scope]},
                    {"data_classification": "CLOUD_PERMITTED"},
                    {"expires_at": time.time() - 1},
                    {"role": "OWNER"},
                ):
                    publish(dict(valid, **changes))
                    self.assertEqual(client.post("/fixture", headers=headers, json=body).status_code, 403)
                publish(valid)
                self.assertEqual(client.post("/fixture", json=body).status_code, 401)
                self.assertEqual(client.post("http://testserver/fixture", headers=headers, json=body).status_code, 426)
                self.assertEqual(dispatch.call_count, count)

    def test_retired_submission_is_terminal_and_idempotent(self):
        for n, flags in enumerate(
            (
                {"allow_cloud": True},
                {"external_execution": True},
                {"allow_cloud": True, "external_execution": True, "reservation_seconds": 60},
            )
        ):
            with self.subTest(flags=flags):
                args = dict(agent="a02", prompt="fixture", idempotency_key=f"retired-{n}", **flags)
                job = self.queue.submit(**args)
                self.assertEqual(job["status"], "failed")
                self.assertEqual(job["error"], EXTERNAL_EXECUTION_RETIRED)
                self.assertEqual(job["lifecycle_state"], "FAILED")
                self.assertIsNotNone(job["completed_at"])
                self.assertEqual(job["attempts"], 0)
                for field in ("provider", "lease_until", "actual_cost_usd", "estimated_cost_usd"):
                    self.assertIsNone(job[field])
                self.assertEqual(self.queue.submit(**args), job)
                with self.assertRaisesRegex(ValueError, "conflicts"):
                    self.queue.submit(**dict(args, prompt="different"))
                with self.queue.connect() as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT count(*) FROM compute_events WHERE job_id=? AND event_type='external_execution_retired'",
                            (job["id"],),
                        ).fetchone()[0],
                        1,
                    )
        self.assertIsNone(self.queue.claim("worker", [self.local]))

    def test_restart_reconciles_only_unowned_pending_external_jobs(self):
        cases = (
            ("queued", 0, 0),
            ("held", 0, 0),
            ("awaiting_approval", 0, 0),
            ("budget_blocked", 0, 0),
            ("completed", 0, 0),
            ("running", 0, 1),
            ("queued", 1, 0),
        )
        ids = [self.queue.submit(agent="a02", prompt=f"old {i}")["id"] for i in range(len(cases))]
        with self.queue.connect() as db:
            for jid, (status, local, cloud) in zip(ids, cases):
                db.execute(
                    """UPDATE compute_jobs SET status=?,external_execution=1,
                    local_inflight=?,cloud_inflight=?,actual_cost_usd=17,estimated_cost_usd=21,
                    lease_until=?,attempts=2,provider='historical' WHERE id=?""",
                    (status, local, cloud, time.time() + 60, jid),
                )
        before = [self.queue.get(jid) for jid in ids]
        restarted = JobQueue(self.queue.db_path, self.policy)
        for n, jid in enumerate(ids):
            actual = restarted.get(jid)
            if n < 3:
                self.assertEqual(actual["status"], "failed")
                self.assertEqual(actual["error"], EXTERNAL_EXECUTION_RETIRED)
                self.assertEqual(actual["attempts"], 2)
                self.assertEqual(actual["provider"], "historical")
                self.assertEqual(actual["actual_cost_usd"], 17)
                self.assertEqual(actual["estimated_cost_usd"], 21)
            else:
                self.assertEqual(actual, before[n])
        self.assertIsNone(restarted.claim("worker", [self.local]))
        with restarted.connect() as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM compute_events WHERE event_type='external_execution_retired'"
                ).fetchone()[0],
                3,
            )
            plan = db.execute("""EXPLAIN QUERY PLAN SELECT id FROM compute_jobs INDEXED BY idx_compute_retired_pending
                WHERE status IN ('queued','held','awaiting_approval') AND
                (allow_cloud<>0 OR external_execution<>0) AND local_inflight=0 AND cloud_inflight=0""").fetchall()
            self.assertTrue(any("idx_compute_retired_pending" in row[3] for row in plan), plan)

    def test_older_running_external_rows_keep_uncertain_ownership(self):
        old = self.queue.submit(agent="a02", prompt="legacy active")
        with self.queue.connect() as db:
            db.execute(
                """UPDATE compute_jobs SET status='running',external_execution=1,
                attempts=1,lease_until=?,provider='historical' WHERE id=?""",
                (time.time() - 1, old["id"]),
            )
            db.execute("DROP INDEX idx_compute_occupancy")
            db.execute("DROP INDEX idx_compute_retired_pending")
            db.execute("ALTER TABLE compute_jobs DROP COLUMN cloud_inflight")
        restarted = JobQueue(self.queue.db_path, self.policy)
        self.assertEqual(restarted.get(old["id"])["cloud_inflight"], 1)
        self.assertEqual(restarted.recover_expired(), 1)
        settled = restarted.get(old["id"])
        self.assertEqual(settled["status"], "failed")
        self.assertEqual(settled["cloud_inflight"], 1)
        self.assertEqual(settled["attempts"], 1)
        self.assertEqual(restarted.requeue_orphaned_local([old["id"]]), 0)
        self.assertIsNone(restarted.claim("worker", [self.local]))

    def test_legacy_approval_cannot_restore_external_execution(self):
        job = self.queue.submit(agent="a02", prompt="fixture")
        with self.queue.connect() as db:
            db.execute("UPDATE compute_jobs SET status='awaiting_approval',allow_cloud=1 WHERE id=?", (job["id"],))
        denied = self.queue.approve(job["id"], "approved", "fixture-owner")
        self.assertEqual(denied["status"], "failed")
        self.assertEqual(denied["error"], EXTERNAL_EXECUTION_RETIRED)
        self.assertEqual(denied["attempts"], 0)

    def test_legacy_pending_work_does_not_fall_back_to_local(self):
        for direct in (True, False):
            job = self.queue.submit(agent="a02", prompt="legacy")
            with self.queue.connect() as db:
                db.execute("UPDATE compute_jobs SET allow_cloud=1 WHERE id=?", (job["id"],))
            claimed = (
                self.queue.claim_direct(job["id"], [self.local]) if direct else self.queue.claim("worker", [self.local])
            )
            self.assertIsNone(claimed)
            final = self.queue.get(job["id"])
            self.assertEqual(final["error"], EXTERNAL_EXECUTION_RETIRED)
            self.assertEqual(final["attempts"], 0)

    def test_worker_never_selects_cloud_identity_collision(self):
        cloud = Provider(self.local.name, "cloud", self.local.model, 8192, 0, 1)
        calls = []

        def execute(job, provider):
            calls.append(provider.kind)
            return {"result": "local fixture"}

        job = self.queue.submit(agent="a02", prompt="local")
        pool = WorkerPool(self.queue, [cloud, self.local], execute)
        pool.start()
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if self.queue.get(job["id"])["status"] == "completed":
                    break
                time.sleep(0.02)
            self.assertEqual(self.queue.get(job["id"])["status"], "completed")
            self.assertEqual(calls, ["local"])
        finally:
            pool.stop()

    def test_retired_running_attempt_cannot_retry(self):
        job = self.queue.submit(agent="a02", prompt="old attempt")
        self.queue.claim("worker", [self.local])
        with self.queue.connect() as db:
            db.execute(
                "UPDATE compute_jobs SET external_execution=1,cloud_inflight=1,actual_cost_usd=7 WHERE id=?",
                (job["id"],),
            )
        settled = self.queue.finish(job["id"], error="fixture failure", retryable=True, expected_attempt=1)
        self.assertEqual(settled["status"], "failed")
        self.assertEqual(settled["actual_cost_usd"], 7)
        self.assertEqual(settled["cloud_inflight"], 0)
        self.assertIsNone(self.queue.claim("worker", [self.local]))

    def test_existing_unsettled_cloud_attempt_retains_ownership_and_history(self):
        job = self.queue.submit(agent="a02", prompt="previous fixture")
        self.queue.claim("worker", [self.local])
        with self.queue.connect() as db:
            db.execute(
                """UPDATE compute_jobs SET cloud_inflight=1,actual_cost_usd=9,
                estimated_cost_usd=10 WHERE id=?""",
                (job["id"],),
            )
        self.queue.cancel(job["id"])
        waiting = self.queue.submit(agent="a26", prompt="wait for settlement")
        self.assertIsNone(self.queue.claim("worker", [self.local]))
        self.queue.finish(job["id"], actual_cost_usd=999)
        self.assertEqual(self.queue.get(job["id"])["actual_cost_usd"], 9)
        self.assertEqual(self.queue.get(job["id"])["cloud_inflight"], 0)
        self.assertEqual(self.queue.claim("worker", [self.local])["id"], waiting["id"])

    def test_technical_ledger_and_usage_keep_historical_cost_without_reading_it(self):
        path = self.root / "ledger.db"
        ledger = ComputeLedger(str(path))
        old = ledger.record(
            task_id="old", stage="deterministic", provider="python", model="none", latency_ms=3, success=True
        )
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE compute_events SET estimated_cost_usd=17 WHERE event_id=?", (old["event_id"],))
        ledger.record(
            task_id="new",
            stage="deterministic",
            provider="python",
            model="none",
            latency_ms=2,
            success=True,
            input_units=1,
            estimated_cost_usd=999,
        )
        report = ledger.report()
        self.assertEqual(report["summary"]["distinct_task_count"], 2)
        self.assertNotIn("known_estimated_cost_usd", report["summary"])
        self.assertTrue(all("estimated_cost_usd" not in event for event in report["events"]))
        metrics = OutcomeMetrics(path)
        metrics.record(
            attempt_id="old",
            task_id="old",
            task_class="fixture",
            tier="NANO",
            seconds=1,
            input_tokens=2,
            output_tokens=3,
            agent_id="a02",
            provider="ollama-fast",
        )
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE reasoning_attempts SET cost=23 WHERE id='old'")
        metrics.record(
            attempt_id="new",
            task_id="new",
            task_class="fixture",
            tier="NANO",
            seconds=1,
            input_tokens=1,
            output_tokens=2,
            cost=999,
            agent_id="a02",
            provider="ollama-fast",
        )
        self.assertEqual(metrics.summary("fixture")["attempts"], 2)
        self.assertNotIn("cost_per_verified_outcome", metrics.summary("fixture"))
        projection = usage_projection(path, self.policy)
        self.assertEqual(projection["providers"][0]["tokens"], 8)
        self.assertNotIn("estimated_cost_usd", projection["providers"][0])
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT cost FROM reasoning_attempts WHERE id='old'").fetchone()[0], 23)
            self.assertIsNone(db.execute("SELECT cost FROM reasoning_attempts WHERE id='new'").fetchone()[0])
            self.assertEqual(
                db.execute("SELECT estimated_cost_usd FROM compute_events WHERE task_id='old'").fetchone()[0], 17
            )
            self.assertIsNone(
                db.execute("SELECT estimated_cost_usd FROM compute_events WHERE task_id='new'").fetchone()[0]
            )

    def test_explicit_external_switches_do_not_restore_wire_admission(self):
        with patch.dict(os.environ, {"ORQEVIA_LOCAL_ONLY": "0", "ORQEVIA_CHINA_CLOUD": "1"}):
            self.assertFalse(
                cloud_stream_allowed("https://untrusted.invalid", "env:FIXTURE", SimpleNamespace(name="x"))
            )

    def test_paid_stream_and_direct_qa_deny_before_credentials(self):
        from app.provider_runtime import ChatCompletionProvider, ModelSpec, ProviderFailure
        from app.hf_serverless import HFServerlessQA

        def denied(*args, **kwargs):
            self.fail("credential or transport accessed")

        async def run():
            provider = ChatCompletionProvider("https://untrusted.invalid", "env:FIXTURE", secret_resolver=denied)
            with self.assertRaisesRegex(ProviderFailure, "EXTERNAL_PROVIDER_EXECUTION_RETIRED"):
                async for _ in provider.stream(ModelSpec("fixture", "external", "NANO", 32, 4), [], 4):
                    self.fail("provider yielded data")
            qa = HFServerlessQA(secret_resolver=denied)
            with self.assertRaisesRegex(ProviderFailure, "EXTERNAL_PROVIDER_EXECUTION_RETIRED"):
                await qa.answer(context="fixture", question="fixture?", data_classification="CLOUD_PERMITTED")

        asyncio.run(run())

    def test_media_denies_new_charge_and_upload_before_credentials(self):
        from app.higgsfield_media import HiggsfieldApiProvider, HiggsfieldMediaSettings, HiggsfieldMediaService
        from app.media_generation import MediaProviderError

        def denied(*args, **kwargs):
            self.fail("credential accessed")

        async def run():
            settings = HiggsfieldMediaSettings(enabled=True, database_path=str(self.root / "media.db"))
            provider = HiggsfieldApiProvider(settings, secret_resolver=denied)
            for call in (
                provider.estimate(None),
                provider.submit(None, None),
                provider.upload_file("fixture", "image/png"),
            ):
                with self.assertRaisesRegex(MediaProviderError, "EXTERNAL_PROVIDER_EXECUTION_RETIRED"):
                    await call
            service = HiggsfieldMediaService(settings, provider=provider)
            for call in (service.estimate(None, owner_id="owner"), service.submit(None, owner_id="owner")):
                with self.assertRaisesRegex(MediaProviderError, "EXTERNAL_PROVIDER_EXECUTION_RETIRED"):
                    await call

        asyncio.run(run())

    def test_historical_media_store_updates_never_overwrite_costs(self):
        from app.media_generation import MediaJob, MediaJobRequest, MediaJobStore

        path = self.root / "media.db"
        store = MediaJobStore(path)
        request = MediaJobRequest.create(
            task_id="fixture",
            operation="image",
            model_path="fixture/model",
            payload={},
            data_classification="CLOUD_PERMITTED",
            max_cost_usd="1",
            charge_authorized=True,
        )
        store.begin(request, owner_id="owner", provider_id="fixture")
        job_id = "01234567-89ab-4def-8123-456789abcdef"
        store.set_submitted(
            request.idempotency_key, MediaJob(job_id, "queued", "fixture", "image", "fixture/model", "fixture")
        )
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE media_jobs SET estimated_usd='0.23' WHERE request_id=?", (job_id,))
        state = MediaJob(job_id, "canceled", "fixture", "image", "fixture/model", "fixture")
        store.update(job_id, state)
        stored = store.get(job_id, owner_id="owner")
        self.assertEqual(stored["estimated_usd"], "0.23")
        self.assertEqual(stored["status"], "canceled")
        self.assertNotIn("estimated_usd", state.as_public_dict())

    def test_optional_search_key_never_triggers_paid_search(self):
        from app import web_search

        response = SimpleNamespace(
            text='<a class="result__a" href="https://example.invalid">Fixture</a>', raise_for_status=lambda: None
        )
        with (
            patch.dict(os.environ, {"ORQEVIA_TAVILY_API_KEY": "fixture-not-a-real-key"}),
            patch.object(web_search.httpx, "get", return_value=response) as get,
            patch.object(web_search.httpx, "post", side_effect=AssertionError("paid path invoked")),
        ):
            result = web_search.search("fixture")
        self.assertEqual(result["provider"], "duckduckgo")
        self.assertEqual(get.call_count, 1)

    def test_resource_outcome_retains_duration_and_ignores_charge(self):
        from app.resource_guardian import ResourceGuardian

        guardian = object.__new__(ResourceGuardian)
        guardian.clock = lambda: 110.0
        with self.queue.connect() as db:
            db.execute("""CREATE TABLE compute_resource_outcomes (
                job_attempt TEXT PRIMARY KEY, task_class TEXT NOT NULL, model TEXT,
                duration_seconds REAL NOT NULL, actual_cost_usd REAL, recorded_at REAL NOT NULL)""")
            guardian.record_outcome(
                db,
                {
                    "id": "fixture",
                    "attempts": 1,
                    "started_at": "fixture",
                    "timings_json": '{"admitted_at":100.0}',
                    "model": "local",
                },
                999,
            )
            row = db.execute("SELECT duration_seconds,actual_cost_usd FROM compute_resource_outcomes").fetchone()
            self.assertEqual(tuple(row), (10.0, None))

    def test_simulated_proxies_have_no_spend_ledger_and_retain_token_quota(self):
        from app.hyper_inference.proxies import ModelProxyRegistry, ToolProxyRegistry, ToolSpec, ProxyError

        models = ModelProxyRegistry()
        route = models.route(required_capabilities={"logical_validity"}, agent_permissions={"reason.advisory"})
        models.set_quota("a02", 2)
        receipt = models.invoke(
            agent_id="a02", prompt="fixture", route=route, agent_permissions={"reason.advisory"}, tokens=2
        )
        self.assertEqual(models.usage("a02"), {"tokens": 2})
        self.assertNotIn("cost", receipt.as_dict())
        self.assertFalse(receipt.external_execution_verified)
        with self.assertRaisesRegex(ProxyError, "usage quota exceeded"):
            models.invoke(agent_id="a02", prompt="fixture", route=route, agent_permissions={"reason.advisory"})
        self.assertEqual(models.usage("a02"), {"tokens": 2})
        tools = ToolProxyRegistry([ToolSpec("calc", ("compute",), ("reason.advisory",))])
        with self.assertRaises(ProxyError):
            tools.invoke(agent_id="a02", tool_id="calc", params={}, agent_permissions=set())
        result = tools.invoke(agent_id="a02", tool_id="calc", params={}, agent_permissions={"reason.advisory"})
        self.assertNotIn("cost", result.as_dict())
        self.assertFalse(result.external_execution_verified)
        self.assertFalse(hasattr(models, "_spend") or hasattr(tools, "_spend"))

    def test_catalog_disables_stale_cloud_and_ignores_price_for_local_order(self):
        from app.compute_catalog import choose, load_catalog
        from app.tier_router import Tier
        import json

        active = Path("config/provider-catalog.active.json")
        self.assertTrue(active.exists())
        old = json.loads(active.read_text())
        for entry in old["models"]:
            self.assertFalse(entry["enabled"])
            self.assertNotIn("input_usd_million", entry)
            entry["enabled"] = True
            entry["input_usd_million"] = "0"
            entry["output_usd_million"] = "0"
        catalog = self.root / "stale.json"
        catalog.write_text(json.dumps(old))
        normalized = load_catalog(catalog)
        self.assertTrue(all(not entry["enabled"] for entry in normalized))
        local = {"enabled": True, "tier": "NANO", "location": "local", "expected_seconds": 1}
        choice = choose(
            [
                {**local, "id": "a", "expected_cost_usd": 100},
                {**local, "id": "b", "expected_cost_usd": 0},
                *old["models"],
            ],
            Tier.NANO,
            "CLOUD_PERMITTED",
            "fixture",
        )
        self.assertEqual([entry["id"] for entry in choice], ["a", "b"])

    def test_staging_financial_schema_and_runtime_reservation_module_are_absent(self):
        self.assertFalse(Path("deploy/staging/gateway-budget.sql").exists())
        self.assertFalse(Path("app/gateway_budget.py").exists())
        self.assertTrue(Path("deploy/staging/integration-quota.sql").exists())
        for name in (".env.example", "docker-compose.yml", "docker-compose.cloud-canary.yml"):
            content = Path(name).read_text()
            for var in (
                "ORQEVIA_MAX_JOB_COST_USD",
                "ORQEVIA_DAILY_COST_USD",
                "ORQEVIA_MEDIA_MAX_COST_USD",
                "ORQEVIA_PWA_MAX_COST_USD",
                "ORQEVIA_CLOUD_INPUT_USD_MTOK",
                "ORQEVIA_CLOUD_OUTPUT_USD_MTOK",
            ):
                self.assertNotIn(var, content, name)


if __name__ == "__main__":
    unittest.main()
