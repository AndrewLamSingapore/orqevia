"""Independent verifier for ORQEVIA candidate contracts and portable PWA tests."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.orqevia_response_contract import validate_user_facing_answer


def canonical_branding(pwa: Path) -> bool:
    """Require a single byte-verified vector and its exact install derivatives."""
    expected = {
        "/pwa/icons/orqevia-command-v3-192.png": ("192x192", "any"),
        "/pwa/icons/orqevia-command-v3-512.png": ("512x512", "any"),
        "/pwa/icons/orqevia-command-v3-maskable-512.png": ("512x512", "maskable"),
    }
    hashes = {
        "orqevia-mark.svg": "751f0edc0513c596f860301f710a2383e62847b260d7f35d238c33f8b0efef8e",
        "orqevia-command-v3-192.png": "14455111c109483d3b35ed921a1e2a5f71dea409bf24f5a1818c9b97eba5a259",
        "orqevia-command-v3-512.png": "19468b85f020410d52c2b36e0f56f8d32158f66bf839dc15d0751804bec518ac",
        "orqevia-command-v3-maskable-512.png": "ce261b7ae414e86700c5c6ef8e2a4c7d59089c6223436167db959c6a1abba7dd",
        "orqevia-command-v3-apple-touch.png": "0793a39c6ac842f70d3eacd352203d5b83cebf786430edc6b69ea4b41837884f",
        "orqevia-command-v3-favicon-16.png": "de747a4e40db5062124df41d8da2b38543e96b177cba1970a75dcb53ed6fea6a",
        "orqevia-command-v3-favicon-32.png": "6f72d1cbe3c61f961d0980f2e9e47afc148f22231ba417a2c2041ce2697baac4",
        "orqevia-command-v3-favicon-48.png": "47ba0f2cca53e0f299ba6d1aca6ab0dd131c2fbfcef399f53c2ff92c23f3da44",
    }
    try:
        manifest = json.loads((pwa / "manifest.webmanifest").read_text(encoding="utf-8"))
        icons = manifest["icons"]
        identity = {icon["src"]: (icon["sizes"], icon["purpose"]) for icon in icons}
        html = (pwa / "index.html").read_text(encoding="utf-8")
        hero = re.search(r'<div class="command-banner">(.*?)</div>', html, re.S)
        return (
            manifest["name"] == manifest["short_name"] == "ORQEVIA"
            and len(icons) == len(expected)
            and identity == expected
            and {path.name for path in (pwa / "icons").iterdir()} == set(hashes)
            and all(hashlib.sha256((pwa / "icons" / name).read_bytes()).hexdigest() == digest for name, digest in hashes.items())
            and '<img src="/pwa/icons/orqevia-mark.svg" width="36" height="36" alt="">' in html
            and 'href="/pwa/icons/orqevia-mark.svg" type="image/svg+xml"' in html
            and 'href="/pwa/icons/orqevia-command-v3-apple-touch.png"' in html
            and all(f'href="/pwa/icons/orqevia-command-v3-favicon-{size}.png"' in html for size in (16, 32, 48))
            and not any(old in html for old in ("orqevia-command-v1-", "orqevia-command-v2-", "orqevia-official-v1-"))
            and hero is not None
            and 'src="/pwa/icons/orqevia-mark.svg" width="132" height="132" alt="ORQEVIA logo"' in hero.group(1)
            and "srcset=" not in hero.group(1)
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def verify() -> dict[str, object]:
    node = subprocess.run(
        [
            "node",
            "--test",
            "clients/pwa/tests.mjs",
            "clients/pwa/followup-tests.mjs",
            "clients/pwa/revision-tests.mjs",
            "clients/pwa/candidate-tests.mjs",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    pwa = ROOT / "clients" / "pwa"
    checks = {
        "portable_pwa_suite": node.returncode == 0 and "fail 0" in node.stdout,
        "orqevia_chinese_valid": validate_user_facing_answer("你叫什么名字？", "我是 ORQEVIA，很高兴为你服务。") == [],
        "model_identity_rejected": "product_identity_overridden"
        in validate_user_facing_answer("你叫什么名字？", "I am a large language model."),
        "read_aloud_uses_governed_result": "voice.speak(spokenText(currentTask))"
        in (pwa / "app.mjs").read_text(encoding="utf-8"),
        "authoritative_session_refresh": "setInterval(" in (pwa / "app.mjs").read_text(encoding="utf-8")
        and "verifiedAt" in (pwa / "core.mjs").read_text(encoding="utf-8"),
        "deterministic_startup_recovery": (pwa / "recovery.js").is_file()
        and "startup-recovery" in (pwa / "index.html").read_text(encoding="utf-8"),
        "canonical_branding": canonical_branding(pwa),
    }
    return {
        "verifier": "orqevia-candidate-v1",
        "checks": checks,
        "passed": sum(checks.values()),
        "total": len(checks),
        "production_touched": False,
        "physical_phone_tested": False,
        "node_output_tail": node.stdout.splitlines()[-6:],
    }


if __name__ == "__main__":
    result = verify()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if result["passed"] == result["total"] else 1)
