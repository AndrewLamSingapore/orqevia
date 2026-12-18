"""Opt-in SDK interoperability probe, not a production connector or host audit."""

import asyncio
import copy
import json
import hashlib
import secrets
import time
import socket
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

SDK = "2.3.0"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def serve():
    from mcp.server import MCPServer

    server = MCPServer("orqevia-qualification-fixture")

    @server.tool()
    def synthetic_read() -> dict[str, str]:
        """Return a fixed, non-sensitive qualification value."""
        return {"value": "orqevia-mcp-fixture"}

    server.run(transport="stdio")


async def qualify():
    from mcp import Client, MCPError, StdioServerParameters

    observations = []
    for mode, expected in (("auto", "2026-07-28"), ("legacy", "2025-11-25")):
        target = StdioServerParameters(
            command=sys.executable,
            args=["-I", str(Path(__file__).resolve()), "--fixture"],
            encoding_error_handler="strict",
        )
        async with asyncio.timeout(20):
            async with Client(target, mode=mode) as client:
                require(client.protocol_version == expected, "Unexpected negotiated protocol")
                listing = await client.list_tools()
                require([tool.name for tool in listing.tools] == ["synthetic_read"], "Unexpected tool inventory")
                require(not listing.next_cursor, "Unexpected fixture pagination")
                result = await client.call_tool("synthetic_read", {})
                require(not result.is_error, "Fixture returned an error")
                require(result.structured_content == {"value": "orqevia-mcp-fixture"}, "Wrong fixture result")
                # The pinned SDK may express unknown tools as a tool error or
                # a JSON-RPC invalid-parameters error. Neither may succeed.
                try:
                    denied = await client.call_tool("not_registered", {})
                except MCPError as exc:
                    require(exc.error.code == -32602, "Unexpected protocol error")
                else:
                    require(denied.is_error, "Unknown fixture tool unexpectedly succeeded")
                recovered = await client.call_tool("synthetic_read", {})
                require(not recovered.is_error, "Known tool unavailable after denial")
                require(recovered.structured_content == result.structured_content, "Wrong recovery value")
        observations.append(
            {
                "mode": mode,
                "protocol": expected,
                "tool": "synthetic_read",
                "unknown_tool_denied": True,
                "read_after_denial": True,
            }
        )
    print(json.dumps({"scope": "ISOLATED_SYNTHETIC_STDIO_ONLY", "sdk": SDK, "observations": observations}))



def execution_imports():
    # -I excludes the working directory; import only from this reviewed checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from app.evidence_product import validate_receipt
    from scripts.public_execution_lab import execute

    return execute, validate_receipt


def execution_server():
    from mcp.server import MCPServer

    execute, _ = execution_imports()
    server = MCPServer("orqevia-public-execution-lab")

    @server.tool()
    def calculate_batch_capacity(quantity: str, units_per_batch: str) -> dict[str, Any]:
        """Calculate synthetic batch capacity (decimal strings 1..100000) with an unsigned local receipt. No private execution."""
        return execute(quantity, units_per_batch)

    return server


def serve_execution():
    execution_server().run(transport="stdio")


