from app.event_detection import DetectionEngine


def _event(mag=6.0, lat=1.3, lon=103.8, event_id="e1"):
    return {
        "event_id": event_id,
        "magnitude": mag,
        "location": {"lat": lat, "lon": lon},
        "source": "USGS",
        "observed_at": "2026-01-01T00:00:00+00:00",
    }


def test_rule_fires_once_and_suppresses_duplicates(tmp_path):
    engine = DetectionEngine(tmp_path / "alerts.json")
    engine.add_rule("r1", min_magnitude=5.0, geo_scope=[0, 5, 100, 110], severity="HIGH", cooldown_seconds=60)
    first = engine.evaluate(_event(), now=1000)
    dup = engine.evaluate(_event(), now=1010)
    assert first is not None and first["delivery_status"] == "INTERNAL"
    assert dup is None
    assert len(engine.alerts()) == 1


def test_rule_ignores_out_of_scope(tmp_path):
    engine = DetectionEngine(tmp_path / "alerts.json")
    engine.add_rule("r1", min_magnitude=5.0, geo_scope=[0, 5, 100, 110], severity="HIGH", cooldown_seconds=60)
    assert engine.evaluate(_event(lat=-10, lon=-80), now=1000) is None


def test_restart_preserves_history(tmp_path):
    path = tmp_path / "alerts.json"
    engine = DetectionEngine(path)
    engine.add_rule("r1", min_magnitude=5.0, geo_scope=None, severity="MEDIUM", cooldown_seconds=0)
    engine.evaluate(_event(), now=1000)
    reloaded = DetectionEngine(path)
    assert len(reloaded.alerts()) == 1


def test_invalid_numeric_or_unidentified_event_cannot_create_an_alert(tmp_path):
    engine = DetectionEngine(tmp_path / "alerts.json")
    engine.add_rule("global", min_magnitude=5, geo_scope=None, severity="HIGH", cooldown_seconds=60)

    invalid = (
        _event(mag=float("nan")),
        _event(mag=float("inf")),
        _event(lat=float("nan")),
        _event(lon=float("inf")),
        _event(lat=91),
        _event(lon=-181),
        _event(lat=True),
        _event(event_id=None),
    )
    for event in invalid:
        assert engine.evaluate(event, now=1000) is None
    assert engine.alerts() == []
    assert engine.evaluate(_event(), now=1000) is not None


def test_distance_constraint_cannot_be_silently_ignored(tmp_path):
    import pytest

    engine = DetectionEngine(tmp_path / "alerts.json")
    with pytest.raises(ValueError, match="distance"):
        engine.add_rule(
            "distance", min_magnitude=5, geo_scope=None, severity="HIGH", cooldown_seconds=60, max_distance_km=1
        )
    assert engine.data["rules"] == {}
    # A previously stored unsupported constraint is not silently replayed as a global rule.
    engine.data["rules"]["old"] = {
        "min_magnitude": 5,
        "geo_scope": None,
        "severity": "HIGH",
        "cooldown_seconds": 60,
        "max_distance_km": 1,
    }
    assert engine.evaluate(_event(), now=1000) is None


def test_invalid_rule_bounds_are_rejected_before_persistence(tmp_path):
    import pytest

    path = tmp_path / "alerts.json"
    engine = DetectionEngine(path)
    before = path.read_bytes()
    for scope in ([5, 0, 100, 110], [0, 5, 110, 100], [0, 91, 0, 180], [0, 5, -181, 180], [0, float("nan"), 0, 1]):
        with pytest.raises(ValueError, match="geo_scope"):
            engine.add_rule("invalid", min_magnitude=5, geo_scope=scope, severity="HIGH", cooldown_seconds=60)
    for threshold in (float("nan"), float("inf"), True, 10**400):
        with pytest.raises(ValueError, match="min_magnitude"):
            engine.add_rule("invalid", min_magnitude=threshold, geo_scope=None, severity="HIGH", cooldown_seconds=60)
    assert path.read_bytes() == before
    assert engine.data["rules"] == {}

    scope = [0, 5, 100, 110]
    engine.add_rule("valid", min_magnitude=5, geo_scope=scope, severity="HIGH", cooldown_seconds=60)
    scope[:] = [-90, 90, -180, 180]
    assert engine.evaluate(_event(lat=-10, lon=-80), now=1000) is None
    assert engine.evaluate(_event(), now=1000) is not None
