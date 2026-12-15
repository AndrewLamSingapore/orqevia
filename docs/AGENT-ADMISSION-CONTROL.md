# Owner-controlled agent queue admission

This is a source candidate for a scoped defensive hold, not a full process
quarantine or ARTEX resistance claim. Use only from the authorized backend
environment after qualification and staged deployment.

The existing compute database stores an explicit per-agent hold and generation.
A held agent's queued or reserved jobs cannot transition to running through the
normal or direct queue claim; eligible peers remain available. A database
trigger provides an additional transition check. Running requests are allowed
to settle using existing evidence and accounting controls. Job records,
notebooks and history are preserved. No automatic release exists.

Use the owner-local CLI with the actual configured queue database:

```text
python -m scripts.agent_admission status a17
python -m scripts.agent_admission hold a17 --expected-generation 0 --reason "Owner-approved incident containment"
```

Inspect status again before an explicitly authorized release, supplying the
current generation. Do not run the example against production merely to test
it. Use synthetic staging tests first. A hold is not a credential revocation,
does not terminate in-flight work, and does not gate every non-queue operation.
Owner recovery and existing global pause remain separate.
