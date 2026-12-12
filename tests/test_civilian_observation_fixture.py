import json
from datetime import datetime, timezone

import pytest

from scripts.civilian_observation_fixture import SCHEMA, digest, inspect_observation

NOW = datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc)


def fixture(**changes):
    record = {
        "schema": SCHEMA,
        "domain": "velyqua",
        "id": "fixture-1",
        "observed_at": "2026-12-10T13:55:00Z",
        "ingested_at": "2026-12-10T13:56:00Z",
        "metric": "water_temperature",
        "unit": "Cel",
        "value": 25,
        "quality": "synthetic",
        "scope": "synthetic_observation_only",
    }
    record.update(changes)
    record["sha256"] = digest(record)
    return json.dumps(record).encode()


def test_valid_fixture_never_grants_authority():
    result = inspect_observation(fixture(), now=NOW)
    assert result["action_authorized"] is False
    assert result["provenance"] == "self_reported_unverified"
    assert result["status"] == "synthetic_only"


@pytest.mark.parametrize(
    "change",
    [
        {"scope": "actuate"},
        {"domain": "the-portal"},
        {"schema": "v2"},
        {"unit": "F"},
        {"quality": "measured"},
        {"value": True},
        {"value": "25"},
        {"value": 1000},
        {"action_authorized": True},
        {"observed_at": "2026-12-10T13:00:00Z"},
        {"ingested_at": "2026-12-10T14:01:00Z"},
        {"ingested_at": "2026-12-10T13:54:00Z"},
        {"observed_at": "2026-12-10T13:55:00"},
    ],
)
def test_invalid_semantics_rejected_even_with_recomputed_digest(change):
    with pytest.raises(ValueError):
        inspect_observation(fixture(**change), now=NOW)


def test_modified_value_rejected():
    record = json.loads(fixture())
    record["value"] = 26
    with pytest.raises(ValueError, match="digest"):
        inspect_observation(json.dumps(record).encode(), now=NOW)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"id":1,"id":2}',
        b"x" * 4097,
        b"\xff",
        b"[]",
    ],
)
def test_malformed_or_oversized_rejected(raw):
    with pytest.raises(ValueError):
        inspect_observation(raw, now=NOW)
