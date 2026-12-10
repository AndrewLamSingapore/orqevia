"""Offline regression checks for Academy held-out and snapshot boundaries."""
import pytest

from app.academy import Academy, AcademyError


@pytest.mark.parametrize("scenario", ["s-autonomy-02", "s-probability-acceptance"])
def test_heldout_training_rejected(scenario):
    academy = Academy()
    with pytest.raises(AcademyError, match="held-out"):
        academy.submit_training_attempt("a01", "autonomy-safety", scenario,
                                        tokens=1, wall_seconds=1)
    assert not academy.training_attempts


def test_preexisting_training_exposure_blocks_assessment():
    academy = Academy(training_attempts=[{"scenario_id": "s-autonomy-02",
        "agent_id": "a02", "room_id": "autonomy-safety"}])
    with pytest.raises(AcademyError, match="training exposure"):
        academy.submit_assessment("a01", "autonomy-safety", "s-autonomy-02",
                                  outcome={"passed": True})
    assert not academy.assessment_results


@pytest.mark.parametrize("tokens", [True, 1.5, float("nan"), -1, 20001])
def test_invalid_token_budget(tokens):
    academy = Academy()
    with pytest.raises(AcademyError):
        academy.submit_training_attempt("a01", "strategy", "s-strategy-01",
                                        tokens=tokens, wall_seconds=1)
    assert not academy.training_attempts


@pytest.mark.parametrize("seconds", [True, float("nan"), float("inf"), -1, 1801, "1"])
def test_invalid_time_budget(seconds):
    academy = Academy()
    with pytest.raises(AcademyError):
        academy.submit_training_attempt("a01", "strategy", "s-strategy-01",
                                        tokens=1, wall_seconds=seconds)
    assert not academy.training_attempts


def test_training_and_feedback_snapshots():
    academy = Academy()
    payload = {"nested": [1]}
    attempt = academy.submit_training_attempt("a01", "strategy", "s-strategy-01",
                                              tokens=1, wall_seconds=0.5, result=payload)
    payload["nested"].append(2)
    attempt["result"]["nested"].append(3)
    feedback = academy.record_feedback(attempt["attempt_id"], "reviewed")
    feedback["feedback"].clear()
    assert academy.training_attempts[0]["result"] == {"nested": [1]}
    assert len(academy.training_attempts[0]["feedback"]) == 1


def test_assessment_snapshot_remains_advisory():
    academy = Academy()
    payload = {"details": {"passed": False}}
    assessment = academy.submit_assessment("a01", "autonomy-safety", "s-autonomy-02",
                                            outcome=payload)
    payload["details"]["passed"] = True
    assessment["outcome"]["details"]["passed"] = True
    assert academy.assessment_results[0]["outcome"]["details"]["passed"] is False
    assert academy.assessment_results[0]["status"] == "assessed_not_certified"
