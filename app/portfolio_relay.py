"""Authenticated pull consumer for the Portal portfolio event outbox."""
from __future__ import annotations

import json
import logging
import os
import threading
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable

LOGGER = logging.getLogger(__name__)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects carrying portfolio relay credentials."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PortfolioRelayPoller:
    def __init__(self, event_fabric: Any, *, url: str | None = None, token: str | None = None,
                 interval_seconds: int | None = None, opener: Callable[..., Any] | None = None,
                 claim_protocol: str | None = None):
        self.claim_protocol = claim_protocol if claim_protocol is not None else os.getenv("PORTFOLIO_RELAY_CLAIM_PROTOCOL", "1")
        if self.claim_protocol not in {"1", "2"}:
            raise ValueError("Invalid portfolio claim protocol configuration")
        self.event_fabric = event_fabric
        self.url = (url if url is not None else os.getenv("PORTFOLIO_RELAY_URL", "")).rstrip("/")
        self.token = token if token is not None else os.getenv("PORTFOLIO_RELAY_TOKEN", "").strip()
        raw_interval = interval_seconds if interval_seconds is not None else int(os.getenv("PORTFOLIO_RELAY_INTERVAL_SECONDS", "15"))
        self.interval_seconds = max(5, min(int(raw_interval), 300))
        self.opener = opener if opener is not None else urllib.request.build_opener(_NoRedirect()).open
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.token)

    def _request(self, method: str, *, query: dict[str, Any] | None = None, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = self.url
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment):
            raise ValueError("Portfolio relay requires a fixed HTTPS endpoint without userinfo, query or fragment")
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")
        with self.opener(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))

    def pull_once(self, limit: int = 20) -> dict[str, int]:
        if not self.enabled:
            return {"claimed": 0, "ingested": 0, "acknowledged": 0}
        capped = max(1, min(limit, 100))
        query = {"limit": capped, "visibility_seconds": max(60, self.interval_seconds * 4)}
        if self.claim_protocol == "2":
            query["claim_protocol"] = "2"
        payload = self._request("GET", query=query)
        if (not isinstance(payload, dict) or payload.get("ok") is not True
                or payload.get("reason") or not isinstance(payload.get("events"), list)
                or len(payload["events"]) > capped):
            raise ValueError("Invalid portfolio claim receipt")
        events = payload["events"]
        claims_by_id = {}
        if self.claim_protocol == "2":
            claims = payload.get("claims")
            if type(payload.get("claim_protocol")) is not int or payload["claim_protocol"] != 2 or not isinstance(claims, list) or len(claims) != len(events):
                raise ValueError("Invalid portfolio claim binding")
            for event, claim in zip(events, claims):
                if not isinstance(event, dict) or not isinstance(claim, dict) or set(claim) != {"event_id", "claim_token"}:
                    raise ValueError("Invalid portfolio claim binding")
                identity = event.get("event_id")
                token = claim["claim_token"]
                if not isinstance(identity, str) or not identity.strip() or identity != identity.strip() or identity != claim["event_id"] or identity in claims_by_id or not isinstance(token, str):
                    raise ValueError("Invalid portfolio claim binding")
                try:
                    parsed = uuid.UUID(token)
                    if parsed.version != 4 or str(parsed) != token:
                        raise ValueError("Invalid portfolio claim binding")
                except (ValueError, AttributeError):
                    raise ValueError("Invalid portfolio claim binding") from None
                claims_by_id[identity] = claim
        elif "claim_protocol" in payload or "claims" in payload:
            raise ValueError("Unexpected portfolio claim protocol")
        acknowledged = []
        for event in events:
            if self._stop.is_set():
                break
            try:
                result = self.event_fabric.ingest(event)
                if (result.get("accepted") is True and result.get("projected") is True
                        and result.get("event_id") == event["event_id"]):
                    if event["event_id"] not in acknowledged:
                        acknowledged.append(event["event_id"])
                elif result.get("accepted") is True:
                    LOGGER.warning("portfolio_relay_projection_incomplete event_id=%s", str(event["event_id"])[:100])
            except Exception as exc:
                event_id = event.get("event_id", "") if isinstance(event, dict) else ""
                LOGGER.warning("portfolio_relay_ingest_failed event_id=%s error=%s", str(event_id)[:100], type(exc).__name__)
        confirmed = 0
        if acknowledged:
            body = {"action": "ack", "claim_protocol": 2, "claims": [claims_by_id[event_id] for event_id in acknowledged]} if self.claim_protocol == "2" else {"action": "ack", "event_ids": acknowledged}
            receipt = self._request("POST", body=body)
            count = receipt.get("acknowledged") if isinstance(receipt, dict) else None
            if not isinstance(receipt, dict) or receipt.get("ok") is not True or type(count) is not int or not 0 <= count <= len(acknowledged):
                raise ValueError("Invalid portfolio acknowledgement receipt")
            confirmed = count
        return {"claimed": len(events), "ingested": len(acknowledged), "acknowledged": confirmed}

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                result = self.pull_once()
                if result["claimed"]:
                    LOGGER.info("portfolio_relay_cycle claimed=%s acknowledged=%s", result["claimed"], result["acknowledged"])
            except Exception as exc:
                LOGGER.warning("portfolio_relay_cycle_failed error=%s", type(exc).__name__)
            self._stop.wait(self.interval_seconds)

    def start(self) -> None:
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="orqevia-portfolio-relay", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=45)
            if self._thread.is_alive():
                LOGGER.warning("portfolio_relay_shutdown_pending")

def start_configured_relay():
    """Start the existing consumer only with an explicitly scoped credential."""
    token = os.getenv("PORTFOLIO_RELAY_CONSUMER_TOKEN", "").strip()
    url = os.getenv("PORTFOLIO_RELAY_URL", "").strip()
    if not token or not url:
        return None
    if token == os.getenv("PORTFOLIO_RELAY_TOKEN", "").strip():
        LOGGER.error("portfolio_relay_shared_credential_rejected")
        return None
    try:
        from . import runtime

        poller = PortfolioRelayPoller(runtime.events, url=url, token=token)
        poller.start()
        return poller
    except (ValueError, OSError, TypeError) as exc:
        LOGGER.warning("portfolio_relay_start_failed type=%s", type(exc).__name__)
        return None
