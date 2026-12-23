"""Exercise the exact Compose model initializer with local shell fixtures."""

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which("sh")
pytestmark = pytest.mark.skipif(SHELL is None, reason="POSIX shell unavailable")

STUB = r"""
lists=0
ollama() {
  case "$1" in
    list) lists=$((lists + 1)); [ "$lists" -gt "$FAIL_LISTS" ] ;;
    show|pull) printf '%s %s\n' "$1" "$2" >&2; [ "$2" != "$MISSING" ] ;;
    *) return 99 ;;
  esac
}
timeout() {
  case "$4 $5" in
    'ollama list') [ "$1 $2 $3" = '-k 2 5' ] || return 98 ;;
    'ollama show') [ "$1 $2 $3" = '-k 2 15' ] || return 98 ;;
    'ollama pull') [ "$1 $2 $3" = '-k 5 1800' ] || return 98 ;;
    *) return 98 ;;
  esac
  shift 3
  if [ "$1 $2" = "$TIMEOUT_CALL" ]; then return 124; fi
  "$@"
}
sleep() { :; }
"""


def run(**overrides):
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    service = compose.split("\n  model-init:\n", 1)[1].split("\n  integration-gateway:\n", 1)[0]
    script = service.split("    command:\n      - |\n", 1)[1].split("    depends_on:\n", 1)[0]
    script = textwrap.dedent(script).replace("$$", "$")
    env = {
        "ORQEVIA_LOCAL_ONLY": "0",
        "ORQEVIA_INDEPENDENT_AI": "0",
        "ORQEVIA_CHINA_CLOUD": "0",
        "ORQEVIA_FAST_MODEL": "fast",
        "ORQEVIA_DEEP_MODEL": "deep",
        "ORQEVIA_EVALUATOR_MODEL": "deep",
        "ORQEVIA_EMBED_MODEL": "embed",
        "FAIL_LISTS": "0",
        "MISSING": "",
        "TIMEOUT_CALL": "",
    }
    env.update(overrides)
    return subprocess.run([SHELL, "-c", STUB + script], env=env, capture_output=True, text=True, timeout=5)


def test_normal():
    p = run()
    assert p.returncode == 0
    assert p.stderr.splitlines() == ["pull fast", "pull deep", "pull embed"]


@pytest.mark.parametrize("flag", ["ORQEVIA_LOCAL_ONLY", "ORQEVIA_INDEPENDENT_AI", "ORQEVIA_CHINA_CLOUD"])
def test_no_pull(flag):
    p = run(**{flag: "1"})
    assert p.returncode == 0
    assert p.stderr.splitlines() == ["show fast", "show deep", "show embed"]


def test_missing_local():
    p = run(ORQEVIA_LOCAL_ONLY="1", MISSING="deep")
    assert p.returncode != 0
    assert p.stderr.splitlines() == ["show fast", "show deep"]


@pytest.mark.parametrize(
    "model, expected",
    [
        ("fast", ["pull fast"]),
        ("deep", ["pull fast", "pull deep"]),
        ("embed", ["pull fast", "pull deep", "pull embed"]),
    ],
)
def test_failed_pull(model, expected):
    p = run(MISSING=model)
    assert p.returncode != 0
    assert p.stderr.splitlines() == expected


def test_readiness_limit():
    p = run(FAIL_LISTS="30")
    assert p.returncode != 0
    assert p.stderr.strip() == "Ollama readiness retry limit reached"


def test_recovers_readiness():
    p = run(FAIL_LISTS="29")
    assert p.returncode == 0
    assert p.stderr.splitlines() == ["pull fast", "pull deep", "pull embed"]


def test_timeout_list():
    p = run(TIMEOUT_CALL="ollama list")
    assert p.returncode != 0
    assert p.stderr.strip() == "Ollama readiness retry limit reached"


def test_timeout_show():
    p = run(ORQEVIA_LOCAL_ONLY="1", TIMEOUT_CALL="ollama show")
    assert p.returncode != 0
    assert not p.stderr


def test_timeout_pull():
    p = run(TIMEOUT_CALL="ollama pull")
    assert p.returncode == 124
    assert not p.stderr


@pytest.mark.parametrize("offline", ["0", "1"])
@pytest.mark.parametrize("roles, expected", [
    ({"ORQEVIA_EMBED_MODEL": "fast"}, ["fast", "deep"]),
    ({"ORQEVIA_DEEP_MODEL": "fast", "ORQEVIA_EVALUATOR_MODEL": "fast", "ORQEVIA_EMBED_MODEL": "fast"}, ["fast"]),
    ({"ORQEVIA_EVALUATOR_MODEL": "judge"}, ["fast", "deep", "judge", "embed"]),
    ({"ORQEVIA_EVALUATOR_MODEL": "fast", "ORQEVIA_EMBED_MODEL": "deep"}, ["fast", "deep"]),
    ({"ORQEVIA_EVALUATOR_MODEL": "judge", "ORQEVIA_EMBED_MODEL": "fast"}, ["fast", "deep", "judge"]),
])
def test_distinct_models_once_in_first_role_order(offline, roles, expected):
    p = run(ORQEVIA_LOCAL_ONLY=offline, **roles)
    verb = "show" if offline == "1" else "pull"
    assert p.returncode == 0
    assert p.stderr.splitlines() == [f"{verb} {model}" for model in expected]


def test_model_initializer_preserves_compose_shell_variable_escaping():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    service = compose.split("\n  model-init:\n", 1)[1].split("\n  integration-gateway:\n", 1)[0]
    raw = service.split("    command:\n      - |\n", 1)[1].split("    depends_on:\n", 1)[0]
    assert "$${ORQEVIA_FAST_MODEL}" in raw
    assert "$${ORQEVIA_LOCAL_ONLY}" in raw
    assert "$$model" in raw
    assert "$$@" in raw
    # Every shell dollar must survive Compose interpolation.
    assert "$" not in raw.replace("$$", "")
