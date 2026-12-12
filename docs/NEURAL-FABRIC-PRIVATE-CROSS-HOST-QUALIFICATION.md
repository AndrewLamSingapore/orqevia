# Private two-host Neural Fabric qualification (research only)

This candidate does not deploy a service. It provides a bounded, operator-run
synthetic mTLS exchange between two independently provisioned machines, for
example ABEX (receiver) and DELL (sender). Neither host's availability, physical
identity, credentials, clock, LAN or firewall is established by GitHub CI.
Do not use a public endpoint, wildcard bind, router forwarding, shared CA
private key, production keys, production data, or an unattended runner.

## Preconditions

- Operator independently confirms two distinct machines on an authorized private
  LAN, synchronized UTC clocks, and explicitly permits only the sender's private
  IPv4 address to reach the selected nonprivileged receiver port. No broad
  firewall changes. Stop if either endpoint is unreachable.
- On both machines prepare a local workspace with this candidate in
  `orqevia/`, a clean ORQEVIA checkout at
  `2e39db932b12b2788c18a00b2656e77aee5cd831` in `auth-source/`, and
  a clean the-portal checkout at
  `e710100f57f2f316e7960772d3f5215a9f4b6845` in `peer-the-portal/`.
  Review source before execution. Python 3.12 and Git are required.
- Use a disposable, short-lived test CA trusted only by these two processes.
  Receiver directory contains `ca.crt`, `server.crt`, `server.key`;
  server certificate must have the receiver IPv4 address as IP SAN and serverAuth.
  Sender directory contains `ca.crt`, `client.crt`, `client.key`;
  client certificate must have exactly URI SAN
  `urn:orqevia:peer:the-portal` and clientAuth. Do not copy either peer's
  private certificate key to the other. Each directory has its own copy of the
  same independently provisioned 32-byte random disposable directional.key.
  Keep all private material, database, packet and configuration outside Git.
- On both hosts provision identical config JSON with the actual server_ip and
  client_ip (distinct RFC1918 unicast IPv4), port (1024–65535), a fresh
  session, grant_id, and expires_at (Unix seconds, no more than ten minutes from
  now). No real addresses or secrets are supplied by this repository.
- Use fresh paths for disposable SQLite and packet files. Never point the
  harness at existing application databases.

## Execution

Use the same command structure on each machine, replacing placeholders with
locally verified paths; all five path arguments are required, although unused
paths in a particular role need not exist.

```text
python -B orqevia/research/neural_fabric_private_cross_host.py MODE --root WORKSPACE --config CONFIG --credentials LOCAL_CREDENTIAL_DIR --store TEST_DB --packet TEST_PACKET
```

1. Receiver: run mode `init` once to create the disposable replay store.
2. Receiver: run mode `serve`; wait for ready=true.
3. Sender: run mode `probe`. It sends wrong-key, altered, valid and duplicate
   messages over separately authenticated connections. Both processes must
   report exactly AUTH_REJECTED, AUTH_REJECTED, ADMITTED, REPLAY and exit.
   The client additionally verifies all eight synthetic decisions.
4. Immediately restart receiver with `serve-replay`, keeping the same database,
   key, session and grant. Sender runs `replay` with the exact saved packet.
   Both must report REPLAY. Complete before the original packet's 60-second
   expiry; an expired packet is not evidence of durable replay rejection.
   If the port is unavailable after closing the first listener, use another
   explicitly approved private port in both configs; do not loosen the firewall.
5. Collect both receipts, separately recorded host identity/checkout provenance,
   clock synchronization and firewall evidence. Report the actual result,
   including errors and timing. The script itself cannot attest physical host
   independence. Remove the temporary firewall permission and securely dispose
   of disposable keys, packets, certificates and database after recording
   redacted evidence.

The receiver has a bounded lifetime, source-address allowlist, strict client SAN,
mTLS, bounded frames and a synthetic-only application grant. The client checks
the actual receiver IP SAN through standard certificate verification. No external
actions, models, production data or database migration are performed.
The harness tests one pinned logical direction and one synthetic payload; it
does not qualify a bidirectional/full-mesh deployment, distributed CRL, network
failure recovery, production key management, or general semantic intelligence.
Prior loopback CRL evidence is separate. A successful local or hosted test is
not evidence of two independent physical machines.
