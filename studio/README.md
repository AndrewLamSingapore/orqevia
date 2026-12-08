# ORQEVIA Studio — independent application candidate

This staged source transfer preserves the Django/PostgreSQL Studio implementation from Authority Engine PR #235 at `73e7cabf2aa6006a50776f6f90edf3ce23052059`, following the original `e94b23c4446b29e4018f1d026f8168604d2a91ac` transfer and coordinated lint/format corrections. SOURCE-ORIGIN.json records the 35 exact upstream Git blobs and source lineage. This is not a second permanent implementation: proposed canonical ownership moves here only after parity, review and coordinated cutover. The existing draft and public portfolio are untouched.

## Build and qualify independently

From the ORQEVIA checkout containing the reviewed compiler revision:

```sh
python studio/verify_source_origin.py
python studio/orqevia_backend/package_canonical.py .
docker build -t orqevia-studio-candidate studio
```

The packager reads the pinned canonical Git objects and checks their blob identities. The container defaults to a Django system check, not a public server. The independent CI workflow builds and tests the Studio image against disposable PostgreSQL on an internal Docker network, using a non-superuser database role, a non-root app process, read-only app filesystem and bounded compute. The preserved portable fixture is included. No Authority Engine checkout, Vercel, Supabase, owner credentials or live intelligence runtime is required. Build-time base images and dependencies still require a full supply-chain lock for production.

## Interactive local Studio

See [Local Studio preview](orqevia_backend/LOCAL-STUDIO-PREVIEW.md). The imported explicit local profile enables the browser workspace, canonical scaffolding and synthetic-only mail for a dedicated loopback PostgreSQL database and ordinary test account. Bind only to 127.0.0.1, and open http://127.0.0.1:8000/preview/ on that host. This profile is for host-local development, not container-to-container networking or public deployment. Do not expose it externally. The standard configuration remains closed.

## Release gates

- Exact-head independent container acceptance and applicable ORQEVIA CI; confirm the transferred source and original test parity.
- Production WSGI/ASGI, trusted HTTPS, real identity verification and recovery, rate limits and session revocation; separate migration and least-privilege runtime database roles.
- Database backup/restore, tenant retention/deletion, quota controls, monitoring, browser assurance and authenticated staging deployment.
- Existing intelligence contract integration through scoped authority, with no transfer of owner credentials or runtime registries; see ORQEVIA #548.
- Coordinated transfer of source ownership and retirement of the original implementation after acceptance. Authority Engine remains discovery/evidence only.

No live data migration, release, new service subscription or host modification is performed by this source candidate.
