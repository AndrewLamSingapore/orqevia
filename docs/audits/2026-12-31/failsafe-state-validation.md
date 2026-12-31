# FAILSAFE stored-state and recovery-result validation

Baseline: merged PR #1141, `16502b94272c4b84873f85b4be52f98ae6c4c9a7`.

Follow-up inspection reproduced 11 failures in new regression cases: non-boolean recovery results were interpreted by truthiness, corrupt persisted generation counters were accepted, and an exhausted signed SQLite counter raised an uncontrolled overflow. Existing authorization and recovery-generation checks remain in force.

A single validated-snapshot helper now checks persisted state and generation in both reads and transitions. Recovery requires an actual boolean result. Counter exhaustion fails with FailsafeError before any state/event mutation. The maximum signed SQLite generation remains readable; attempts to advance it fail without clearing containment. No schema migration, credentials, deployment or host mutation is introduced.

Focused validation: 79 passed across FAILSAFE, Stable Spine, Action Harness and source-boundary tests. The same new FAILSAFE cases failed in 11 places before remediation. Application lint passes. The existing canonical runner includes this suite; exact-head CI is required before merging.

AWS sign-in and cloud deployment remain paused at the Owner's request until resumption. A sign-in reminder is scheduled for the morning of 1 March 2027, Singapore time. ABEX remains excluded. This is a bounded source correction, not a claim that all possible weaknesses have been eliminated.
