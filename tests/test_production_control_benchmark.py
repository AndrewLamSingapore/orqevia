"""Offline contract tests; not evidence of deployed runtime performance."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "benchmarks/run_production_control.py"
spec = importlib.util.spec_from_file_location("production_benchmark", PATH)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


@pytest.mark.parametrize("mutation", [None, "health", "redirect", "location", "frame", "retired"])
def test_readiness_contract(monkeypatch, mutation):
    def request(path, method="GET", body=None, *, follow_redirects=True):
        if path == "/health":
            return 200, b'{"ok": false}' if mutation == "health" else b'{"ok": true}', {"Cache-Control": "no-store"}
        assert not follow_redirects
        if path == "/control":
            return (
                (200 if mutation == "redirect" else 307),
                b"",
                {
                    "Location": "/old" if mutation == "location" else "/pwa/?view=console",
                    "X-Frame-Options": "SAMEORIGIN" if mutation == "frame" else "DENY",
                },
            )
        assert path == "/control/app.js"
        return (200 if mutation == "retired" else 410), b"", {}

    monkeypatch.setattr(benchmark, "request", request)
    if mutation is None:
        benchmark.ready()
    else:
        with pytest.raises(AssertionError):
            benchmark.ready()


def test_optimized_validation_rejects_false():
    code = "import runpy; runpy.run_path(" + repr(str(PATH)) + ")['require'](False)"
    result = subprocess.run([sys.executable, "-O", "-c", code], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Production benchmark validation failed" in result.stderr


def test_case_inventory():
    from collections import Counter

    assert Counter(case[0] for case in benchmark.cases()) == {
        "sha256": 20,
        "json_format": 15,
        "json_validate": 15,
    }