async def qualify_execution(endpoint=None):
    from mcp import Client, MCPError, StdioServerParameters

    _, validate_receipt = execution_imports()
    expected_result = {"quantity": 800, "units_per_batch": 70, "batches": 12, "unused_capacity": 40}
    observations = []
    for mode, protocol in (("auto", "2026-07-28"), ("legacy", "2025-11-25")):
        target = (endpoint() if callable(endpoint) else endpoint) if endpoint is not None else StdioServerParameters(
            command=sys.executable,
            args=["-I", str(Path(__file__).resolve()), "--execution-fixture"],
            encoding_error_handler="strict",
        )
        async with asyncio.timeout(20):
            async with Client(target, mode=mode) as client:
                require(client.protocol_version == protocol, "Unexpected execution protocol")
                listing = await client.list_tools()
                require([tool.name for tool in listing.tools] == ["calculate_batch_capacity"], "Unexpected execution authority")
                require(not listing.next_cursor, "Unexpected tool pagination")
                async def invoke():
                    response = await client.call_tool(
                        "calculate_batch_capacity", {"quantity": "800", "units_per_batch": "70"}
                    )
                    require(not response.is_error, "Synthetic execution failed")
                    data = response.structured_content
                    require(isinstance(data, dict), "Missing structured result")
                    require(data["result"] == expected_result, "Incorrect calculation")
                    receipt = data["receipt"]
                    require(validate_receipt(receipt)["verdict"] == "VALID", "Client receipt check failed")
                    envelope = receipt["envelope"]
                    require(envelope["verification"]["state"] == "PARTIAL", "Overstated verification")
                    require(receipt["signature"] is None, "Unexpected signer")
                    require(len(envelope["observations"]) == 1, "Unexpected evidence inventory")
                    require(envelope["observations"][0]["value"] == expected_result, "Receipt/result mismatch")
                    modified = copy.deepcopy(receipt)
                    modified["envelope"]["observations"][0]["value"]["batches"] += 1
                    require(validate_receipt(modified)["verdict"] == "INVALID", "Client accepted tampered receipt")
                    require(data["ledger_check"]["verdict"] == "VALID", "Server ledger check failed")
                    return envelope["action_id"]

                first = await invoke()
                for tool, arguments in (
                    ("calculate_batch_capacity", {"quantity": "0", "units_per_batch": "70"}),
                    ("calculate_batch_capacity", {"quantity": "100001", "units_per_batch": "70"}),
                    ("not_registered", {}),
                ):
                    try:
                        denied = await client.call_tool(tool, arguments)
                    except MCPError as exc:
                        require(exc.error.code == -32602, "Unexpected protocol error")
                    else:
                        require(denied.is_error, "Invalid or unknown operation succeeded")
                second = await invoke()
                require(first != second, "Independent disposable executions reused an action ID")
        observations.append({
            "mode": mode,
            "protocol": protocol,
            "result": expected_result,
            "client_receipt": "VALID",
            "client_tampered_receipt": "INVALID",
            "server_ledger": "VALID",
            "verification": "PARTIAL_UNSIGNED",
            "invalid_and_unknown_denied": True,
            "recovery": True,
        })
    return observations



