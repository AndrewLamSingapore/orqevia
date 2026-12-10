"""Default routing must not manufacture evidence from reference vector keys."""

from unittest.mock import patch

from app.hyper_inference.matrices import VectorStore
from app.hyper_inference.router import AdaptiveInferenceRouter


def test_reference_vectors_are_not_grounding_evidence():
    store = VectorStore({"synthetic-key": [1.0, 2.0]})
    router = AdaptiveInferenceRouter(vector_store=store)
    with patch.object(store, "search", side_effect=AssertionError("unqualified retrieval")) as search:
        result = router.route(objective="diagnose failure", agent_id="a01", agent_permissions=set())
    search.assert_not_called()
    assert result.evidence_retrieved == 0
    assert "grounding evidence for objective" in result.evidence_requests
    assert result.conclusion["verified"] is False
    assert not result.executed_external_action


def test_explicit_evidence_is_preserved_without_reference_retrieval():
    store = VectorStore({"synthetic-key": [1.0, 2.0]})
    router = AdaptiveInferenceRouter(vector_store=store)
    with patch.object(store, "search", side_effect=AssertionError("unqualified retrieval")) as search:
        result = router.route(
            objective="diagnose failure",
            agent_id="a01",
            agent_permissions=set(),
            evidence=[{"proposition": "observed failure", "evidence_id": "fixture-1"}],
        )
    search.assert_not_called()
    assert result.evidence_retrieved == 1
    assert "grounding evidence for objective" not in result.evidence_requests
    assert result.conclusion["verified"] is False


def test_reference_vector_store_remains_usable_as_explicit_numeric_utility():
    store = VectorStore({"a": [1.0, 0.0], "b": [0.0, 1.0]})
    assert store.search([1.0, 0.0], top_k=1) == [("a", 1.0)]
