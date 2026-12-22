"""BUG-MCP-REVIEW-MEDIUMS-1: one test per MEDIUM of the whole-code review (M1-M4)."""

import asyncio

import httpx
import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from smartmemory_mcp.backends import remote
from smartmemory_mcp.hosted.ratelimit import (
    REGISTER_PER_IP_PER_HOUR,
    HostedRateLimit,
)
from smartmemory_mcp.tools import dev_tools, portability_tools

from ._hosted_fixtures import hosted_config


def _backend():
    backend = remote.RemoteBackend(api_url="https://api.test", api_key="k", team_id="w")
    backend._session["_bootstrapped"] = True
    return backend


def test_m1_a_failed_export_keeps_the_previous_backup(tmp_path, monkeypatch):
    class Body(httpx.SyncByteStream):
        def __iter__(self):
            yield b"partial"
            raise httpx.ReadError("dropped")

    def answer(status):
        def stream(method, url, **kwargs):
            client = httpx.Client(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(status, stream=Body())
                )
            )
            return client.stream(method, url)

        return stream

    backup = tmp_path / "backup.tar.gz"
    for status, error in ((200, httpx.ReadError), (401, Exception)):
        backup.write_bytes(b"old backup")
        monkeypatch.setattr(remote.httpx, "stream", answer(status))
        with pytest.raises(error):
            _backend().export_okf(str(backup))
        assert backup.read_bytes() == b"old backup"
        assert list(tmp_path.iterdir()) == [backup]

    # The local archive writer is the same class: it must not truncate before it has a whole archive.
    bundle = tmp_path / "bundle"
    bundle.mkdir()

    def broken_add(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(portability_tools.tarfile.TarFile, "add", broken_add)
    with pytest.raises(OSError):
        portability_tools._archive_bundle(bundle, backup)
    assert backup.read_bytes() == b"old backup"
    assert sorted(tmp_path.iterdir()) == [backup, bundle]


def test_m2_one_caller_cannot_use_up_the_shared_registration_budget():
    async def ok(request):
        return PlainTextResponse("ok")

    now = [1000.0]
    app = Starlette(routes=[Route("/register", ok, methods=["POST"])])
    app.add_middleware(
        HostedRateLimit, config=hosted_config(trust_proxy=True), clock=lambda: now[0]
    )

    async def run():
        transport = httpx.ASGITransport(app=app, client=("10.0.0.1", 1))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://mcp.test"
        ) as client:
            admitted = 0
            for index in range(300):
                if index % 10 == 0:
                    now[0] += 61 if index < 100 else 0
                # The caller varies what it sends; the proxy appends the real peer last.
                sent = {"X-Forwarded-For": f"198.51.100.{index % 250}, 203.0.113.7"}
                admitted += (
                    await client.post("/register", headers=sent)
                ).status_code == 200
            other = await client.post(
                "/register", headers={"X-Forwarded-For": "203.0.113.8"}
            )
            return admitted, other.status_code

    admitted, other = asyncio.run(run())
    assert admitted <= REGISTER_PER_IP_PER_HOUR
    assert other == 200


def test_m3_a_lost_write_reply_is_unknown_not_failed(monkeypatch):
    def lost(method, url, **kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(remote.httpx, "request", lost)
    backend = _backend()
    writes = [
        lambda: backend.ingest_with_receipt("note"),
        lambda: backend.supersede("id1", "new", "why"),
        lambda: backend.ingest_conversation_sync([{"role": "user", "content": "x"}]),
        lambda: backend.ingest_document("https://example.com/a"),
        lambda: backend.decision_create_pending("d", []),
    ]
    for write in writes:
        with pytest.raises(remote.WriteOutcomeUnknown, match="before retrying"):
            write()
    # A gateway timeout is the same: the request reached the service.
    monkeypatch.setattr(
        remote.httpx,
        "request",
        lambda m, u, **k: httpx.Response(504, request=httpx.Request(m, u)),
    )
    with pytest.raises(remote.WriteOutcomeUnknown):
        backend.ingest("note")
    # Reads keep their error result: nothing could have been stored.
    monkeypatch.setattr(remote.httpx, "request", lost)
    assert "error" in backend.request("POST", "/memory/recall/pack", json={})
    assert "error" in backend.request("GET", "/memory/list")


def test_m4_dev_tools_report_errors_and_keep_metadata(monkeypatch):
    class MCP:
        tools: dict = {}

        def tool(self, **kwargs):
            return lambda fn: self.tools.setdefault(fn.__name__, fn)

    dev_tools.register(MCP())
    sent = []
    reply = {"error": "API error 500: boom"}

    class Backend:
        def ingest(self, content, memory_type, **kwargs):
            sent.append(kwargs.get("metadata") or {})
            return reply

    monkeypatch.setattr(dev_tools, "get_backend", lambda: Backend())

    def session():
        return MCP.tools["dev_save_session"](
            summary="s", next_steps=["ship it"], tags=["t"]
        )

    def friction():
        return MCP.tools["dev_log_friction"](description="d", category="tool_failure")

    for out in (session(), friction()):
        assert "NOT saved" in out and "boom" in out
    assert sent[0]["next_steps"] == ["ship it"] and sent[0]["tags"] == [
        "t",
        "dev-session",
    ]
    assert sent[0]["recorded_at"] and sent[1]["category"] == "tool_failure"

    reply = {"status": "ok"}
    assert "not confirmed" in session()
    reply = {"item_id": "abc"}
    assert session().startswith("Session saved: abc")