async def qualify_http(authenticated=False):
    """Real TCP loopback, not TLS or public deployment."""
    import uvicorn

    app = execution_server().streamable_http_app()
    policy = {}
    credentials = {}
    if authenticated:
        from app.interface_client_checks import bearer_matches, scope_is_current
        from starlette.responses import JSONResponse

        # Fixed qualification limits, not production capacity estimates.
        max_body = 16384
        max_active = 4
        max_requests = 64
        window_seconds = 60
        active = {}
        windows = {}
        session_owners = {}
        max_sessions = 32

        def issue_fixture_client(client_id):
            token = secrets.token_urlsafe(32)
            policy[client_id] = {
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "expires_at": time.time() + 120,
                "capabilities": ["synthetic.calculate"],
            }
            return {"Authorization": "Bearer " + token, "X-Client-ID": client_id}

        credentials = issue_fixture_client("fixture")
        bounded_client = issue_fixture_client("bounded")
        rate_client = issue_fixture_client("rate")
        downstream = app

        async def app(scope, receive, send):
            if scope["type"] != "http":
                await downstream(scope, receive, send)
                return
            headers = scope.get("headers", [])
            ids = [v.decode("latin-1") for k, v in headers if k.lower() == b"x-client-id"]
            auth = [v.decode("latin-1") for k, v in headers if k.lower() == b"authorization"]
            item = policy.get(ids[0], {}) if len(ids) == 1 else {}
            status = 0
            if len(auth) != 1 or not bearer_matches(auth[0], item):
                status = 401
            elif not scope_is_current(item, "synthetic.calculate"):
                status = 403
            async def reject(code):
                response = JSONResponse({"error": "Request denied"}, status_code=code,
                                        headers={"Cache-Control": "no-store"})
                await response(scope, receive, send)

            if status:
                await reject(status)
                return
            client_id = ids[0]
            # Check and reserve synchronously, before the first await; this
            # fixture uses one event loop and a finite, server-issued catalog.
            now = time.monotonic()
            started, count = windows.get(client_id, (now, 0))
            if now - started >= window_seconds:
                started, count = now, 0
            if count >= max_requests or active.get(client_id, 0) >= max_active:
                await reject(429)
                return
            windows[client_id] = (started, count + 1)
            active[client_id] = active.get(client_id, 0) + 1
            try:
                lengths = [v for k, v in headers if k.lower() == b"content-length"]
                if lengths and (len(lengths) != 1 or len(lengths[0]) > 10 or not lengths[0].isdigit()):
                    await reject(400)
                    return
                if lengths and int(lengths[0]) > max_body:
                    await reject(413)
                    return
                body = bytearray()
                try:
                    async with asyncio.timeout(3):
                        while True:
                            message = await receive()
                            if message["type"] == "http.disconnect":
                                return
                            chunk = message.get("body", b"")
                            if len(chunk) > max_body - len(body):
                                await reject(413)
                                return
                            body.extend(chunk)
                            if not message.get("more_body", False):
                                break
                except TimeoutError:
                    await reject(408)
                    return
                if lengths and int(lengths[0]) != len(body):
                    await reject(400)
                    return
                # Recheck authorization after the potentially slow body read.
                item = policy.get(client_id, {})
                if not bearer_matches(auth[0], item):
                    await reject(401)
                    return
                if not scope_is_current(item, "synthetic.calculate"):
                    await reject(403)
                    return
                session_ids = [v for k, v in headers if k.lower() == b"mcp-session-id"]
                if len(session_ids) > 1:
                    await reject(400)
                    return
                session_id = session_ids[0] if session_ids else None
                owner = (client_id, item["token_sha256"])
                if session_id is not None and session_owners.get(session_id) != owner:
                    await reject(404)
                    return
                if session_id is None and len(session_owners) >= max_sessions:
                    await reject(429)
                    return
                delivered = False

                async def bounded_receive():
                    nonlocal delivered
                    if not delivered:
                        delivered = True
                        return {"type": "http.request", "body": bytes(body), "more_body": False}
                    return await receive()

                async def owned_send(message):
                    if message["type"] == "http.response.start":
                        issued = [v for k, v in message.get("headers", [])
                                  if k.lower() == b"mcp-session-id"]
                        if issued and 200 <= message["status"] < 300:
                            require(len(issued) == 1, "Ambiguous session identity")
                            known = session_owners.get(issued[0])
                            require(known is None or known == owner, "Session ownership mismatch")
                            if known is None:
                                require(len(session_owners) < max_sessions, "Session capacity exceeded")
                                session_owners[issued[0]] = owner
                        if (scope["method"] == "DELETE" and session_id is not None
                                and 200 <= message["status"] < 300):
                            session_owners.pop(session_id, None)
                    await send(message)

                await downstream(scope, bounded_receive, owned_send)
            finally:
                active[client_id] -= 1
                if not active[client_id]:
                    del active[client_id]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)
        listener.setblocking(False)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, access_log=False,
            lifespan="on", log_level="warning", timeout_graceful_shutdown=2,
        ))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    require(not task.done(), "HTTP listener failed to start")
                    await asyncio.sleep(0.02)
            async def denied(host, origin):
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                try:
                    body = b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
                    headers = (
                        f"POST /mcp HTTP/1.1\r\nHost: {host}\r\n"
                        f"Origin: {origin}\r\n"
                        + "".join(f"{key}: {value}\r\n" for key, value in credentials.items())
                        + "Content-Type: application/json\r\n"
                        "Accept: application/json, text/event-stream\r\n"
                        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
                    )
                    writer.write(headers.encode("ascii") + body)
                    await writer.drain()
                    status = (await reader.readline()).split()
                    require(len(status) >= 2 and status[1] in {b"403", b"421"},
                            "Unexpected Host/Origin rejection status")
                finally:
                    writer.close()
                    await writer.wait_closed()

            async with asyncio.timeout(5):
                await denied("untrusted.invalid", f"http://127.0.0.1:{port}")
                await denied(f"127.0.0.1:{port}", "https://untrusted.invalid")
            endpoint = f"http://127.0.0.1:{port}/mcp"
            if authenticated:
                import httpx2
                from mcp.client.streamable_http import streamable_http_client

                async with httpx2.AsyncClient(trust_env=False, timeout=5) as raw:
                    async def deny(headers, status):
                        result = await raw.post(endpoint, headers=headers, json={
                            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
                        })
                        require(result.status_code == status, "Unexpected authentication status")

                    await deny({}, 401)
                    await deny({**credentials, "Authorization": "Bearer wrong"}, 401)
                    await deny({**credentials, "X-Client-ID": "unknown"}, 401)
                    item = policy["fixture"]
                    saved = item.copy()
                    item["expires_at"] = time.time() - 1
                    await deny(credentials, 403)
                    item.update(saved)
                    item["capabilities"] = []
                    await deny(credentials, 403)
                    item.update(saved)
                    item.pop("expires_at")
                    await deny(credentials, 403)
                    item.update(saved)
                    policy.pop("fixture")
                    await deny(credentials, 401)
                    policy["fixture"] = item

                    # Bind a real legacy MCP session to its authenticated principal.
                    # No private session or production credential participates.
                    wire_headers = {**credentials, "Accept": "application/json, text/event-stream",
                                    "MCP-Protocol-Version": "2025-11-25"}
                    init = await raw.post(endpoint, headers=wire_headers, json={
                        "jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                                   "clientInfo": {"name": "session-owner-probe", "version": "1"}},
                    })
                    require(init.status_code == 200, "Session initialization failed")
                    session = init.headers.get("mcp-session-id")
                    require(bool(session), "Expected stateful legacy session")
                    owner_headers = {**wire_headers, "Mcp-Session-Id": session}
                    notification = await raw.post(endpoint, headers=owner_headers, json={
                        "jsonrpc": "2.0", "method": "notifications/initialized",
                    })
                    require(notification.status_code == 202, "Session initialization notification failed")
                    stranger = {**owner_headers, **bounded_client}
                    listing = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
                    for method in ("POST", "GET", "DELETE"):
                        response = await raw.request(method, endpoint, headers=stranger,
                                                     **({"json": listing} if method == "POST" else {}))
                        require(response.status_code == 404, "Cross-client session access was not denied")
                    # Rotating a credential must not silently transfer an old session.
                    rotated = secrets.token_urlsafe(32)
                    item["token_sha256"] = hashlib.sha256(rotated.encode()).hexdigest()
                    await deny({**owner_headers, "Authorization": "Bearer " + rotated}, 404)
                    item.update(saved)
                    response = await raw.post(endpoint, headers=owner_headers, json=listing)
                    require(response.status_code == 200 and "calculate_batch_capacity" in response.text,
                            "Session owner could not recover")
                    closed = await raw.delete(endpoint, headers=owner_headers)
                    require(200 <= closed.status_code < 300, "Session termination failed")
                    await deny(owner_headers, 404)

                    # Oversized bodies must be denied before JSON-RPC dispatch,
                    # regardless of whether length was announced in advance.
                    large = b"x" * (max_body + 1)
                    response = await raw.post(endpoint, headers=bounded_client, content=large)
                    require(response.status_code == 413, "Oversized declared body was not denied")

                    async def oversized_chunks():
                        yield b"x" * 9000
                        yield b"x" * 9000

                    response = await raw.post(endpoint, headers=bounded_client, content=oversized_chunks())
                    require(response.status_code == 413, "Oversized streamed body was not denied")

                    async def partial_request():
                        reader, writer = await asyncio.open_connection("127.0.0.1", port)
                        headers = (
                            f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                            + "".join(f"{key}: {value}\r\n" for key, value in bounded_client.items())
                            + "Content-Type: application/json\r\nContent-Length: 10\r\nConnection: close\r\n\r\n"
                        )
                        writer.write(headers.encode("ascii") + b"{")
                        await writer.drain()
                        return reader, writer

                    reader, writer = await partial_request()
                    try:
                        async with asyncio.timeout(5):
                            status = (await reader.readline()).split()
                            require(len(status) >= 2 and status[1] == b"408", "Slow body not timed out")
                    finally:
                        writer.close()
                        await writer.wait_closed()

                    held = []
                    try:
                        async with asyncio.timeout(2):
                            for i in range(max_active):
                                held.append(await partial_request())
                                while active.get("bounded", 0) != i + 1:
                                    await asyncio.sleep(0.01)
                            await deny(bounded_client, 429)
                    finally:
                        for _, writer in held:
                            writer.close()
                        for _, writer in held:
                            await writer.wait_closed()
                    async with asyncio.timeout(3):
                        while active.get("bounded", 0):
                            await asyncio.sleep(0.01)
                    response = await raw.post(endpoint, headers=bounded_client, content=large)
                    require(response.status_code == 413, "Concurrency reservation did not recover")

                    # A dedicated principal consumes its complete fixture quota.
                    # No private execution or actual objective is submitted.
                    for _ in range(max_requests):
                        response = await raw.post(endpoint, headers=rate_client, content=large)
                        require(response.status_code == 413, "Quota rejected a request prematurely")
                    await deny(rate_client, 429)
                    require(not active, "Ingress reservation leaked")
                async with httpx2.AsyncClient(headers=credentials, trust_env=False, timeout=10) as http:
                    observations = await qualify_execution(
                        lambda: streamable_http_client(endpoint, http_client=http)
                    )
                policy.clear()
                async with httpx2.AsyncClient(trust_env=False, timeout=5) as raw:
                    await deny(credentials, 401)
            else:
                observations = await qualify_execution(endpoint)
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)
        require(task.done() and not task.cancelled(), "HTTP shutdown incomplete")
    print(json.dumps({"scope": "ISOLATED_LOOPBACK_HTTP_ONLY", "sdk": SDK,
                      "untrusted_host_denied": True, "untrusted_origin_denied": True,
                      "listener_closed": True, "observations": observations,
                      "fixture_authentication": authenticated,
                      "missing_wrong_unknown_expired_unscoped_revoked_denied": authenticated,
                      "fixture_ingress_limits": ({"body_bytes": max_body, "active_per_client": max_active,
                          "requests_per_window": max_requests, "window_seconds": window_seconds,
                          "declared_and_streamed_oversize_denied": True, "slow_body_timeout": True,
                          "concurrency_denial_and_recovery": True, "quota_exhaustion_denied": True,
                          "separate_principal_execution": True} if authenticated else None),
                      "fixture_session_ownership": ({"cross_client_post_get_delete_denied": True,
                          "rotated_credential_denied": True, "owner_recovery": True,
                          "terminated_session_denied": True, "session_capacity": max_sessions}
                          if authenticated else None)}))


