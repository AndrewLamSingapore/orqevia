"""Repository JSON must remain unambiguous and usable by finite-number consumers."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from scripts import validate_canonical

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"key":1,"key":2}',
        b'{"nested":{"key":1,"k\\u0065y":2}}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b'{"value":-Infinity}',
        b'{"value":1e9999}',
        b'{"value":-1e9999}',
        b'{"value":}',
        b'{"value":"\xff"}',
    ],
)
def test_rejects_ambiguous_or_unusable_json(raw):
    with pytest.raises((ValueError, UnicodeError)):
        validate_canonical.validate_json(raw)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"value":1.25}',
        b'[null,true,false,0,"text"]',
        b'\xef\xbb\xbf{"preserved":"BOM"}',
        '{"unicode":"中文"}'.encode(),
    ],
)
def test_accepts_existing_json_encodings_and_root_types(raw):
    assert validate_canonical.validate_json(raw) == json.loads(raw)


def test_collects_paths_without_disclosing_values_or_modifying_files(tmp_path, monkeypatch):
    manifest = json.loads((ROOT / "system.manifest.json").read_text())
    required = {
        "system.manifest.json",
        manifest["configuration_schemas"]["registry"],
        *(item["path"] for item in manifest["components"].values()),
    }
    for name in required:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    bad = {
        (
            "duplicate\nname.json" if os.name != "nt" else "duplicate name.json"
        ): b'{"private-value":1,"private-value":2}',
        "manifest.webmanifest": b'{"value":Infinity}',
        "overflow.JSON": b'{"value":1e9999}',
        "syntax.json": b'{"private-value":}',
        "deep.json": b"[]",
    }
    for name, raw in bad.items():
        (tmp_path / name).write_bytes(raw)
    parse = validate_canonical.validate_json

    def decode(raw):
        if raw == b"[]":
            raise RecursionError("private decoder detail")
        return parse(raw)

    monkeypatch.setattr(validate_canonical, "validate_json", decode)
    monkeypatch.setattr(validate_canonical, "ROOT", tmp_path)
    with pytest.raises(AssertionError) as error:
        validate_canonical.validate()
    assert error.value.args == ({"invalid_json_paths": sorted(bad)},)
    assert "private-value" not in str(error.value)
    assert all((tmp_path / name).read_bytes() == raw for name, raw in bad.items())
    for name in bad:
        (tmp_path / name).unlink()
    (tmp_path / "valid.webmanifest").write_bytes(b'{"name":"application"}')
    assert validate_canonical.validate()["json_files_checked"] == len(required) + 1
