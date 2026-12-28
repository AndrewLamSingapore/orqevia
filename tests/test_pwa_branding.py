import hashlib
import json
from pathlib import Path
import re
import struct
from xml.etree import ElementTree


ROOT = Path(__file__).parents[1]
PWA = ROOT / "clients" / "pwa"
# One vector source, with size-specific install derivatives pinned independently.
EXPECTED = {
    "orqevia-command-v3-192.png": (192, 192, "14455111c109483d3b35ed921a1e2a5f71dea409bf24f5a1818c9b97eba5a259"),
    "orqevia-command-v3-512.png": (512, 512, "19468b85f020410d52c2b36e0f56f8d32158f66bf839dc15d0751804bec518ac"),
    "orqevia-command-v3-maskable-512.png": (512, 512, "ce261b7ae414e86700c5c6ef8e2a4c7d59089c6223436167db959c6a1abba7dd"),
    "orqevia-command-v3-apple-touch.png": (180, 180, "0793a39c6ac842f70d3eacd352203d5b83cebf786430edc6b69ea4b41837884f"),
    "orqevia-command-v3-favicon-16.png": (16, 16, "de747a4e40db5062124df41d8da2b38543e96b177cba1970a75dcb53ed6fea6a"),
    "orqevia-command-v3-favicon-32.png": (32, 32, "6f72d1cbe3c61f961d0980f2e9e47afc148f22231ba417a2c2041ce2697baac4"),
    "orqevia-command-v3-favicon-48.png": (48, 48, "47ba0f2cca53e0f299ba6d1aca6ab0dd131c2fbfcef399f53c2ff92c23f3da44"),
}
CANONICAL_MARK = ("orqevia-mark.svg", "751f0edc0513c596f860301f710a2383e62847b260d7f35d238c33f8b0efef8e")
LEGACY_J_SHA256 = "06e6b61d8fc70b7c11b7d24e34eae6e75e0809a98a5f4bf3d7b5fc4740693aa5"


def dimensions(raw):
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", raw[16:24])


def test_manifest_and_apple_install_use_one_versioned_canonical_brand():
    manifest = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "ORQEVIA" and manifest["short_name"] == "ORQEVIA"
    sources = {Path(icon["src"]).name for icon in manifest["icons"]}
    assert sources == {
        "orqevia-command-v3-192.png",
        "orqevia-command-v3-512.png",
        "orqevia-command-v3-maskable-512.png",
    }
    assert len(manifest["icons"]) == len(sources)
    purposes = {Path(icon["src"]).name: icon["purpose"] for icon in manifest["icons"]}
    assert purposes["orqevia-command-v3-maskable-512.png"] == "maskable"
    html = (PWA / "index.html").read_text(encoding="utf-8")
    match = re.search(r'<link rel="apple-touch-icon" sizes="180x180" href="/pwa/icons/([^"]+)">', html)
    assert match and match.group(1) == "orqevia-command-v3-apple-touch.png"
    assert 'href="/pwa/icons/orqevia-mark.svg" type="image/svg+xml"' in html
    assert 'src="/pwa/icons/orqevia-mark.svg"' in html
    assert "orqevia-command-v1-" not in html
    assert "member" not in " ".join(sources).lower() + match.group(1).lower()


def test_canonical_brand_assets_have_frozen_dimensions_and_hashes():
    for name, (width, height, digest) in EXPECTED.items():
        raw = (PWA / "icons" / name).read_bytes()
        assert dimensions(raw) == (width, height)
        assert hashlib.sha256(raw).hexdigest() == digest
    logo_name, digest = CANONICAL_MARK
    raw = (PWA / "icons" / logo_name).read_bytes()
    assert ElementTree.fromstring(raw).attrib["viewBox"] == "0 0 100 100"
    assert hashlib.sha256(raw).hexdigest() == digest