async def qualify_native_resource_auth(wire=None):
    """Native resource discovery; mission mode additionally requires verified loopback TLS."""
    import httpx2
    import uvicorn
    import ssl
    import ipaddress
    import tempfile
    from contextlib import ExitStack
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from pydantic import AnyHttpUrl
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.server import MCPServer
    from mcp.server.auth.provider import AccessToken, TokenVerifier
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.auth.middleware.auth_context import get_access_token

    issuer = "https://issuer.invalid/"
    required_scope = "mcp.mission.sha256"
    grants = {}
    subjects = {("fixture-client", "fixture-subject-one"): "fixture-mission-one",
                ("fixture-client", "fixture-subject-two"): "fixture-mission-two"}
    calls = []

    with ExitStack() as stack:
        listener = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        trust = True
        tls_config = {}
        cert = None
        if wire is not None:
            directory = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="orqevia-native-tls-")))
            signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ORQEVIA native loopback fixture")])
            now = datetime.now(timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                    .public_key(signing_key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(minutes=10))
                    .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                                   critical=False)
                    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                    .sign(signing_key, hashes.SHA256()))
            cert_path, key_path = directory / "fixture.pem", directory / "fixture-key.pem"
            cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            key_path.write_bytes(signing_key.private_bytes(serialization.Encoding.PEM,
                                 serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            key_path.chmod(0o600)
            del signing_key
            trust = ssl.create_default_context(cafile=str(cert_path))
            trust.minimum_version = ssl.TLSVersion.TLSv1_2
            tls_config = {"ssl_certfile": str(cert_path), "ssl_keyfile": str(key_path)}
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        listener.setblocking(False)
        port = listener.getsockname()[1]
        scheme = "https" if wire is not None else "http"
        origin = f"{scheme}://127.0.0.1:{port}"
        resource = origin + "/mcp"

        def grant(subject="fixture-subject-one", scopes=None, audience=resource,
                  expiry=None, token_issuer=issuer):
            secret = secrets.token_urlsafe(32)
            grants[hashlib.sha256(secret.encode()).hexdigest()] = {
                "subject": subject, "scopes": [required_scope] if scopes is None else scopes,
                "resource": audience, "expires_at": int(time.time()) + 120 if expiry is None else expiry,
                "issuer": token_issuer, "client_id": "fixture-client"}
            return secret

        class FixtureVerifier(TokenVerifier):
            async def verify_token(self, token: str) -> AccessToken | None:
                record = grants.get(hashlib.sha256(token.encode()).hexdigest())
                if (record is None or record["issuer"] != issuer
                        or record["expires_at"] <= time.time()
                        or (record["client_id"], record["subject"]) not in subjects):
                    return None
                return AccessToken(token=token, client_id=record["client_id"],
                                   subject=record["subject"], scopes=record["scopes"],
                                   resource=record["resource"], expires_at=record["expires_at"])

        server = MCPServer("orqevia-native-resource-auth-fixture",
                           token_verifier=FixtureVerifier(),
                           auth=AuthSettings(issuer_url=AnyHttpUrl(issuer),
                                             resource_server_url=AnyHttpUrl(resource),
                                             required_scopes=[required_scope],
                                             validate_token_resource=True))

        def mapped_principal():
            token = get_access_token()
            require(token is not None, "Missing verified request identity")
            return subjects[(token.client_id, token.subject)]

        if wire is None:
            @server.tool()
            def qualification_identity() -> dict[str, str]:
                """Return the synthetic server-mapped principal; no private mission access."""
                principal = mapped_principal()
                calls.append(principal)
                return {"principal": principal}
        else:
            from threading import Lock
            channel_lock = Lock()

            @server.tool()
            def submit_sha256_mission(content: str, idempotency_key: str) -> dict[str, Any]:
                """Submit bounded synthetic text to the guarded canonical mission adapter."""
                principal = mapped_principal()
                with channel_lock:
                    calls.append(principal)
                    wire.write(json.dumps({"principal": principal, "content": content,
                                           "idempotency_key": idempotency_key}).encode() + b"\n")
                    wire.flush()
                    raw = wire.readline(65537)
                    require(raw and len(raw) <= 65536, "Invalid guarded mission bridge response")
                    return json.loads(raw)

        one = grant()
        two = grant(subject="fixture-subject-two")
        wrong_audience = grant(audience=origin + "/different-resource")
        wrong_issuer = grant(token_issuer="https://other-issuer.invalid/")
        missing_scope = grant(scopes=[])
        expired = grant(expiry=int(time.time()) - 1)
        unknown_subject = grant(subject="not-mapped")
        service = uvicorn.Server(uvicorn.Config(
            server.streamable_http_app(), host="127.0.0.1", port=port,
            access_log=False, log_level="warning", lifespan="on", proxy_headers=False,
            timeout_graceful_shutdown=2, **tls_config))
        task = asyncio.create_task(service.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not service.started:
                    require(not task.done(), "Native auth listener failed")
                    await asyncio.sleep(0.02)
            if wire is not None:
                async def handshake(context, hostname, expected):
                    try:
                        _, writer = await asyncio.wait_for(asyncio.open_connection(
                            "127.0.0.1", port, ssl=context, server_hostname=hostname), timeout=5)
                    except ssl.SSLCertVerificationError:
                        require(not expected, "Trusted native TLS certificate rejected")
                        return
                    try:
                        require(expected, "Untrusted native TLS certificate or wrong hostname accepted")
                        peer = writer.get_extra_info("ssl_object")
                        require(peer.version() in ("TLSv1.2", "TLSv1.3"), "Weak native TLS negotiation")
                        require(hashlib.sha256(peer.getpeercert(binary_form=True)).digest()
                                == cert.fingerprint(hashes.SHA256()), "Wrong native TLS peer")
                    finally:
                        writer.close()
                        await writer.wait_closed()

                await handshake(ssl.create_default_context(), "127.0.0.1", False)
                await handshake(trust, "wrong.invalid", False)
                await handshake(trust, "127.0.0.1", True)
            async with httpx2.AsyncClient(trust_env=False, verify=trust, timeout=5) as raw:
                async def denied(token, status):
                    headers = {} if token is None else {"Authorization": "Bearer " + token}
                    result = await raw.post(resource, headers=headers, json={
                        "jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                    require(result.status_code == status,
                            f"Native auth expected {status}, got {result.status_code}")
                    return result

                missing = await denied(None, 401)
                metadata_url = origin + "/.well-known/oauth-protected-resource/mcp"
                challenge = missing.headers.get("WWW-Authenticate", "")
                require(challenge.lower().startswith("bearer")
                        and metadata_url in challenge, "Protected resource challenge missing")
                metadata = await raw.get(metadata_url)
                require(metadata.status_code == 200, "Protected resource metadata unavailable")
                doc = metadata.json()
                require(doc["resource"] == resource
                        and doc["authorization_servers"] == [issuer]
                        and required_scope in doc["scopes_supported"]
                        and "header" in doc["bearer_methods_supported"],
                        "Incorrect protected resource metadata")
                for token in ("unknown-token", wrong_audience, wrong_issuer, expired, unknown_subject):
                    await denied(token, 401)
                await denied(missing_scope, 403)
                require(not calls, "Denied request reached tool")
                mission_ids = []
                for token, principal, mode in (
                        (one, "fixture-mission-one", "auto"),
                        (two, "fixture-mission-two", "legacy")):
                    async with httpx2.AsyncClient(
                        headers={"Authorization": "Bearer " + token,
                                 "X-Client-ID": "forged-owner"},
                        trust_env=False, verify=trust, timeout=5) as http:
                        async with Client(streamable_http_client(resource, http_client=http), mode=mode) as client:
                            tools = await client.list_tools()
                            expected_tool = "qualification_identity" if wire is None else "submit_sha256_mission"
                            require([tool.name for tool in tools.tools] == [expected_tool],
                                    "Unexpected native auth authority")
                            if wire is None:
                                result = await client.call_tool(expected_tool, {})
                                require(not result.is_error and result.structured_content == {"principal": principal},
                                        "Incorrect server-mapped subject")
                            else:
                                async def invoke(content, expected):
                                    result = await client.call_tool(expected_tool, {
                                        "content": content, "idempotency_key": "shared-key"})
                                    value = result.structured_content
                                    require(not result.is_error and isinstance(value, dict)
                                            and value["status"] == expected, "Unexpected mission result")
                                    return value
                                content = "native-" + principal
                                first = await invoke(content, 202)
                                repeated = await invoke(content, 202)
                                changed = await invoke("changed-" + content, 409)
                                require(not first["idempotent_replay"] and repeated["idempotent_replay"]
                                        and first["task_id"] == repeated["task_id"]
                                        and set(changed) == {"status"}, "Mission replay or conflict failed")
                                mission_ids.append(first["task_id"])
                grants.pop(hashlib.sha256(one.encode()).hexdigest())
                await denied(one, 401)
                expected_calls = (["fixture-mission-one", "fixture-mission-two"] if wire is None
                                  else ["fixture-mission-one"] * 3 + ["fixture-mission-two"] * 3)
                require(calls == expected_calls, "Unexpected native auth tool invocation count")
                if wire is not None:
                    require(len(set(mission_ids)) == 2, "Subject ownership collapsed")
        finally:
            service.should_exit = True
            await asyncio.wait_for(task, timeout=5)
        require(task.done() and not task.cancelled(), "Native auth listener shutdown incomplete")
    print(json.dumps({"scope": "ISOLATED_NATIVE_MCP_RESOURCE_AUTH", "sdk": SDK,
                      "protected_resource_metadata": True, "bearer_challenge": True,
                      "wrong_audience_issuer_expired_unknown_subject_denied": True,
                      "missing_scope_denied": True, "revoked_token_denied": True,
                      "server_mapped_subjects": 2, "forged_identity_ignored": True,
                      "external_issuer": False, "oauth_exchange": False,
                      "native_guarded_mission_wire": wire is not None,
                      "native_mcp_loopback_tls": wire is not None,
                      "native_tls_untrusted_and_wrong_hostname_denied": wire is not None,
                      "native_tls_trust_scope": "DISPOSABLE_SELF_SIGNED" if wire is not None else None,
                      "production": False}))


async def qualify_raw_stdio():
    """Legacy JSON-RPC wire client using only stdlib transport, not MCP Client."""
    _, validate_receipt = execution_imports()
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", str(Path(__file__).resolve()), "--execution-fixture",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        limit=262144,
    )
    sequence = 0

    async def send(message):
        process.stdin.write((json.dumps(message, allow_nan=False) + "\n").encode("utf-8"))
        await process.stdin.drain()

    async def request(method, params):
        nonlocal sequence
        sequence += 1
        await send({"jsonrpc": "2.0", "id": sequence, "method": method, "params": params})
        raw = await process.stdout.readline()
        require(raw and len(raw) <= 262144, "Missing or oversized wire response")
        response = json.loads(raw)
        require(response.get("jsonrpc") == "2.0" and response.get("id") == sequence,
                "Unexpected JSON-RPC response identity")
        require(("result" in response) != ("error" in response), "Ambiguous response")
        return response

    def result(response):
        require("result" in response and isinstance(response["result"], dict),
                "Expected successful result")
        return response["result"]

    async def invoke(quantity, units):
        response = result(await request("tools/call", {
            "name": "calculate_batch_capacity",
            "arguments": {"quantity": str(quantity), "units_per_batch": str(units)},
        }))
        require(not response.get("isError", False), "Execution tool returned error")
        data = response["structuredContent"]
        batches = -(-quantity // units)
        expected = {"quantity": quantity, "units_per_batch": units,
                    "batches": batches, "unused_capacity": batches * units - quantity}
        require(data["result"] == expected, "Incorrect wire result")
        receipt = data["receipt"]
        require(validate_receipt(receipt)["verdict"] == "VALID", "Invalid receipt")
        envelope = receipt["envelope"]
        require(envelope["verification"]["state"] == "PARTIAL" and receipt["signature"] is None,
                "Unexpected verification authority")
        require(len(envelope["observations"]) == 1
                and envelope["observations"][0]["value"] == expected, "Receipt/result mismatch")
        changed = copy.deepcopy(receipt)
        changed["envelope"]["observations"][0]["value"]["batches"] += 1
        require(validate_receipt(changed)["verdict"] == "INVALID", "Tampering not detected")
        return envelope["action_id"]

    try:
        async with asyncio.timeout(20):
            initialized = result(await request("initialize", {
                "protocolVersion": "2025-11-25", "capabilities": {},
                "clientInfo": {"name": "orqevia-stdlib-wire-probe", "version": "1"},
            }))
            require(initialized["protocolVersion"] == "2025-11-25", "Wrong wire protocol")
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            listing = result(await request("tools/list", {}))
            require([tool["name"] for tool in listing["tools"]] == ["calculate_batch_capacity"]
                    and not listing.get("nextCursor"), "Unexpected tool inventory")
            first = await invoke(800, 70)
            for name, arguments in (
                ("calculate_batch_capacity", {"quantity": "0", "units_per_batch": "70"}),
                ("not_registered", {}),
            ):
                denied = await request("tools/call", {"name": name, "arguments": arguments})
                if "error" in denied:
                    require(denied["error"]["code"] == -32602, "Unexpected denial code")
                else:
                    require(result(denied).get("isError") is True, "Invalid call succeeded")
            second = await invoke(1, 100000)
            require(first != second, "Action identity reused")
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=3)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise RuntimeError("Wire fixture failed to close")
    require(process.returncode == 0, "Wire fixture exited unsuccessfully")
    print(json.dumps({"scope": "ISOLATED_STDLIB_LEGACY_WIRE_ONLY",
                      "protocol": "2025-11-25", "successful_calls": 2,
                      "invalid_and_unknown_denied": True, "tampering_denied": True,
                      "recovery": True, "client_sdk_used": False}))


async def qualify_stdio_execution():
    observations = await qualify_execution()
    await qualify_raw_stdio()
    print(json.dumps({"scope": "ISOLATED_ORQEVIA_SYNTHETIC_EXECUTION_MCP_ONLY",
                      "sdk": SDK, "observations": observations}))


if __name__ == "__main__":
    require(version("mcp") == SDK, "Unreviewed SDK version")
    if sys.argv[1:] == ["--fixture"]:
        serve()
    elif sys.argv[1:] == ["--execution-fixture"]:
        serve_execution()
    elif sys.argv[1:] == ["--execution-probe"]:
        asyncio.run(qualify_stdio_execution())
    elif sys.argv[1:] == ["--http-probe"]:
        asyncio.run(qualify_http())
    elif sys.argv[1:] == ["--authenticated-http-probe"]:
        asyncio.run(qualify_http(authenticated=True))
    elif sys.argv[1:] == ["--native-resource-auth-probe"]:
        asyncio.run(qualify_native_resource_auth())
    elif len(sys.argv) == 3 and sys.argv[1] == "--native-guarded-mission-probe":
        with socket.socket(fileno=int(sys.argv[2])) as channel:
            channel.settimeout(10)
            with channel.makefile("rwb") as wire:
                asyncio.run(qualify_native_resource_auth(wire))
    elif len(sys.argv) == 1:
        asyncio.run(qualify())
    else:
        raise SystemExit("No arbitrary executable, server URL, or tool arguments accepted.")
