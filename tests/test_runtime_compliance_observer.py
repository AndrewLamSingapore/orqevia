from scripts.observe_runtime_compliance import enforcement_matrix, safe_settings


def test_environment_projection_never_exports_secrets_or_unknown_values():
    assert safe_settings(
        ["ORQEVIA_OUTPUT_QUEUE_MODE=direct", "API_KEY=private", "PASSWORD=private", "UNKNOWN=private", "malformed"]
    ) == {"ORQEVIA_OUTPUT_QUEUE_MODE": "direct"}


def test_direct_runtime_cannot_claim_requested_profile_is_enforced():
    report = enforcement_matrix("ULTRA_ECO", {"ORQEVIA_OUTPUT_QUEUE_MODE": "direct"}, {})
    assert not report["profile_matches"]
    assert report["shared_admission"] == "NOT_ENFORCED"
    assert report["duplicate_requests_prevented"] is None
    assert report["actual_inference_requests"] is None


def test_new_mode_and_schema_are_not_functional_acceptance():
    report = enforcement_matrix(
        "HOME_ECO", {"ORQEVIA_OUTPUT_QUEUE_MODE": "home_eco"}, {"lifecycle_columns_present": True}
    )
    assert report["profile_matches"]
    assert report["shared_admission"] == "DEPLOYED_NOT_FUNCTIONALLY_VERIFIED"
    assert report["all_21_agents_functional"] == "NOT_ESTABLISHED_BY_REGISTRATION_OR_CONTAINER_HEALTH"


def test_database_pause_does_not_claim_full_eco_profile_or_deduplication():
    report = enforcement_matrix(
        "ULTRA_ECO",
        {"ORQEVIA_OUTPUT_QUEUE_MODE": "direct"},
        {
            "background_admission": {"paused": 1, "generation": 0},
            "background_trigger_present": True,
            "background_starts_since_pause": 0,
        },
    )
    assert report["background_admission"] == "PAUSED_DATABASE_ENFORCEMENT_PRESENT"
    assert report["new_background_starts_since_pause"] == 0
    assert not report["profile_matches"]
    assert report["duplicate_requests_prevented"] is None


def test_single_flight_journal_counts_eligible_consumers_not_actual_requests():
    import sqlite3

    from scripts.observe_runtime_compliance import COALESCED_CONSUMERS_SQL, JOURNAL_PROBE

    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            CREATE TABLE compute_jobs(id TEXT, attempts INTEGER);
            CREATE TABLE compute_single_flights(id TEXT, source_job_id TEXT);
            CREATE TABLE compute_flight_consumers(flight_id TEXT, cancelled INTEGER);
            INSERT INTO compute_jobs VALUES ('a', 1), ('b', 2), ('c', 0);
            INSERT INTO compute_single_flights VALUES ('x', 'a'), ('y', 'b'), ('z', 'c'), ('p', NULL);
            INSERT INTO compute_flight_consumers VALUES
                ('x',0), ('x',0), ('x',0), ('x',1),
                ('y',0), ('y',0), ('z',0), ('z',0), ('p',0), ('p',0);
        """)
        assert db.execute(COALESCED_CONSUMERS_SQL).fetchone()[0] == 3
        db.execute("UPDATE compute_flight_consumers SET cancelled=1")
        assert db.execute(COALESCED_CONSUMERS_SQL).fetchone()[0] == 0
    compile(JOURNAL_PROBE, "<journal-probe>", "exec")
    report = enforcement_matrix("HOME_ECO", {}, {"single_flight": {"eligible_coalesced_consumers": 3}})
    assert report["eligible_coalesced_consumers"] == 3
    assert report["duplicate_requests_prevented"] is None
    assert report["actual_inference_requests"] is None
    assert report["duplicate_counter_state"] == "JOURNAL_ELIGIBLE_CONSUMERS_ONLY"


def test_legacy_or_malformed_single_flight_counts_are_unknown():
    for raw in ({"coalesced_consumers": 9}, {"eligible_coalesced_consumers": -1},
                {"eligible_coalesced_consumers": True}, {"eligible_coalesced_consumers": "3"}):
        report = enforcement_matrix("HOME_ECO", {}, {"single_flight": raw})
        assert report["eligible_coalesced_consumers"] is None
        assert report["duplicate_requests_prevented"] is None
        assert report["duplicate_counter_state"] == "NOT_INSTRUMENTED"
