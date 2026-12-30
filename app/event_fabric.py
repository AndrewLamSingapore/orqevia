"""Durable, idempotent portfolio inbox plus governed ORQEVIA projectors."""
from __future__ import annotations
import json, os, sqlite3, uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from .generated.portfolio_contracts import assert_contract
from .memory import MemoryStore

SALIENCE={"E0":.1,"E1":.25,"E2":.45,"E3":.65,"E4":.8,"E5":.95}
def now()->str:return datetime.now(timezone.utc).isoformat()


def _graph_identity(event: Mapping[str, Any]) -> tuple[str, str]:
    """Retain legacy node IDs, but distinguish explicit from generated IDs."""
    payload = event["payload"]
    for value in (event.get("subject_id"), payload.get("entity_id"),
                  payload.get("hypothesis_id"), payload.get("simulation_id")):
        if value is None:
            continue
        if type(value) is not str or not value.strip():
            raise ValueError("graph subject identity must be a nonempty string")
        return value, "subject"
    return f"event:{event['event_id']}", "event"


class EventFabric:
    def __init__(self,path:str|None=None,memory:MemoryStore|None=None):
        data=os.getenv("ORQEVIA_DATA_DIR","/data").strip() or "/data";self.path=path or str(Path(data)/"portfolio-events.db");self.memory=memory or MemoryStore(str(Path(self.path).with_name("orqevia-memory.db")));Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript("""
        create table if not exists portfolio_events(event_id text primary key,schema_version text not null,event_type text not null,source text not null,occurred_at text not null,evidence_level text not null,correlation_id text not null,subject_id text,provenance_json text not null,payload_json text not null,received_at text not null);
        create table if not exists portfolio_recovery_v1(event_id text primary key references portfolio_events(event_id));
        create table if not exists event_projections(event_id text not null,projector text not null,status text not null,details_json text not null,projected_at text not null,primary key(event_id,projector));
        create table if not exists semantic_graph_nodes(node_id text primary key,node_type text not null,label text not null,attributes_json text not null,last_event_id text not null,updated_at text not null);
        create table if not exists cognitive_review_queue(review_id text primary key,event_id text not null unique,status text not null,priority integer not null,reason text not null,created_at text not null,reviewed_at text);
        create table if not exists event_evaluations(event_id text primary key,evidence_level text not null,provenance_count integer not null,payload_fields integer not null,review_required integer not null,created_at text not null);
        """)
            columns={row["name"] for row in db.execute("pragma table_info(portfolio_events)")}
            if "schema_version" not in columns:
                db.execute("alter table portfolio_events add column schema_version text not null default 'legacy-1.0'")
    def connect(self)->sqlite3.Connection:
        db=sqlite3.connect(self.path);db.row_factory=sqlite3.Row;return db
    def _once(self,event_id:str,projector:str,action)->dict[str,Any]:
        with closing(self.connect()) as db, db:existing=db.execute("select * from event_projections where event_id=? and projector=?",(event_id,projector)).fetchone()
        if existing and existing["status"]=="projected":return {"projector":projector,"status":existing["status"],"details":json.loads(existing["details_json"]),"replayed":True}
        try:details=action() or {};status="projected"
        except Exception as exc:details={"error":type(exc).__name__,"message":str(exc)[:500]};status="failed"
        with closing(self.connect()) as db, db:
            db.execute("insert into event_projections(event_id,projector,status,details_json,projected_at) values(?,?,?,?,?) on conflict(event_id,projector) do update set status=excluded.status,details_json=excluded.details_json,projected_at=excluded.projected_at where event_projections.status!='projected'",(event_id,projector,status,json.dumps(details,sort_keys=True),now()))
            stored=db.execute("select status,details_json from event_projections where event_id=? and projector=?",(event_id,projector)).fetchone()
        return {"projector":projector,"status":stored["status"],"details":json.loads(stored["details_json"]),"replayed":bool(existing)}
    def _memory(self,event:Mapping[str,Any])->dict[str,Any]:
        episode=self.memory.record_episode(event_type=f"portfolio.{event['event_type']}",content={"event_id":event["event_id"],"payload":dict(event["payload"]),"provenance":list(event.get("provenance") or []),"evidence_level":event["evidence_level"]},source=f"portfolio:{event['source']}",salience=SALIENCE[event["evidence_level"]],episode_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f"orqevia:portfolio-episode:v1:{event['event_id']}")))
        return {"episode_id":episode["episode_id"],"authority":"candidate-only","auto_promoted":False}
    def _graph(self, event: Mapping[str, Any]) -> dict[str, Any]:
        payload = event["payload"]
        node_id, identity_kind = _graph_identity(event)
        node_type = str(payload.get("entity_type") or event["event_type"].split(".", 1)[0])
        label = str(payload.get("title") or payload.get("name") or payload.get("label") or node_id)
        attributes = {"source": event["source"], "event_type": event["event_type"],
                      "evidence_level": event["evidence_level"], "payload": payload}

        def ordering(occurred_at, event_id):
            timestamp = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError("graph event requires timezone-aware occurrence time")
            return timestamp.astimezone(timezone.utc), event_id

        incoming = ordering(event["occurred_at"], event["event_id"])
        with closing(self.connect()) as db, db:
            # Serialize the read/compare/write across SQLite connections.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT n.last_event_id, n.attributes_json, e.source, e.occurred_at, "
                "e.subject_id, e.payload_json "
                "FROM semantic_graph_nodes n LEFT JOIN portfolio_events e ON e.event_id=n.last_event_id "
                "WHERE n.node_id=?", (node_id,)
            ).fetchone()
            if existing:
                if existing["source"] != event["source"]:
                    raise ValueError("graph subject ownership conflict; explicit reconciliation required")
                if json.loads(existing["attributes_json"]).get("source") != existing["source"]:
                    raise ValueError("graph subject provenance conflict")
                # The immutable owning event is the identity authority, not
                # the display node or a new caller's chosen string. This also
                # detects pre-existing ambiguous legacy identities without
                # renaming or rewriting stored references.
                prior_id, prior_kind = _graph_identity({
                    "event_id": existing["last_event_id"],
                    "subject_id": existing["subject_id"],
                    "payload": json.loads(existing["payload_json"]),
                })
                if prior_id != node_id or prior_kind != identity_kind:
                    raise ValueError("graph subject identity conflict; explicit reconciliation required")
                prior = ordering(existing["occurred_at"], existing["last_event_id"])
                if incoming < prior:
                    return {"node_id": node_id, "node_type": node_type, "applied": False,
                            "reason": "superseded_by_newer_event"}
            db.execute(
                "insert into semantic_graph_nodes(node_id,node_type,label,attributes_json,last_event_id,updated_at) "
                "values(?,?,?,?,?,?) on conflict(node_id) do update set node_type=excluded.node_type,"
                "label=excluded.label,attributes_json=excluded.attributes_json,"
                "last_event_id=excluded.last_event_id,updated_at=excluded.updated_at",
                (node_id, node_type, label, json.dumps(attributes, sort_keys=True), event["event_id"], now()),
            )
        return {"node_id": node_id, "node_type": node_type, "applied": True}
    def _review(self,event:Mapping[str,Any])->dict[str,Any]:
        level=event["evidence_level"];required=level in {"E2","E3","E4","E5"};status="pending" if required else "not_required";priority={"E0":0,"E1":10,"E2":30,"E3":50,"E4":70,"E5":90}[level];review_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f"prime-review:{event['event_id']}"))
        with closing(self.connect()) as db, db:db.execute("insert or ignore into cognitive_review_queue(review_id,event_id,status,priority,reason,created_at) values(?,?,?,?,?,?)",(review_id,event["event_id"],status,priority,f"{level} {event['event_type']} from {event['source']}",now()))
        return {"review_id":review_id,"status":status,"priority":priority}
    def _evaluation(self,event:Mapping[str,Any])->dict[str,Any]:
        required=event["evidence_level"] in {"E2","E3","E4","E5"};count=len(event.get("provenance") or [])
        with closing(self.connect()) as db, db:db.execute("insert or ignore into event_evaluations(event_id,evidence_level,provenance_count,payload_fields,review_required,created_at) values(?,?,?,?,?,?)",(event["event_id"],event["evidence_level"],count,len(event["payload"]),int(required),now()))
        return {"evidence_level":event["evidence_level"],"provenance_count":count,"review_required":required}
    def project(self,event:Mapping[str,Any])->list[dict[str,Any]]:
        return self._project_remaining(event, {})

    def _project_remaining(self, event: Mapping[str, Any], completed: dict[str, sqlite3.Row]) -> list[dict[str, Any]]:
        # Successful receipts cannot be overwritten by _once. Only missing or
        # failed receipts need a fresh race-checked projector attempt.
        results = []
        for name, action in (
            ("governed_memory_candidate", self._memory),
            ("semantic_graph", self._graph),
            ("bounded_cognitive_review", self._review),
            ("evaluation_record", self._evaluation),
        ):
            if name in completed:
                item = completed[name]
                results.append(
                    {
                        "projector": name,
                        "status": item["status"],
                        "details": json.loads(item["details_json"]),
                        "replayed": True,
                    }
                )
            else:
                results.append(self._once(event["event_id"], name, lambda: action(event)))
        return results
    def ingest(self,event:Mapping[str,Any])->dict[str,Any]:
        value=dict(assert_contract("portfolio-event-v1",dict(event)))
        row=(value["event_id"],value["schema_version"],value["event_type"],value["source"],value["occurred_at"],value["evidence_level"],value["correlation_id"],value.get("subject_id"),json.dumps(value["provenance"],sort_keys=True),json.dumps(value["payload"],sort_keys=True),now())
        completed = {}
        lookup = ("select schema_version,event_type,source,occurred_at,evidence_level,"
                  "correlation_id,subject_id,provenance_json,payload_json from portfolio_events where event_id=?")
        key = (value["event_id"],)
        with closing(self.connect()) as db:
            # An existing inbox row is immutable through the fabric. Exact
            # replay and conflicting replay can be classified with a read,
            # without acquiring the SQLite single-writer reservation.
            existing = db.execute(lookup, key).fetchone()
            inserted = False
            if existing is None:
                with db:
                    # Another connection can insert after the read miss.
                    # Only the winning insert writes the recovery marker;
                    # the loser must compare the authoritative row again.
                    inserted=db.execute("insert or ignore into portfolio_events(event_id,schema_version,event_type,source,occurred_at,evidence_level,correlation_id,subject_id,provenance_json,payload_json,received_at) values(?,?,?,?,?,?,?,?,?,?,?)",row).rowcount==1
                    if inserted:
                        db.execute("insert into portfolio_recovery_v1(event_id) values(?)",key)
                    else:
                        existing = db.execute(lookup, key).fetchone()
            if not inserted:
                if existing is None or tuple(existing) != row[1:-1]:
                    raise ValueError("event_id already exists with a different canonical event")
                # The write transaction has ended; do not extend its lock while
                # reading immutable successful receipts. Reuse those receipts
                # even for incomplete events; retry only unfinished projectors.
                projectors = (
                    "governed_memory_candidate", "semantic_graph",
                    "bounded_cognitive_review", "evaluation_record",
                )
                completed = {
                    item["projector"]: item
                    for item in db.execute(
                        "SELECT projector,status,details_json FROM event_projections "
                        "WHERE event_id=? AND status='projected' AND projector IN (?,?,?,?)",
                        (value["event_id"], *projectors),
                    )
                }
        if completed:
            projections = self._project_remaining(value, completed)
        else:
            projections = self.project(value)
        return {"accepted":True,"inserted":inserted,"event_id":value["event_id"],"projections":projections,"projected":all(item["status"]=="projected" for item in projections)}
    def recover_pending(self, *, limit: int = 20, after_event_id: str = "") -> dict[str, Any]:
        """Explicit, bounded local recovery of events admitted by this revision.

        Historical unmarked events require separate reconciliation because an
        older projector could have committed a randomly keyed memory episode.
        No transport, authority grant, durable memory promotion or automatic scheduling.
        """
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("recovery limit must be an integer from 1 to 100")
        if not isinstance(after_event_id, str):
            raise ValueError("recovery cursor must be a string")
        with closing(self.connect()) as db, db:
            rows = db.execute("""
                select e.* from portfolio_events e
                join portfolio_recovery_v1 r on r.event_id=e.event_id
                where e.event_id > ? and (
                    select count(*) from event_projections p
                    where p.event_id=e.event_id and p.status='projected'
                    and p.projector in ('governed_memory_candidate','semantic_graph',
                                        'bounded_cognitive_review','evaluation_record')
                ) < 4
                order by e.event_id limit ?
            """, (after_event_id, limit)).fetchall()
        results = []
        for row in rows:
            event_id = row["event_id"]
            try:
                event = {key: row[key] for key in (
                    "schema_version", "event_id", "event_type", "source",
                    "occurred_at", "correlation_id", "subject_id", "evidence_level"
                )}
                event["provenance"] = json.loads(row["provenance_json"])
                event["payload"] = json.loads(row["payload_json"])
                receipt = self.ingest(event)
                results.append({"event_id": event_id, "projected": receipt["projected"]})
            except Exception as exc:
                results.append({"event_id": event_id, "projected": False, "error": type(exc).__name__})
        return {
            "attempted": len(results),
            "projected": sum(item["projected"] for item in results),
            "results": results,
            "next_after_event_id": rows[-1]["event_id"] if len(rows) == limit else None,
        }

    def recent(self,limit:int=50)->list[dict[str,Any]]:
        with closing(self.connect()) as db, db:rows=db.execute("select * from portfolio_events order by received_at desc limit ?",(max(1,min(limit,200)),)).fetchall()
        output=[]
        for row in rows:
            item=dict(row);item["provenance"]=json.loads(item.pop("provenance_json"));item["payload"]=json.loads(item.pop("payload_json"));output.append(item)
        return output
    def reviews(self,limit:int=50)->list[dict[str,Any]]:
        with closing(self.connect()) as db, db:return [dict(row) for row in db.execute("select * from cognitive_review_queue order by priority desc,created_at asc limit ?",(max(1,min(limit,200)),)).fetchall()]
    def graph(self,limit:int=100)->list[dict[str,Any]]:
        with closing(self.connect()) as db, db:rows=db.execute("select * from semantic_graph_nodes order by updated_at desc limit ?",(max(1,min(limit,500)),)).fetchall()
        output=[]
        for row in rows:
            item=dict(row);item["attributes"]=json.loads(item.pop("attributes_json"));output.append(item)
        return output
