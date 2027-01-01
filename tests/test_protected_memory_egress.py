"""Protected memory must not reach unapproved model transports."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.cognitive_orchestrator import CognitiveOrchestrator, PortalGrounder
from app.hybrid_memory import HybridMemory
from app.memory import MemoryStore
from app.model_gateway import ModelResult
from app.routing_policy import RoutingPolicy


class ProtectedMemoryEgressTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ,
            {
                "ORQEVIA_DATA_DIR": folder.name,
                "ORQEVIA_COGNITIVE_BOARD_ENABLED": "0",
                "ORQEVIA_INDEPENDENT_AI": "0",
                "ORQEVIA_CHINA_CLOUD": "0",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.store = MemoryStore(str(Path(folder.name) / "mem.db"))
        self.store.put_governed(
            memory_class="protected",
            key="secret-fixture",
            value={"summary": "protected synthetic canary"},
            authority="owner",
        )

    def test_protected_embedding_refuses_unapproved_endpoint(self):
        hybrid = HybridMemory(
            self.store, SimpleNamespace(ollama_base_url="https://unapproved.invalid", embedding_model="fixture")
        )
        with patch.object(hybrid, "_embed", side_effect=AssertionError("transport must not be called")) as embed:
            result = hybrid.index_pending(limit=1)
            self.assertEqual(result["indexed"], 0)
            self.assertEqual(result["failed"], 1)
            embed.assert_not_called()

    def test_protected_embedding_preserves_approved_local_route(self):
        hybrid = HybridMemory(
            self.store, SimpleNamespace(ollama_base_url="http://127.0.0.1:11434", embedding_model="fixture")
        )
        with patch.object(hybrid, "_embed", return_value=[1.0, 0.0]) as embed:
            self.assertEqual(hybrid.index_pending(limit=1)["indexed"], 1)
            embed.assert_called_once()

    def engine(self, endpoint):
        engine = CognitiveOrchestrator.__new__(CognitiveOrchestrator)
        engine.memory = self.store
        engine.hybrid_memory = SimpleNamespace(search=lambda *a, **k: self.store.search("secret-fixture"))
        engine.portal = PortalGrounder(base_url="")
        engine.routing = RoutingPolicy()
        engine.gateway = SimpleNamespace(
            ollama_url=endpoint,
            local_fast="fixture",
            local_deep="fixture",
            local_evaluator="fixture",
            frontier_available=True,
            local=lambda **kwargs: ModelResult(
                "trace", "local_ai", "ollama", "fixture", "derived protected draft", 1, {}
            ),
        )
        engine.authority_runtime = SimpleNamespace(
            resolve_path=lambda *a: ["a01"],
            begin_path=lambda *a, **k: "trace",
            stage=lambda **k: None,
        )
        return engine

    def test_protected_plan_and_post_local_route_never_escalate(self):
        engine = self.engine("http://127.0.0.1:11434")
        plan = engine.plan(intent="secret-fixture", allow_frontier=True)
        self.assertFalse(plan.reasoning_route["frontier_allowed"])
        with patch.object(
            engine.gateway, "frontier", create=True, side_effect=AssertionError("frontier denied")
        ) as frontier:
            with patch(
                "app.cognitive_orchestrator.evaluate_generated_answer",
                return_value={
                    "released": False,
                    "score": 0.4,
                    "blocking_metrics": [],
                    "evidence_gaps": [],
                },
            ):
                result = engine.execute(intent="secret-fixture", allow_frontier=True)
            frontier.assert_not_called()
            self.assertFalse(result["escalated"])
            self.assertEqual(result["plan"]["reasoning_route"]["selected_stage"], "confidence_hold")

    def test_protected_generation_refuses_unapproved_endpoint(self):
        engine = self.engine("https://unapproved.invalid")
        with patch.object(engine.gateway, "local", side_effect=AssertionError("local transport denied")) as local:
            with self.assertRaisesRegex(ValueError, "isolated Ollama"):
                engine.execute(intent="secret-fixture", allow_frontier=True)
            local.assert_not_called()


if __name__ == "__main__":
    unittest.main()
