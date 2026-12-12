# Technical assessment and independent reproduction

Prepared 2026-12-09. AI-assisted source inspection; no fresh execution or independent interview certified.

## Technical description and architecture
Governed AI orchestration with FastAPI compatibility shell and separate direct execution policy. [production_entry.py](app/production_entry.py) defines `local_request` and `local_authorization`: transport peer, Host and Origin checks precede local bearer access in default closed mode. See [current source architecture](ORQEVIA-CURRENT-STATE.md) and [runtime declaration](config/runtime-architecture.json).

## Reproduction
Clone the public repository into a disposable checkout, record commit, OS, Python and exact dependencies, follow the owning README's setup and verification procedure, then run:
```sh
python -m py_compile app/production_entry.py
```
Syntax is not execution evidence. With dependencies installed and default closed access, use isolated request fixtures: loopback same-origin should pass; non-loopback peer and cross-origin unsafe method should reject with 403; absent spine token for a valid local request should return 503. Add a regression test using fake credentials only. Do not enable open access or connect to the owner's host.

## Technical interview
1. Why trust transport peer rather than forwarded headers?
2. Distinguish capability selection from execution authority.
3. Trace the compatibility shell into direct execution and explain which layer owns policy.
4. Distinguish synthetic receipt, bounded model evaluation and independent cloud execution.

Require a live source walkthrough and isolated test modification. Score each answer 0 unsupported, 1 partial, 2 accurate and evidenced; separately record live exercise pass/fail/not attempted.

## Evidence boundary
Private host operation, production credentials and independent cloud execution remain outside this exercise. Open-access configuration changes the boundary. [CI history](https://github.com/AndrewLamSingapore/orqevia/actions) must be tied to tested revision. Reviewer record: reviewer/independence, commit/environment, commands and actual results, artifacts, discrepancies, interview score and candidate's personal versus AI-assisted contribution: all not yet assessed.
