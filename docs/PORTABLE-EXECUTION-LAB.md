# Independent portable execution laboratory / 独立执行实验室

The owning public execution laboratory and evidence SDK can be packaged together
as a reproducible Python ZIP application. This is a narrowly scoped demonstration,
not the private ORQEVIA runtime or its 21-agent workspace.

```sh
python -m scripts.build_portable_execution --output release/orqevia-execution.pyz
python -I -S release/orqevia-execution.pyz --quantity 800 --units 70
python -m unittest discover -s tests -p 'test_portable_execution.py' -v
```

Use a trusted Python 3.12+ installation with standard-library SQLite and zlib.
Copy the archive to a separate directory or machine and retain the independently
trusted SHA-256 receipt. No pip, Node, Vercel, credentials, model or network
is needed for the command-line computation. The original optional loopback
browser interface is also packaged; do not expose it to a network.

The [published portable v0.2.0 prerelease](https://github.com/AndrewLamSingapore/orqevia/releases/tag/portable-v0.2.0) includes the extract-and-run
ZIP. [Release qualification](https://github.com/AndrewLamSingapore/orqevia/actions/runs/52415476117) passed on Windows, macOS and Linux. To
reproduce the ZIP from the reviewed release tag:

```sh
python -m scripts.build_portable_execution --output release/orqevia-execution.pyz --quickstart-output release/orqevia-quickstart.zip
```

See [public installation](PUBLIC-INSTALLATION.md) for the launchers, guided
objective and actual evidence download. The bundle adds no runtime dependency
or second execution engine. Its test launches the packaged code from an
extracted folder with spaces and Unicode, checks the actual platform launcher,
and verifies the loopback result, unsupported-objective denial and exact
downloaded evidence. Browser assurance additionally exercises the downloaded
receipt using the existing browser suite.

The archive contains an allowlist of the actual SDK and demonstration source
files. The four exact package inputs use LF checkout attributes; the
qualification matrix compares each input to its Git blob before building.
Windows line-ending conversion may otherwise change the archive hash even
when behavior is identical. The calculation, temporary SQLite ledger, action envelope and validator
are unchanged; no mock receipts replace the SDK. Verification checks the
archive contents and exercises the real application with isolated Python and
site-packages disabled. Receipt identifiers and times vary by execution.
Archive reproducibility refers to the bytes generated from identical source
and packaging environment, not to identical receipt IDs.

The demo returns a calculated batch count, a receipt, an intact chain verdict
and a rejected deliberately modified receipt. Receipts remain unsigned and
verification remains PARTIAL. No identity, external fact, production permission,
actual physical execution or full offline runtime certification is established.
The package excludes model weights, production settings, provider adapters,
credentials, private records, databases and operational orchestration. Python
installation and machine-level network isolation require separate verification.
The portable qualification workflow exercises a copy of the archive from a clean
working directory on hosted Linux, Windows and macOS and retains the build
receipt and example output. These automated results qualify the tested archive,
not a physical device or the private ORQEVIA runtime.

中文：该文件仅包含公开的本地执行实验与原始证据 SDK。无需云端模型或
第三方依赖即可运行合成批次计算。临时 SQLite 记录、摘要校验及篡改检测
保留原始实现；凭据未签名，验证状态为 PARTIAL，不能证明真实操作、身份
或生产授权。实际设备安装与完整系统离线验收仍需单独验证。
