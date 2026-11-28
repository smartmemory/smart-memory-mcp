"""Hosted error replies carry no upstream or internal detail (MCP-HOSTED-DECISION-TOOLS-REST-1 review r1 MEDIUM 2).

Wire level: the production hosted ASGI app, a real MCP session and JSON-RPC ``tools/call``. Only svc-api is stood in
(``httpx.request`` in the remote backend). A sentinel is planted in what svc-api or the tool code would leak; it must
never reach the MCP reply. The deliberate refusals (not found, not owner, a 4xx the route words) still read as before.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from smartmemory_mcp.hosted.backend import HostedRemoteBackend
from smartmemory_mcp.hosted.identity import set_hosted_mode

from .test_hosted_tools_allowlist import SMOKE_CALLS, _Harness, _text

SENTINEL = "INTERNAL_FIXR1_SENTINEL"
REMOTE_HTTPX = "smartmemory_mcp.backends.remote.httpx.request"


@pytest.fixture(autouse=True)
def _hosted_mode_off_after():
    yield
    set_hosted_mode(False)


def _answer(status: int, body: Any):
    def fake(method, url, **kwargs):
        return httpx.Response(status, json=body, request=httpx.Request(method, url))

    return fake


def _calls(monkeypatch, fake, calls) -> list[tuple[str, dict, dict]]:
    harness = _Harness()
    monkeypatch.setattr(REMOTE_HTTPX, fake)

    async def body(client):
        session = await harness.session(client)
        return [(n, a, await harness.call(client, session, n, a)) for n, a in calls]

    return harness.run(body)


# --- 1. Upstream failures, every hosted tool ------------------------------------------------------------------------


def test_a_5xx_body_never_reaches_the_client_from_any_hosted_tool(monkeypatch) -> None:
    results = _calls(monkeypatch, _answer(500, {"detail": SENTINEL}), SMOKE_CALLS)
    leaked = [(n, a) for n, a, r in results if SENTINEL in _text(r)]
    assert leaked == [], leaked
    retract = next(r for n, _, r in results if n == "decision_retract")
    assert retract.get("isError") is True and "details withheld" in _text(retract), (
        retract
    )


def test_a_failed_request_text_never_reaches_the_client_from_any_hosted_tool(
    monkeypatch,
) -> None:
    def broken(method, url, **kwargs):
        raise httpx.ReadError(f"{SENTINEL} at http://internal-api:9001")

    results = _calls(monkeypatch, broken, SMOKE_CALLS)
    leaked = [
        (n, a)
        for n, a, r in results
        if SENTINEL in _text(r) or "internal-api" in _text(r)
    ]
    assert leaked == [], leaked


def test_an_unexpected_exception_in_tool_code_is_masked(monkeypatch) -> None:
    def boom(self, decision_id, reason):
        raise KeyError(f"{SENTINEL} payload")

    monkeypatch.setattr(HostedRemoteBackend, "decision_retract", boom)
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(200, {}),
        [("decision_retract", {"decision_id": "d-1", "reason": "r"})],
    )
    assert result.get("isError") is True, result
    assert SENTINEL not in _text(result) and "decision_retract" in _text(result), result


# --- 2. Deliberate refusals still read as before ---------------------------------------------------------------------


def test_a_route_worded_4xx_refusal_still_reaches_the_client(monkeypatch) -> None:
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(409, {"detail": "Decision is already retracted"}),
        [("decision_retract", {"decision_id": "d-1", "reason": "r"})],
    )
    assert result.get("isError") is True and "already retracted" in _text(result), (
        result
    )


def test_not_found_and_not_owner_refusals_are_unchanged(monkeypatch) -> None:
    def fake(method, url, **kwargs):
        if url.endswith("/restore"):
            detail = {
                "code": "not_owner",
                "message": "Only the decision's own owner can restore it",
            }
            return httpx.Response(
                403, json={"detail": detail}, request=httpx.Request(method, url)
            )
        return httpx.Response(
            404, json={"detail": "not found"}, request=httpx.Request(method, url)
        )

    results = _calls(
        monkeypatch,
        fake,
        [
            ("decision_restore", {"decision_id": "d-1", "reason": "r"}),
            ("decision_retract", {"decision_id": "d-1", "reason": "r"}),
        ],
    )
    restore, retract = (_text(r) for _, _, r in results)
    assert restore.startswith(
        "Restore refused (not_owner): Only the decision's own owner"
    ), restore
    assert retract == "Decision not found: d-1", retract
