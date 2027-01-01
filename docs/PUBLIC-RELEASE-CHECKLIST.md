# Public portable release acceptance

Scope: the public execution laboratory only, not the private runtime. No release or archive deposit is asserted by this checklist.

1. Select a reviewed immutable source revision after required CI passes. Record Python and build environment.
2. Run the public laboratory tests and portable application tests as described in [portable laboratory](PORTABLE-EXECUTION-LAB.md).
3. Build the ZIP application twice from identical source and packaging environment; compare SHA-256 hashes.
4. Inspect archive member allowlist and verify that credentials, private records, model weights and production settings are absent. Review applicable licenses and attribution.
5. Execute the archive from a clean directory with isolated Python and site packages disabled. Confirm expected batch allocation and tamper rejection. Record actual results and limitations.
6. Independently test on supported target systems before making platform compatibility claims.
7. Before public promotion, test first-time installation and the supported task on a clean supported device without a paid AI account or cloud subscription. Provide plain-language instructions and accessible alternatives; record independent user acceptance, assistance, cost, recovery and device limitations against the [interface standard](INTERFACE-ACCESS-STANDARD.md). If evidence is absent, do not claim broad accessibility.
8. Publish a versioned GitHub release with archive, SHA-256 checksum, source revision, test evidence, license and instructions. Do not label it the full ORQEVIA installer.
9. For research archival, verify author/contributor attribution and deposit the exact qualified version, working paper and reproduction instructions in an authorized archive. Record a DOI only after issuance.

Stop publication on any failed gate. Preserve previous releases and evidence; do not replace artifacts silently.

See [technical working paper](ORQEVIA-TECHNICAL-WHITE-PAPER.md) and [research reproduction](RESEARCH-REPRODUCTION.md).
