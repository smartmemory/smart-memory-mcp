"""Google Chat MCP (MCP-GOOGLE-CHAT-CONNECTOR-1): stubbed Chat API, no network, no real tokens.

Checks the mechanism: each tool call carries the CALLER's own token to the right Chat API path,
off-domain and unsigned callers are refused before any call, bad names never reach a URL, and the
send tools are on by default and gone when switched off.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastmcp import Client, FastMCP

from smartmemory_mcp.gchat import server as gserver
from smartmemory_mcp.gchat.config import GChatConfig

ENV = {
    "MCP_PUBLIC_BASE_URL": "https://mcp.example.test/gchat",
    "GCHAT_MCP_GOOGLE_CLIENT_ID": "cid",
    "GCHAT_MCP_GOOGLE_CLIENT_SECRET": "csecret",
    "MCP_JWT_SIGNING_KEY": "k" * 32,
    "MCP_STATE_ENCRYPTION_KEY": "x" * 44,
    "MCP_REDIS_URL": "redis://127.0.0.1:1/2",
    "GCHAT_API_BASE": "https://chat.stub.test",
}


def _cfg(**extra) -> GChatConfig:
    return GChatConfig.from_env({**ENV, **extra})


class Stub:
    """Records every request; answers from a small canned table."""

    def __init__(self):
        self.calls: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path == "/v1/spaces":
            return httpx.Response(200, json={"spaces": [
                {"name": "spaces/AAA", "spaceType": "SPACE", "displayName": "Team"},
                {"name": "spaces/BBB", "spaceType": "DIRECT_MESSAGE"},
            ]})
        if path.endswith("/messages") and request.method == "GET":
            space = path.split("/")[3]
            return httpx.Response(200, json={"messages": [
                {"name": f"spaces/{space}/messages/m1", "text": "ship the release",
                 "createTime": "2026-12-01T00:00:00Z", "thread": {"name": f"spaces/{space}/threads/t1"}},
                {"name": f"spaces/{space}/messages/m2", "text": "lunch?", "createTime": "2026-12-01T01:00:00Z"},
            ]})
        if path.endswith("/members"):
            return httpx.Response(200, json={"memberships": [{"member": {"displayName": "A", "type": "HUMAN"}, "role": "ROLE_MEMBER"}]})
        if path.endswith("/messages") and request.method == "POST":
            return httpx.Response(200, json={"name": path[4:] + "/new1"})
        if path.endswith("/reactions"):
            return httpx.Response(200, json={"name": path[4:] + "/r1"})
        if "/messages/" in path:
            return httpx.Response(200, json={"name": path[4:], "text": "one"})
        return httpx.Response(404, json={"error": {"message": "not found"}})


def _token(email="user@smartmemory.ai", verified=True, token="user-token-1"):
    return SimpleNamespace(token=token, claims={"email": email, "email_verified": verified})


def _server(cfg, stub, monkeypatch, token):
    monkeypatch.setattr(gserver, "get_access_token", lambda: token)
    mcp = FastMCP("t")
    gserver.register_tools(mcp, cfg, transport=httpx.MockTransport(stub))
    return mcp


def _call(mcp, name, args):
    async def go():
        async with Client(mcp) as c:
            try:
                res = await c.call_tool(name, args)
                return False, res.content[0].text
            except Exception as exc:  # ToolError surfaces as a client error
                return True, str(exc)
    return asyncio.run(go())


def _tools(mcp):
    async def go():
        async with Client(mcp) as c:
            return sorted(t.name for t in await c.list_tools())
    return asyncio.run(go())


READ = ["gchat_get_message", "gchat_list_members", "gchat_list_messages", "gchat_list_spaces", "gchat_search_messages"]
SEND = ["gchat_add_reaction", "gchat_reply_in_thread", "gchat_send_message"]


def test_send_tools_on_by_default_and_switchable_off(monkeypatch):
    stub = Stub()
    assert _cfg().allow_send is True
    assert _tools(_server(_cfg(), stub, monkeypatch, _token())) == sorted(READ + SEND)
    off = _cfg(GCHAT_MCP_ALLOW_SEND="off")
    assert off.allow_send is False
    assert _tools(_server(off, stub, monkeypatch, _token())) == READ
    assert not any("messages.create" in s or "reactions" in s for s in gserver.scopes_for(off))
    with pytest.raises(RuntimeError):
        _cfg(GCHAT_MCP_ALLOW_SEND="maybe")


def test_read_uses_callers_own_token_and_path(monkeypatch):
    stub = Stub()
    mcp = _server(_cfg(), stub, monkeypatch, _token(token="tok-alice"))
    err, text = _call(mcp, "gchat_list_spaces", {})
    assert not err and "spaces/AAA" in text and "2 spaces" in text
    err, text = _call(mcp, "gchat_list_messages", {"space": "spaces/AAA", "start": "2026-12-01T00:00:00Z",
                                                   "thread": "spaces/AAA/threads/t1"})
    assert not err and "2 messages" in text
    req = stub.calls[-1]
    assert req.headers["authorization"] == "Bearer tok-alice"
    assert req.url.path == "/v1/spaces/AAA/messages"
    flt = req.url.params["filter"]
    assert 'createTime > "2026-12-01T00:00:00Z"' in flt and "thread.name = spaces/AAA/threads/t1" in flt
    err, text = _call(mcp, "gchat_list_members", {"space": "spaces/AAA"})
    assert not err and "1 members" in text


def test_refuses_off_domain_unverified_and_unsigned_before_any_call(monkeypatch):
    for tok in (_token(email="x@evil.example"), _token(verified=False), None, _token(email="")):
        stub = Stub()
        err, text = _call(_server(_cfg(), stub, monkeypatch, tok), "gchat_list_spaces", {})
        assert err and "Unauthorized" in text
        assert stub.calls == []


@pytest.mark.parametrize("args", [
    {"space": "spaces/AAA/../../x"},
    {"space": "https://evil.example/x"},
    {"space": "spaces/AAA", "start": 'x" OR createTime > "0'},
    {"space": "spaces/AAA", "thread": "spaces/BBB/threads/t1"},
])
def test_bad_names_and_filters_never_reach_the_api(monkeypatch, args):
    stub = Stub()
    err, _ = _call(_server(_cfg(), stub, monkeypatch, _token()), "gchat_list_messages", args)
    assert err and stub.calls == []


def test_search_scans_spaces_and_reports_scope(monkeypatch):
    stub = Stub()
    err, text = _call(_server(_cfg(), stub, monkeypatch, _token()), "gchat_search_messages", {"text": "RELEASE"})
    assert not err
    assert text.startswith("Scanned 4 messages in 2 of 2 spaces")
    assert "2 messages:" in text and "lunch" not in text


def test_send_reply_react_post_as_user(monkeypatch):
    stub = Stub()
    mcp = _server(_cfg(), stub, monkeypatch, _token(token="tok-bob"))
    err, text = _call(mcp, "gchat_send_message", {"space": "spaces/AAA", "text": "hi"})
    assert not err and text.startswith("Sent: spaces/AAA/messages/")
    req = stub.calls[-1]
    assert req.method == "POST" and req.headers["authorization"] == "Bearer tok-bob"
    assert json.loads(req.content) == {"text": "hi"}

    err, text = _call(mcp, "gchat_reply_in_thread", {"thread": "spaces/AAA/threads/t1", "text": "yes"})
    assert not err
    req = stub.calls[-1]
    assert req.url.path == "/v1/spaces/AAA/messages"
    assert json.loads(req.content)["thread"] == {"name": "spaces/AAA/threads/t1"}
    assert req.url.params["messageReplyOption"] == "REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD"

    err, text = _call(mcp, "gchat_add_reaction", {"message": "spaces/AAA/messages/m1", "emoji": "\U0001F44D"})
    assert not err and text.startswith("Reacted:")
    req = stub.calls[-1]
    assert req.url.path == "/v1/spaces/AAA/messages/m1/reactions"
    assert json.loads(req.content) == {"emoji": {"unicode": "\U0001F44D"}}

    n = len(stub.calls)
    for name, args in (("gchat_send_message", {"space": "spaces/AAA", "text": "  "}),
                       ("gchat_reply_in_thread", {"thread": "spaces/AAA/x", "text": "hi"}),
                       ("gchat_add_reaction", {"message": "spaces/AAA/messages/m1", "emoji": "a b"})):
        assert _call(mcp, name, args)[0]
    assert len(stub.calls) == n


def test_api_error_is_reported_not_swallowed(monkeypatch, caplog):
    def deny(request):
        return httpx.Response(403, json={"error": {"message": "PERMISSION_DENIED"}})
    monkeypatch.setattr(gserver, "get_access_token", lambda: _token())
    mcp = FastMCP("t")
    gserver.register_tools(mcp, _cfg(), transport=httpx.MockTransport(deny))
    with caplog.at_level("WARNING"):
        err, text = _call(mcp, "gchat_list_spaces", {})
    assert err and "403" in text
    assert any("lost=spaces.list" in r.message for r in caplog.records)


def test_served_app_mounts_mcp_and_oauth_discovery():
    from cryptography.fernet import Fernet
    from key_value.aio.stores.memory import MemoryStore

    cfg = _cfg(MCP_STATE_ENCRYPTION_KEY=Fernet.generate_key().decode())
    app = gserver.gchat_asgi_app(cfg, redis_store=MemoryStore())
    paths = {getattr(r, "path", "") for r in app.router.routes}
    assert "/mcp" in paths
    assert "/.well-known/oauth-authorization-server/gchat" in paths
    assert "/auth/callback" in paths


# Review r1 fixes (review-codex-r1.md H1, M1, M2, L1) -------------------------------------
def test_r1_missing_or_odd_email_verified_is_refused(monkeypatch):
    for verified in (None, "", "yes", 1):
        stub = Stub()
        tok = SimpleNamespace(token="t", claims={"email": "u@smartmemory.ai", "email_verified": verified})
        err, text = _call(_server(_cfg(), stub, monkeypatch, tok), "gchat_list_spaces", {})
        assert err and "Unauthorized" in text and stub.calls == []
    assert gserver.check_identity({"email": "u@smartmemory.ai", "email_verified": "true"}, ("smartmemory.ai",))


@pytest.mark.parametrize("tool,args", [
    ("gchat_get_message", {"name": "spaces/AAA/messages/.."}),
    ("gchat_get_message", {"name": "spaces/AAA/messages/."}),
    ("gchat_add_reaction", {"message": "spaces/AAA/messages/..", "emoji": "\U0001F44D"}),
])
def test_r1_dot_segments_never_reach_the_api(monkeypatch, tool, args):
    stub = Stub()
    err, _ = _call(_server(_cfg(), stub, monkeypatch, _token()), tool, args)
    assert err and stub.calls == []


def test_r1_unreadable_body_is_an_error_with_warning(monkeypatch, caplog):
    monkeypatch.setattr(gserver, "get_access_token", lambda: _token())
    mcp = FastMCP("t")
    gserver.register_tools(mcp, _cfg(), transport=httpx.MockTransport(lambda r: httpx.Response(200, text="not-json")))
    with caplog.at_level("WARNING"):
        err, _ = _call(mcp, "gchat_list_spaces", {})
    assert err
    assert any("lost=spaces.list" in r.message and "bad_response_body" in r.message for r in caplog.records)


def test_r1_logging_hides_http_urls_and_redacts_tokens():
    import io
    import logging

    root = logging.getLogger()
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    root.addHandler(handler)
    try:
        gserver.configure_logging()
        assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
        assert logging.getLogger("httpx2").getEffectiveLevel() >= logging.WARNING
        logging.getLogger("other").warning("GET https://oauth2.googleapis.com/tokeninfo?access_token=%s", "ya29.SECRET")
        out = buf.getvalue()
        assert "ya29.SECRET" not in out and "access_token=[redacted]" in out
    finally:
        root.removeHandler(handler)
