"""REL-MCP-2-0-12 M2: `memory_audit_verify` is served by the hosted server and keeps the service's answers.

Wire level: the production hosted ASGI app, a real MCP session and JSON-RPC ``tools/call``. Only svc-api is stood in
(``httpx.request`` in the remote backend). The Enterprise gate stays in the service: a 402 is a refusal, never a
verdict; a partial page is never a whole-workspace verdict; a 5xx says no verdict and leaks nothing.
"""

from __future__ import annotations

import httpx
import pytest

from smartmemory_mcp.hosted.identity import set_hosted_mode
from smartmemory_mcp.tools.audit_tools import ENTERPRISE_REFUSAL

from .test_hosted_tools_allowlist import _Harness, _text

REMOTE_HTTPX = "smartmemory_mcp.backends.remote.httpx.request"
SENTINEL = "INTERNAL_AUDIT_SENTINEL"


@pytest.fixture(autouse=True)
def _hosted_mode_off_after():
    yield
    set_hosted_mode(False)


def _call(monkeypatch, status, body, arguments=None):
    seen = []

    def fake(method, url, **kwargs):
        seen.append((method, httpx.URL(url).path, dict(kwargs.get("headers") or {}), kwargs.get("params")))
        return httpx.Response(status, json=body, request=httpx.Request(method, url))

    harness = _Harness()
    monkeypatch.setattr(REMOTE_HTTPX, fake)

    async def run(client):
        session = await harness.session(client)
        return await harness.call(client, session, "memory_audit_verify", arguments or {})

    return harness.run(run), [s for s in seen if s[1] == "/memory/audit/verify"]


def test_402_is_the_enterprise_refusal_and_no_verdict(monkeypatch):
    result, calls = _call(monkeypatch, 402, {"detail": "Enterprise plan required"})
    text = _text(result)
    assert ENTERPRISE_REFUSAL in text
    assert "VERIFIED" not in text
    assert len(calls) == 1 and calls[0][0].upper() == "GET"


def test_partial_page_is_not_a_whole_workspace_verdict(monkeypatch):
    body = {"mode": "workspace", "state": "verified", "items_checked": 100, "items_total": 412, "item_offset": 0}
    result, calls = _call(monkeypatch, 200, body, {"item_limit": 100})
    text = _text(result)
    assert "PARTIAL" in text and "100 of 412" in text
    assert calls[0][3] == {"item_limit": 100, "item_offset": 0}


def test_a_5xx_says_no_verdict_and_withholds_the_body(monkeypatch):
    result, _ = _call(monkeypatch, 503, {"detail": SENTINEL})
    text = _text(result)
    assert "No verdict was computed" in text
    assert SENTINEL not in text


def test_the_call_carries_the_sessions_workspace(monkeypatch):
    _, calls = _call(monkeypatch, 200, {"mode": "workspace", "state": "verified", "items_checked": 1, "items_total": 1})
    headers = {k.lower(): v for k, v in calls[0][2].items()}
    assert headers.get("x-workspace-id"), headers
