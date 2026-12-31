"""Regression coverage for connection ownership and provider preflight boundaries."""

import asyncio
import sqlite3
from unittest.mock import patch

import pytest

from app.agent_notebooks import AgentNotebookStore, NotebookPrincipal, NotebookNotFound
from app.project_workflows import ProjectWorkflowStore
from app.provider_runtime import complete, complete_with_fallback, ProviderFailure
from tests.test_provider_runtime import MODEL


@pytest.mark.parametrize("operation", ["progress", "missing_run", "projects", "missing_project"])
def test_read_connections_close_on_success_and_failure(tmp_path, operation):
    if operation in ("progress", "missing_run"):
        store = ProjectWorkflowStore(tmp_path / "workflow.db")
        action = lambda: store.task_progress("missing") if operation == "progress" else store.run("missing")
        expected = KeyError if operation == "missing_run" else None
    else:
        store = AgentNotebookStore(tmp_path / "notebooks.db", embedder=lambda _: [1.0, 2.0])
        owner = NotebookPrincipal("owner", "OWNER")
        action = lambda: (
            store.project_list(owner) if operation == "projects" else store.project_members(owner, "missing")
        )
        expected = NotebookNotFound if operation == "missing_project" else None
    opened = []
    original = store.connect

    def tracked():
        connection = original()
        opened.append(connection)  # Retain it: garbage collection cannot hide leaked ownership.
        return connection

    try:
        with patch.object(store, "connect", tracked):
            for _ in range(10):
                if expected:
                    with pytest.raises(expected):
                        action()
                else:
                    action()
        assert len(opened) == 10
        for connection in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
    finally:
        for connection in opened:
            connection.close()


@pytest.mark.parametrize("timeout", [True, False, 10**1000, float("inf"), float("nan"), "1", 0, -1])
@pytest.mark.parametrize("fallback", [False, True])
def test_invalid_timeout_fails_before_provider_or_authorization(timeout, fallback):
    calls = []

    def authorize(*args):
        calls.append(args)
        return True

    with pytest.raises(ProviderFailure, match="INVALID_TIMEOUT"):
        if fallback:
            asyncio.run(
                complete_with_fallback(
                    [(None, MODEL)], [], authorize_candidate=authorize, output_tokens=16, timeout=timeout
                )
            )
        else:
            asyncio.run(complete(None, MODEL, [], output_tokens=16, timeout=timeout))
    assert not calls


@pytest.mark.parametrize("budget", [True, False, 1.5, "16", None, 0, -1, 129])
def test_output_budget_requires_positive_integer_before_transport(budget):
    with pytest.raises(ProviderFailure, match="OUTPUT_BUDGET_INVALID") as caught:
        asyncio.run(complete(None, MODEL, [], output_tokens=budget))
    assert caught.value.pre_execution


def test_invalid_unicode_fails_before_transport():
    with pytest.raises(ProviderFailure, match="INVALID_MESSAGES"):
        asyncio.run(complete(None, MODEL, [{"content": "\ud800"}], output_tokens=16))


@pytest.mark.parametrize("kind", ["debate", "conditioning", "metrics", "registry", "release"])
def test_other_raw_connection_stores_close_reads(tmp_path, kind):
    from app.agent_conditioning import BehaviorProfileStore
    from app.debate import DebateStore
    from app.model_registry import ModelRegistryStore
    from app.outcome_metrics import OutcomeMetrics
    from app.release_gate import ReleaseGateLedger

    if kind == "debate":
        store = DebateStore(tmp_path / "debate.db")
        action = store.list
    elif kind == "conditioning":
        notebooks = AgentNotebookStore(tmp_path / "notebook.db", embedder=lambda _: [1.0, 2.0])
        store = BehaviorProfileStore(notebooks)
        action = lambda: store.get("a01")
    elif kind == "metrics":
        store = OutcomeMetrics(tmp_path / "metrics.db")
        action = lambda: store.summary("fixture")
    elif kind == "registry":
        store = ModelRegistryStore(tmp_path / "registry.db")
        action = lambda: store.get("missing", "1.0.0")
    else:
        store = ReleaseGateLedger(tmp_path / "release.db")
        action = store.withheld_today
    opened = []
    original = store.connect

    def tracked():
        db = original()
        opened.append(db)
        return db

    try:
        with patch.object(store, "connect", tracked):
            try:
                action()
            except KeyError:
                assert kind == "registry"
        assert opened
        for db in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
    finally:
        for db in opened:
            db.close()


@pytest.mark.parametrize("query", ["SELECT COUNT(*) FROM fixture", "SELECT COUNT(*) FROM missing"])
def test_interface_observation_closes_connection_on_query_failure_and_success(tmp_path, query):
    from app import interface_node

    path = tmp_path / "observation.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE fixture (value TEXT)")
    db.close()
    opened = []
    original = sqlite3.connect

    def tracked(*args, **kwargs):
        connection = original(*args, **kwargs)
        opened.append(connection)
        return connection

    try:
        with patch.object(sqlite3, "connect", tracked):
            result = interface_node._observed_count(path, query)
        assert result["status"] == ("UNAVAILABLE" if "missing" in query else "OBSERVED")
        assert len(opened) == 1
        with pytest.raises(sqlite3.ProgrammingError):
            opened[0].execute("SELECT 1")
    finally:
        for connection in opened:
            connection.close()