def test_canonical_vector_is_prominent_and_shared_with_navigation():
    raw = (PWA / "icons" / CANONICAL_MARK[0]).read_bytes()
    assert raw == (ROOT / "docs" / "identity-candidate.svg").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == CANONICAL_MARK[1]
    html = (PWA / "index.html").read_text(encoding="utf-8")
    hero = re.search(r'<div class="command-banner">(.*?)</div>', html).group(1)
    image = re.search(r'<img\b([^>]+)>', hero)
    assert image and 'src="/pwa/icons/orqevia-mark.svg"' in image.group(1)
    assert 'width="132"' in image.group(1) and 'height="132"' in image.group(1)
    assert 'alt="ORQEVIA logo"' in image.group(1)
    assert "srcset=" not in image.group(1)
    heading = re.search(r"<h1\b[^>]*>Command Center</h1>", hero)
    assert heading and image.start() < heading.start()
    css = (PWA / "style.css").read_text(encoding="utf-8-sig")
    image_rule = re.search(r"\.command-banner img\s*\{([^}]+)\}", css).group(1)
    assert "object-fit: contain" in image_rule and "aspect-ratio: 1" in image_rule
    assert '<img src="/pwa/icons/orqevia-mark.svg" width="36" height="36" alt="">' in html
    assert not (ROOT / "app/orqevia/static/assets/orqevia/generated-original.png").exists()


def test_legacy_jarvis_glyph_and_file_names_are_absent():
    icons = PWA / "icons"
    names = {path.name for path in icons.iterdir()}
    assert not any(name.startswith("jarvis") for name in names)
    assert not any(name.startswith(("orqevia-command-v1", "orqevia-command-v2", "orqevia-official-v1")) for name in names)
    assert names == set(EXPECTED) | {CANONICAL_MARK[0]}
    assert "favicon.ico" not in names
    assert not (PWA / "make-icons.mjs").exists()
    for legacy in (
        "orqevia-official-v1-512.png",
        "orqevia-official-v1-apple-touch.png",
        "orqevia-official-v1-favicon-16.png",
        "orqevia-official-v1-favicon-32.png",
        "orqevia-official-v1-favicon-48.png",
        "icon-192.png",
        "icon-512.png",
        "apple-touch-icon.png",
    ):
        assert legacy not in names
    # The historical JARVIS "J" bytes must not reappear under any name.
    for path in icons.glob("*.png"):
        assert hashlib.sha256(path.read_bytes()).hexdigest() != LEGACY_J_SHA256, path.name


def test_service_worker_caches_only_the_versioned_canonical_install_assets():
    source = (PWA / "sw.js").read_text(encoding="utf-8")
    match = re.search(r"const SHELL=(\[[^;]+\]);", source)
    assert match
    assets = json.loads(match.group(1).replace("'", '"'))
    cached_icons = {asset for asset in assets if asset.startswith("/pwa/icons/")}
    expected_icons = {f"/pwa/icons/{name}" for name in EXPECTED} | {
        f"/pwa/icons/{CANONICAL_MARK[0]}"
    }
    assert cached_icons == expected_icons
    assert len(assets) == len(set(assets))


def test_canonical_positioning_is_consistent():
    positioning = "Human Capability Accelerator"
    mission = (ROOT / "docs" / "STRATEGIC-MISSION.md").read_text(encoding="utf-8")
    assert mission.startswith(f"# ORQEVIA — {positioning}\n")
    assert "**Maximise human benefit. Minimise human cost.**" in mission
    product = json.loads((ROOT / "system.manifest.json").read_text(encoding="utf-8"))
    public = json.loads((ROOT / "governance" / "public-experience.json").read_text(encoding="utf-8"))
    assert product["product_positioning"] == public["positioning"] == positioning
    assert public["positioning_zh_CN"] == "人类能力加速器"
    manifest = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert positioning in manifest["description"]
    html = (PWA / "index.html").read_text(encoding="utf-8")
    for attribute in ('property="og:title"', 'name="twitter:title"'):
        assert f'{attribute} content="ORQEVIA — {positioning}"' in html
    for readme in ('README.md', 'README.zh-CN.md'):
        assert 'docs/STRATEGIC-MISSION.md#the-greater-vision)' in (ROOT / readme).read_text(encoding="utf-8")
