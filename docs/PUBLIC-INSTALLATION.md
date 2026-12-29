# ORQEVIA public laboratory installation

The portable execution laboratory is a bounded synthetic example, not the private runtime. Python 3.12 with SQLite and zlib is required. Automated qualification passed on GitHub-hosted Windows, Linux and macOS: https://github.com/AndrewLamSingapore/orqevia/actions/runs/52112124751

## Distribution status

Consult https://github.com/AndrewLamSingapore/orqevia/releases for published releases. Draft releases and CI artifacts are not public distribution. Do not assume a version exists until its release page and assets are publicly accessible.

## Quick Install, Quick Launch and Quick Apply

The next portable candidate adds an extract-and-run ZIP containing the same
Python laboratory, Windows and macOS/Linux launchers, instructions and the
inner application checksum. It is not a native installer. Python 3.12+ is a
prerequisite, and the ZIP is available publicly only once a reviewed release
includes it. Do not confuse a CI artifact with a published release.

1. Download the reviewed `orqevia-quickstart.zip` and verify its SHA-256 from
   the same release before extracting. Read `START-HERE.txt`.
2. Open `Start ORQEVIA.cmd` on Windows or `Start ORQEVIA.command` on macOS.
   On Linux, run `sh "Start ORQEVIA.command"`. If the OS blocks a script,
   respect its security policy; use the explicit Python command below.
3. The launcher starts the actual laboratory on a free loopback-only port.
   If the browser does not open, open the printed URL. Keep the terminal open.
4. Change the two numbers in the sample batch-planning objective, select
   Apply and verify, and save the evidence JSON. Unsupported goals are
   rejected without execution. Receipts remain unsigned PARTIAL.
5. Press Ctrl+C to stop; delete the extracted folder to remove the lab.
   Saved evidence stays under your control.

From the reviewed candidate archive, without a launcher:

    python -I -S orqevia-execution.pyz --quick-launch
    python -I -S orqevia-execution.pyz --objective "Plan batches for 937 units with 73 units per batch."

Use `--quick-launch --no-browser` for a headless local session. The second
command calculates 13 batches and 12 unused units; it is not a general-purpose
natural-language agent. Private runtime installation, model dispatch, and
independent user/device acceptance are separate release gates.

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
