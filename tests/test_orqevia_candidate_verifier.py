import importlib.util
from pathlib import Path
import shutil


def verifier():
    path = Path(__file__).resolve().parents[1] / "scripts" / "verify_orqevia_candidate.py"
    spec = importlib.util.spec_from_file_location("verify_orqevia_candidate", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_independent_orqevia_candidate_verifier():
    module = verifier()
    result = module.verify()
    assert result["passed"] == result["total"] == 7
    assert result["production_touched"] is False
    assert result["physical_phone_tested"] is False


def test_brand_verifier_rejects_wrong_identity_and_replaced_logo_bytes(tmp_path):
    module = verifier()
    source = Path(__file__).resolve().parents[1] / "clients" / "pwa"
    shutil.copytree(source / "icons", tmp_path / "icons")
    for name in ("manifest.webmanifest", "index.html"):
        shutil.copyfile(source / name, tmp_path / name)
    assert module.canonical_branding(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    for invalid in (
        html.replace('src="/pwa/icons/orqevia-mark.svg" width="132"', 'src="/pwa/icons/orqevia-command-v3-192.png" width="132"'),
        html.replace('src="/pwa/icons/orqevia-mark.svg" width="36"', 'src="/pwa/icons/orqevia-command-v3-192.png" width="36"'),
        html.replace('href="/pwa/icons/orqevia-command-v3-apple-touch.png"', 'href="/pwa/icons/orqevia-command-v3-512.png"'),
    ):
        (tmp_path / "index.html").write_text(invalid, encoding="utf-8")
        assert not module.canonical_branding(tmp_path)
    (tmp_path / "index.html").write_text(html, encoding="utf-8")
    assert module.canonical_branding(tmp_path)
    # Every frozen asset must fail independently if its bytes change.
    for asset in sorted((tmp_path / "icons").iterdir()):
        original = asset.read_bytes()
        asset.write_bytes(original + b"tampered")
        assert not module.canonical_branding(tmp_path), asset.name
        asset.write_bytes(original)
    retired = tmp_path / "icons" / "orqevia-official-v1-master.png"
    retired.write_bytes(b"retired")
    assert not module.canonical_branding(tmp_path)
    retired.unlink()
    assert module.canonical_branding(tmp_path)
