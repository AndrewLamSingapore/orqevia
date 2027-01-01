# Reusable task feedback

One canonical presentation implementation for ORQEVIA and other applications.
`model.mjs` defines state labels, measured progress, output qualification and
explicit recovery actions. `web.mjs`, `react.mjs` and `native.mjs` render that
same model for DOM, React and React Native. Renderers are platform adapters,
not competing task engines. There are no new dependencies in the core or DOM
adapter, no network calls, persistence, scheduler or automatic action retry.

## Use

DOM: `mountFeedback(root).update({state:'running',detail:'Checking files',
progress:{completed:8,total:12}})`. Keep the returned controller, update it in
place and dispose it when unmounting. React/native: import `TaskFeedback` from
`react.mjs` or `native.mjs` and pass the same fields as props. Web consumers
import `feedback.css` once; it uses scoped classes and inherited colours.

States: idle, queued, running, needs_input, completed, partial, failed,
cancelled, offline, unknown. Existing uppercase ORQEVIA terminal states map to
the same states. Unrecognised states remain unknown. Chinese defaults use
`locale:'zh-CN'`; product-specific details remain the caller's responsibility.

Only explicit safe integer completed/total counts produce a measured meter.
Unknown totals use an indeterminate meter; reaching a count never changes task
state. Partial or stale outputs are labelled; success is never inferred from
text, elapsed time or percentage. `preserved:true` requires the owning app to
have actually observed a save. No such claim is inferred on failure.

An action is `{id,label,run,disabled?}`. Only explicit callbacks render controls;
these components never infer permission to replay a request. Existing APIs,
session guards, idempotency, ownership, error sanitisation, result revision
filtering and download checks remain with the owning application. Display only
user-safe error text; do not pass secrets, raw provider responses or stack traces.
Action callbacks own their asynchronous errors and busy state.

## Distribution without divergent copies

Commit the canonical source, then run:

```
python scripts/sync_task_feedback.py /path/to/consumer/vendor/task-feedback
node /path/to/consumer/vendor/task-feedback/verify.mjs
```

Consumer files are generated distribution, not independently maintained code.
`SOURCE.json` records the exact ORQEVIA source revision and SHA-256 of each
file. Never hand-edit generated copies. Update the source, retest, commit,
regenerate and verify consumers. Each consumer's existing tests/build run its
local verifier, with no runtime CDN or dependency on ORQEVIA availability.
The manifest detects drift against its recorded baseline; it is not a signature
or independent proof that the baseline is trusted. Review source pins in PRs.

Qualification is source and fixture based until deployed and observed. ABEX,
physical phones, real cloud services and user acceptance require separate
access and observations. Components do not establish runtime health.
