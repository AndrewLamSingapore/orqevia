# ORQEVIA public laboratory installation

The portable execution laboratory is a bounded synthetic example, not the private runtime. Python 3.12 with SQLite and zlib is required. Automated qualification passed on GitHub-hosted Windows, Linux and macOS: https://github.com/AndrewLamSingapore/orqevia/actions/runs/52112124751

## Distribution status

Consult https://github.com/AndrewLamSingapore/orqevia/releases for published releases. Draft releases and CI artifacts are not public distribution. Do not assume a version exists until its release page and assets are publicly accessible.

## Portable archive

After a qualified release is published, download its archive and SHA256SUMS from the same release. Compare the checksum before execution.

Windows PowerShell:

    Get-FileHash .\orqevia-execution.pyz -Algorithm SHA256
    py -3.12 -I -S .\orqevia-execution.pyz --quantity 800 --units 70

Linux:

    sha256sum orqevia-execution.pyz
    python3.12 -I -S orqevia-execution.pyz --quantity 800 --units 70

macOS:

    shasum -a 256 orqevia-execution.pyz
    python3.12 -I -S orqevia-execution.pyz --quantity 800 --units 70

Expected result: 12 batches, 40 unused units, valid receipt and ledger, invalid modified receipt. Evidence is unsigned and PARTIAL; it does not prove trusted identity or production authority. Checksums detect accidental changes but do not independently authenticate a publisher.

## Source alternative

From a reviewed repository revision, run:

    python -m scripts.build_portable_execution --output release/orqevia-execution.pyz
    python -I -S release/orqevia-execution.pyz --quantity 800 --units 70

No administrator rights, external model account or private credentials are needed. Do not run unknown installers or bypass operating system security warnings.

## Other channels

Hugging Face organization: https://huggingface.co/Orqevia-1 (profile, not a verified hosted demo).
Python package installation will be documented as available only after a verified PyPI publication. No one-click native installer is currently asserted.

Canonical project: https://authority-engine-app.vercel.app/orqevia
