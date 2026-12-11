"""Read-only aggregate reconciliation audit of disposable portfolio DB snapshots.

Never run against live files. No IDs, paths, payloads or credentials in output.
No repair or replay. A bounded audit is incomplete if either scan exceeds its cap.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import uuid
from collections import Counter
from contextlib import closing
from pathlib import Path


PROJECTORS = (
    "governed_memory_candidate",
    "semantic_graph",
    "bounded_cognitive_review",
    "evaluation_record",
)


def open_snapshot(path):
    target = Path(path).resolve(strict=True)
    if not target.is_file():
        raise ValueError("snapshot must be a regular file")
    db = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def audit(events_path, memory_path, *, cap=10000):
    if type(cap) is not int or not 1 <= cap <= 100000:
        raise ValueError("invalid audit cap")
    if Path(events_path).resolve() == Path(memory_path).resolve():
        raise ValueError("separate event and memory snapshots required")
    with closing(open_snapshot(events_path)) as events, closing(open_snapshot(memory_path)) as memory:
        events.execute("BEGIN")
        memory.execute("BEGIN")
        rows = events.execute(
            "SELECT event_id,source,event_type,evidence_level,provenance_json,payload_json "
            "FROM portfolio_events ORDER BY event_id LIMIT ?",
            (cap + 1,),
        ).fetchall()
        episodes = memory.execute(
            "SELECT episode_id,source,event_type,content_json FROM episodic_memory "
            "WHERE source LIKE 'portfolio:%' ORDER BY episode_id LIMIT ?",
            (cap + 1,),
        ).fetchall()
        if len(rows) > cap or len(episodes) > cap:
            return {"complete": False, "reason": "scan_cap_exceeded", "cap": cap}
        marked = events.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='portfolio_recovery_v1'"
        ).fetchone()
        by_event = {}
        malformed = 0
        for row in episodes:
            try:
                value = json.loads(row["content_json"])
                event_id = value["event_id"]
                if not isinstance(event_id, str):
                    raise ValueError("invalid event identity")
            except (ValueError, TypeError, KeyError):
                malformed += 1
                continue
            by_event.setdefault(event_id, []).append((row, value))
        counts = Counter()
        for row in rows:
            event_id = row["event_id"]
            successes = {
                p[0]
                for p in events.execute(
                    "SELECT projector FROM event_projections WHERE event_id=? AND status='projected'",
                    (event_id,),
                )
            }
            if set(PROJECTORS) <= successes:
                counts["complete_projections"] += 1
                continue
            if (
                marked
                and events.execute("SELECT 1 FROM portfolio_recovery_v1 WHERE event_id=?", (event_id,)).fetchone()
            ):
                counts["marked_incomplete"] += 1
                continue
            counts["historical_incomplete"] += 1
            try:
                expected = {
                    "event_id": event_id,
                    "payload": json.loads(row["payload_json"]),
                    "provenance": json.loads(row["provenance_json"]),
                    "evidence_level": row["evidence_level"],
                }
            except (ValueError, TypeError):
                counts["historical_invalid_event"] += 1
                continue
            candidates = by_event.get(event_id, [])
            if not candidates:
                counts["historical_no_located_episode"] += 1
                continue
            if len(candidates) != 1:
                counts["historical_ambiguous_multiple_episodes"] += 1
                continue
            episode, value = candidates[0]
            if (
                value != expected
                or episode["source"] != "portfolio:" + row["source"]
                or episode["event_type"] != "portfolio." + row["event_type"]
            ):
                counts["historical_conflicting_episode"] += 1
                continue
            stable_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"orqevia:portfolio-episode:v1:{event_id}"))
            kind = "deterministic" if episode["episode_id"] == stable_id else "legacy"
            counts[f"historical_single_matching_{kind}_episode"] += 1
        return {
            "complete": True,
            "event_rows": len(rows),
            "portfolio_episode_rows": len(episodes),
            "malformed_episode_rows": malformed,
            "counts": dict(sorted(counts.items())),
            "authority": "read_only_snapshot_audit_not_repair_authorization",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events-snapshot", required=True)
    parser.add_argument("--memory-snapshot", required=True)
    parser.add_argument("--cap", type=int, default=10000)
    args = parser.parse_args()
    try:
        result = audit(args.events_snapshot, args.memory_snapshot, cap=args.cap)
    except (OSError, sqlite3.Error, ValueError):
        print(json.dumps({"complete": False, "reason": "snapshot_unavailable_or_invalid"}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
