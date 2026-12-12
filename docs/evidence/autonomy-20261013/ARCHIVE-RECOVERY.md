# Historical receipt storage

The dated autonomy sweep is stored as `SWEEP-20261013T012324Z.json.gz`. This changes only its checkout representation. The original 14-entry receipt index, observation timestamps, and original hashes remain unchanged.

Recover the original bytes offline (Python 3):

```sh
python -c "import gzip,hashlib,pathlib; p=pathlib.Path('SWEEP-20261013T012324Z.json.gz'); b=gzip.decompress(p.read_bytes()); assert len(b)==1671573 and hashlib.sha256(b).hexdigest()=='5302dea2e7b19498a9df81c1cf99c50dea5aa375432edf9789d40ba844987cdd'; p.with_suffix('').write_bytes(b)"
```

Run from this directory in a disposable copy or remove the restored untracked file before running the repository qualification. The original remains available at [the pinned Git revision](https://github.com/AndrewLamSingapore/orqevia/blob/655c5a89e2a582297c38581157e8df483a75e0e6/docs/evidence/autonomy-20261013/SWEEP-20261013T012324Z.json). Original Git blob: `214cd7123ba37e76c4342acb6adbaec14f669f9b`. Original size: 1,671,573 bytes. The existing test still checks every original byte count and SHA-256, including the restored sweep. Consumers opening the old physical checkout path must first restore the file; this is a candidate storage migration, not transparent path compatibility or a change in historical evidence authority.
