"""Qualification contracts without generation or live services."""

import pytest
from app.response_schema import canonicalize_schema
from scripts.benchmark_eco_runtime import trial_spec


@pytest.mark.parametrize("role,model", [("fast", "gemma3:1b"), ("deep", "gemma3:12b")])
def test_trial_schema_is_supported_and_never_supplies_expected_answers(role, model):
    spec = trial_spec(model, 4, role)
    schema = canonicalize_schema(spec["response_schema"])
    assert schema["type"] == "object"
    assert set(schema["required"]) == set(spec["expected"])
    assert all(set(p) == {"type"} for p in schema["properties"].values())
    assert spec["context"] == 8192


def test_embedding_trial_uses_three_finite_semantic_inputs_without_generation_schema():
    spec = trial_spec("embeddinggemma:300m-qat-q4_0", 4, "embedding")
    assert len(spec["inputs"]) == 3
    assert spec["inputs"][0] == spec["inputs"][1]
    assert "response_schema" not in spec


def test_embedding_benchmark_aggregates_every_call_and_preserves_unknown():
    from scripts.benchmark_eco_runtime import summarize_embedding_responses
    rows = [
        {"embedding": [1, 2], "prompt_eval_count": 3, "load_duration": 10, "total_duration": 100},
        {"embedding": [1, 2], "prompt_eval_count": 4, "load_duration": 20, "total_duration": 200},
        {"embedding": [-2, 1], "prompt_eval_count": 5, "load_duration": 0, "total_duration": 300},
    ]
    summary, metrics, passed = summarize_embedding_responses(rows)
    assert passed and summary["vectors"] == 3 and summary["dimensions"] == 2
    assert summary["identical_input_similarity"] > .999
    assert abs(summary["different_input_similarity"]) < 1e-12
    assert metrics == {"total_duration": 600, "load_duration": 30, "prompt_eval_count": 12}
    rows[1]["prompt_eval_count"] = True
    rows[1]["total_duration"] = 2**63 - 1
    _, metrics, passed = summarize_embedding_responses(rows)
    assert passed and metrics["prompt_eval_count"] is None and metrics["total_duration"] is None
    assert metrics["load_duration"] == 30


def test_embedding_benchmark_rejects_invalid_vectors_and_dimensions():
    from scripts.benchmark_eco_runtime import summarize_embedding_responses
    for vector in ([0, 0], [True, 1], ["1", 2], [1], [float("inf"), 1], [10**400, 1]):
        rows = [{"embedding": [1, 2]}, {"embedding": vector}, {"embedding": [2, 1]}]
        try:
            summarize_embedding_responses(rows)
        except (ValueError, OverflowError):
            pass
        else:
            raise AssertionError("invalid vector accepted")
