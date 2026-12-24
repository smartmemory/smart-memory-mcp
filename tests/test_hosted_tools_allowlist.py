"""The hosted tool surface is an exact, audited allowlist (S5, design.md §4).

Three guarantees, each of which has failed somewhere before:
  1. The advertised set is EXACTLY the literal — a tool added to a shared module
     is hidden hosted by default, not exposed by default (round 2, finding 3).
  2. No hosted tool takes a filesystem path — the container's disk is shared by
     every tenant.
  3. Every advertised tool actually WORKS against a remote backend. A tool that
     needs `_mem`, raises NotImplementedError, or imports `smartmemory` core is
     a broken advertisement, so each one is smoke-called for real, once per
     optional-argument branch (round 2, finding 8).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest

from smartmemory_mcp.hosted import identity as hosted_identity
from smartmemory_mcp.hosted.exchange import ExchangeCache
from smartmemory_mcp.hosted.server import build_hosted_server, hosted_asgi_app
from smartmemory_mcp.hosted.tools import (
    HOSTED_TOOLS,
    PATH_PARAMETER_NAMES,
    STORED_SELECTOR_PARAMETERS,
)

from ._hosted_fixtures import (
    API_KEY,
    INITIALIZE_BODY,
    ME_PAYLOAD,
    RoutingSessionStore,
    auth_me_transport,
    hosted_config,
    mcp_headers,
    memory_store,
)

# Every name design.md §4 excludes, with the reason it was excluded. Listed
# explicitly so re-adding one is a deliberate act with a failing test attached.
EXCLUDED_TOOLS = (
    "login",  # hosted identity comes from the bearer, never a stored key
    "get_working_context",  # imports smartmemory.activation.score
    "memory_clear",  # destructive bulk
    "memory_search_advanced",  # reads backend._mem
    "agent_evaluation_get",  # reads backend._mem
    "reasoning_challenge",  # reads backend._mem
    "reasoning_resolve_conflict",  # reads backend._mem
    "reasoning_proof_tree",  # reads backend._mem
    "reasoning_fuzzy_confidence",  # reads backend._mem
    "reasoning_query",  # symbolic half needs graph.backend
    "reasoning_extract_trace",  # runs the core extractor + an LLM in-process
    "memory_export",  # filesystem path
    "memory_import",  # filesystem path
    "memory_migrate",  # filesystem path
    "code_index",  # filesystem directory
    "code_blame",  # filesystem path
    "code_read_transcript",  # filesystem path
    "memory_auto",  # writes local hook state
    "dev_save_session",  # filesystem paths
    "dev_load_context",  # filesystem paths
    "memory_get_violation_patterns",  # reads local rule files
    "memory_anchor_set",  # AnchorManager needs a core SmartMemory
    "memory_plan_create",  # PlanManager needs a core SmartMemory
    "memory_checkpoint_save",  # not offered hosted in the pilot (CONTINUITY-MCP-1)
    "memory_checkpoint_get",  # not offered hosted in the pilot (CONTINUITY-MCP-1)
    "pattern_query",  # REST-backed since SM-PATTERN-CRUD-1, not yet audited for hosted
    "pattern_create",  # catalog write, not yet audited for hosted (SM-PATTERN-CRUD-1)
    "pattern_retire",  # catalog write, not yet audited for hosted (SM-PATTERN-CRUD-1)
    "pattern_seed",  # reads the client's MEMORY.md directory (filesystem path)
    "peer_chat",  # parked remotely
    "transcript_search",  # local transcript store
    "memory_save_document",  # path-taking, not audited for hosted
    "decision_reinforce",  # held: core stores an unchecked evidence id (MCP-HOSTED-DECISION-TOOLS-REST-1 review r1)
    "decision_contradict",  # held: core stores an unchecked evidence id (MCP-HOSTED-DECISION-TOOLS-REST-1 review r1)
)

FORBIDDEN_RESULT_FRAGMENTS = (
    "not implemented",
    "requires _mem",
    "_mem",
    "smartmemory package",
    "not installed",
    "no module named",
    "importerror",
)

ITEM = {
    "item_id": "mem-1",
    "content": "The deploy runbook lives in the infra repo.",
    "memory_type": "semantic",
    "metadata": {"source": "test", "steps": []},
    "confidence": 0.9,
}


@pytest.fixture(autouse=True)
def _restore_hosted_mode():
    """`build_hosted_server` flips a process-global; put it back for other files."""
    before = hosted_identity.hosted_mode_enabled()
    try:
        yield
    finally:
        hosted_identity.set_hosted_mode(before)


# --- the fake svc-api -------------------------------------------------------------


def fake_svc_api(
    seen: list[tuple[str, str]] | None = None,
    *,
    revoked: tuple[str, ...] = (),
    team_headers: list[dict[str, str]] | None = None,
):
    """A minimal but valid svc-api for every route a hosted tool can reach.

    `revoked` workspaces answer 403 to any call whose `X-Workspace-Id` names them, as the real scope check does for a
    removed member (common `scope.py:501`); `team_headers` collects the headers of every `/memory/workspaces` call.
    """

    def handler(method: str, url: str, **kwargs: Any) -> httpx.Response:
        path = httpx.URL(url).path
        if seen is not None:
            seen.append((method, path))
        request = httpx.Request(method, url)

        def ok(body: Any, status: int = 200) -> httpx.Response:
            return httpx.Response(status, json=body, request=request)

        decision = {
            "decision_id": "dec-1",
            "content": "deploy decision",
            "decision_type": "inference",
            "confidence": 0.8,
        }
        if path in {
            "/memory/decisions/effects/preview",
            "/memory/decisions/dec-1/effects",
            "/memory/decisions/dec-2/effects",
        }:
            return ok({"counts": {"conflicts": 0, "replaced": 0, "to_review": 0}})
        if path == "/memory/audit/verify":  # REL-MCP-2-0-12 M2
            params = kwargs.get("params") or {}
            if params.get("item_id"):
                return ok({"mode": "item", "item_id": params["item_id"], "chain_verified": True})
            return ok({"mode": "workspace", "state": "verified", "items_checked": 3, "items_total": 3})
        if path == "/memory/decisions/create":
            return ok(decision)
        if path == "/memory/decisions":
            return ok({"decisions": [decision]})
        if path == "/memory/decisions/search":
            return ok({"decisions": [decision]})
        if path == "/memory/decisions/dec-1/supersede":
            return ok(
                {
                    "old_decision_id": "dec-1",
                    "new_decision_id": "dec-2",
                    "reason": "amend",
                }
            )
        # MCP-HOSTED-DECISION-TOOLS-REST-1: the decision actions, each on its own service route.
        if path == "/memory/decisions/dec-1/retract":
            return ok({"decision_id": "dec-1", "status": "retracted"})
        if path == "/memory/decisions/dec-1/restore":
            return ok(
                {
                    "decision_id": "dec-1",
                    "status": "active",
                    "replacement_decision_id": None,
                }
            )
        if path == "/memory/decisions/dec-1/reinforce":
            return ok(
                {"decision_id": "dec-1", "confidence": 0.85, "reinforcement_count": 1}
            )
        if path == "/memory/decisions/dec-1/contradict":
            return ok(
                {"decision_id": "dec-1", "confidence": 0.7, "contradiction_count": 1}
            )
        if path == "/memory/decisions/dec-1/evidence":
            return ok(
                {
                    "decision_id": "dec-1",
                    "evidence_id": "evn-1",
                    "evidence_ids": ["evn-1"],
                    "confidence": 0.8,
                }
            )
        if path == "/memory/evidence":
            return ok(
                {
                    "evidence_id": "evn-1",
                    "evidence_ref": "ev:0123456789abcdef",
                    "kind": "log",
                    "checked_at": "2026-11-27T10:05:00Z",
                }
            )
        if path == "/memory/decisions/dec-1/conflicts":
            return ok({"decision_id": "dec-1", "conflicts": [decision], "count": 1})
        if path == "/memory/decisions/pending/create":
            requirement = {
                "requirement_id": "req_1",
                "description": "sign-off",
                "requirement_type": "approval",
                "resolved": False,
            }
            return ok(
                {**decision, "status": "pending", "pending_requirements": [requirement]}
            )
        if path == "/memory/decisions/pending/dec-1/resolve":
            return ok({"resolved": True, "decision": decision})
        if path == "/memory/decisions/pending/dec-1/activate":
            return ok({"activated": True, "decision": decision})
        if path == "/memory/reasoning/reviews":
            return ok({"items": [], "status": "open", "limit": 50, "offset": 0})
        if path == "/memory/reasoning/reviews/conflict_1/settle":
            return ok(
                {
                    "id": "conflict_1",
                    "status": "resolved",
                    "conflict": {
                        "existing_item_id": "dec-1",
                        "existing_fact": "old",
                        "new_fact": "new",
                    },
                    "resolution_action": "keep_a",
                    "resolution_reason": "not approved",
                    "resolved_by": "user-1",
                    "application_status": "not_required",
                }
            )
        if path == "/memory/decisions/dec-1/provenance":
            return ok({"decision": decision, "evidence": []})
        if path == "/memory/decisions/dec-1":
            return ok(decision)
        if path == "/memory/ask":
            return ok(
                {
                    "answer": "Known answer",
                    "reasoning": "",
                    "evidence": [],
                    "relations": [],
                }
            )
        if path == "/memory/search":
            return httpx.Response(
                200,
                json={"results": [ITEM], "as_of_diagnostics": None},
                headers={"X-Search-Session-Id": "search:ws:abc"},
                request=request,
            )
        if path == "/memory/ingest":
            return ok({"item_id": "mem-1", "status": "ingested"})
        if path == "/memory/ingest/conversation":
            return ok(
                {"conversation_id": "conv-1", "chunks_ingested": 1, "chunks_failed": 0}
            )
        if path == "/memory/add":
            return ok({"item_id": "mem-1"})
        if path == "/memory/read-around":
            return ok({"items": [ITEM], "anchor": "mem-1"})
        if path == "/memory/recall/pack":
            return ok({"sections": [], "budget_tokens": 100, "tokens_used": 0})
        if path == "/memory/policy/bundle":
            return ok({"policies": [], "workflow": None})
        if path == "/memory/list":
            return ok({"items": [ITEM], "total": 1})
        if path == "/memory/by-metadata":
            return ok({"items": [ITEM], "total": 1})
        if path == "/memory/health":
            return ok({"total_items": 1, "items_by_type": {"semantic": 1}})
        if path == "/memory/result-feedback":
            return ok({"result_used_count": 1, "result_shown_count": 1})
        if path == "/memory/workspaces":
            sent = {k.lower(): v for k, v in (kwargs.get("headers") or {}).items()}
            if team_headers is not None:
                team_headers.append(sent)
            if sent.get("x-workspace-id") in revoked:
                return ok({"detail": "insufficient_team_permissions"}, 403)
            if (
                method == "POST"
            ):  # WS-POLICY-10 B: create_workspace, the caller's private workspace
                body = kwargs.get("json") or {}
                return ok({"workspace_id": "ws-new", "name": body.get("name")}, 201)
            return ok(
                {
                    "workspaces": [
                        {"workspace_id": "team-personal", "name": "Personal"},
                        {"workspace_id": "team-B"},
                    ]
                }
            )
        if path.startswith("/memory/code/"):
            return ok({"results": [], "total": 0, "files": [], "symbols": []})
        if "/recall-profile" in path:
            return ok({"agent_id": "agent-1", "recall_profile": {}})
        if path.endswith("/explain"):
            return ok({"item_id": "mem-1", "lineage": [], "witness": None})
        if path == "/auth/me":
            return ok(ME_PAYLOAD)
        if method == "DELETE":
            return httpx.Response(204, request=request)
        if method in ("PATCH", "PUT"):
            return ok({"updated": True, "item_id": "mem-1"})
        # A plain GET /memory/{item_id}
        return ok(ITEM)

    return handler


# --- the wire harness -------------------------------------------------------------


class _Harness:
    def __init__(self) -> None:
        self.cfg = hosted_config()
        self.seen: list[tuple[str, str]] = []
        # svc-api's routing record (switch_workspace saves the pick there, the middleware reads it back).
        self.routing = RoutingSessionStore()
        self.app = hosted_asgi_app(
            self.cfg,
            redis_store=memory_store(),
            exchange_cache=ExchangeCache(),
            api_transport=self.routing.transport(
                fallback=auth_me_transport().handle_request
            ),
        )

    def run(self, body):
        async def outer():
            async with (
                self.app.router.lifespan_context(self.app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=self.app),
                    base_url="https://mcp.test",
                ) as client,
            ):
                return await body(client)

        return anyio.run(outer)

    async def session(self, client: httpx.AsyncClient) -> str:
        response = await client.post(
            "/mcp", headers=mcp_headers(API_KEY), json=INITIALIZE_BODY
        )
        assert response.status_code == 200, response.text
        session_id = response.headers["mcp-session-id"]
        await client.post(
            "/mcp",
            headers={**mcp_headers(API_KEY), "mcp-session-id": session_id},
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        return session_id

    async def call(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await client.post(
            "/mcp",
            headers={**mcp_headers(API_KEY), "mcp-session-id": session_id},
            json={
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            },
        )
        assert response.status_code == 200, response.text
        payload = _decode(response)
        assert "result" in payload, payload
        return payload["result"]


def _decode(response: httpx.Response) -> dict[str, Any]:
    """Read one JSON-RPC message.

    `hosted_asgi_app` is the production app, so it answers with an SSE stream
    rather than a JSON body. Parsing that here keeps the tests on the object
    uvicorn serves instead of reconfiguring the server for the tests.
    """
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[len("data:") :].strip())
        raise AssertionError(f"no SSE data frame in: {response.text[:400]}")
    return response.json()


def _text(result: dict[str, Any]) -> str:
    content = result.get("content") or []
    return "\n".join(part.get("text", "") for part in content)


# --- 1. the exact surface ---------------------------------------------------------


def test_the_advertised_tools_are_exactly_the_allowlist() -> None:
    mcp = build_hosted_server(
        hosted_config(), redis_store=memory_store(), exchange_cache=ExchangeCache()
    )

    advertised = {tool.name for tool in asyncio.run(mcp.list_tools())}

    assert advertised == set(HOSTED_TOOLS)
    assert (
        len(advertised) == 50
    )  # REL-MCP-2-0-12 memory_audit_verify + SM-SCOPED-VALIDITY-1 six remote decision tools + DRIFT-V3-DHRUV-BOUNDARIES-1 memory_supersede + WS-POLICY-10 create_workspace + OUTREACH-MARIUS-HITL-SURFACE-1 p4 review_queue_list/settle + MCP-HOSTED-DECISION-TOOLS-REST-1 eight decision actions (reinforce/contradict held)


@pytest.mark.parametrize("name", EXCLUDED_TOOLS)
def test_every_excluded_tool_is_absent(name: str) -> None:
    mcp = build_hosted_server(
        hosted_config(), redis_store=memory_store(), exchange_cache=ExchangeCache()
    )

    advertised = {tool.name for tool in asyncio.run(mcp.list_tools())}

    assert name not in advertised
    assert name not in HOSTED_TOOLS


# --- 2. no filesystem paths -------------------------------------------------------


def test_no_hosted_tool_takes_a_filesystem_path() -> None:
    """Read off the LIVE schemas, so a new path-taking tool cannot slip in."""
    mcp = build_hosted_server(
        hosted_config(), redis_store=memory_store(), exchange_cache=ExchangeCache()
    )

    offenders: list[str] = []
    observed_selectors = set()
    assert STORED_SELECTOR_PARAMETERS == frozenset({("code_dependencies", "file_path")})
    for tool in asyncio.run(mcp.list_tools()):
        properties = (tool.parameters or {}).get("properties") or {}
        for parameter in properties:
            if (tool.name, parameter) in STORED_SELECTOR_PARAMETERS:
                observed_selectors.add((tool.name, parameter))
            elif parameter.lower() in PATH_PARAMETER_NAMES:
                offenders.append(f"{tool.name}({parameter})")

    assert observed_selectors == set(STORED_SELECTOR_PARAMETERS)
    assert offenders == [], (
        "hosted tools must not accept filesystem paths; the container disk is "
        f"shared by every tenant: {offenders}"
    )


# --- 3. every advertised tool actually works --------------------------------------

SMOKE_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("decision_create", {"content": "deploy decision"}),
    ("decision_effects", {"decision_id": "dec-1"}),
    ("decision_effects", {"text": "Move email."}),
    ("decision_get", {"decision_id": "dec-1"}),
    ("decision_list", {}),
    ("decision_search", {"topic": "deploy"}),
    (
        "decision_supersede",
        {"decision_id": "dec-1", "new_content": "new decision", "reason": "amend"},
    ),
    ("decision_provenance", {"decision_id": "dec-1"}),
    ("decision_history", {"decision_id": "dec-1"}),  # STUDIO-DECISION-VIEW-1 U5
    ("decision_sites", {"decision_id": "dec-1"}),  # STUDIO-DECISION-VIEW-1 U5
    # MCP-HOSTED-DECISION-TOOLS-REST-1
    ("decision_retract", {"decision_id": "dec-1", "reason": "dropped"}),
    ("decision_restore", {"decision_id": "dec-1", "reason": "mistake"}),
    ("decision_find_conflicts", {"decision_id": "dec-1"}),
    (
        "decision_link_evidence",
        {"decision_id": "dec-1", "evidence_id": "ev:0123456789abcdef"},
    ),
    ("evidence_record", {"record": {"id": "ev:0123456789abcdef"}}),
    (
        "decision_create_pending",
        {
            "content": "Open Cohort C",
            "requirements": [
                {"description": "sign-off", "requirement_type": "approval"}
            ],
        },
    ),
    (
        "decision_resolve_requirement",
        {"decision_id": "dec-1", "requirement_id": "req_1", "memory_id": "mem-1"},
    ),
    ("decision_try_activate", {"decision_id": "dec-1"}),
    ("review_queue_list", {}),  # OUTREACH-MARIUS-HITL-SURFACE-1 p4
    (
        "review_queue_settle",
        {"review_id": "conflict_1", "action": "keep_a", "reason": "not approved"},
    ),
    ("memory_search", {"query": "runbook"}),
    ("memory_search", {"query": "runbook", "memory_type": "semantic"}),
    ("memory_search", {"query": "runbook", "channel_weights": {"semantic": 1.0}}),
    ("memory_search", {"query": "runbook", "top_k": 3, "decompose": True}),
    ("memory_search", {"query": "runbook", "multi_hop": True, "max_hops": 2}),
    ("memory_search", {"query": "runbook", "as_of_date": "2026-01-01"}),
    ("memory_ask", {"question": "Where is the runbook?"}),
    ("memory_recall", {"query": "runbook"}),
    ("memory_recall", {"query": "runbook", "top_k": 3}),
    ("memory_save", {"content": "a note"}),
    ("memory_save", {"content": "a note", "memory_type": "episodic"}),
    ("memory_save", {"content": "a note", "memory_type": "pending"}),
    ("memory_get", {"item_id": "mem-1"}),
    ("memory_explain", {"memory_id": "mem-1"}),
    ("memory_audit_verify", {}),  # REL-MCP-2-0-12 M2
    ("memory_audit_verify", {"item_id": "mem-1"}),
    ("memory_update", {"item_id": "mem-1", "content": "changed"}),
    (
        "memory_supersede",
        {"item_id": "mem-1", "content": "new rule", "reason": "reversal"},
    ),
    (
        "memory_supersede",
        {
            "item_id": "mem-1",
            "content": "new rule",
            "reason": "reversal",
            "metadata": {"site": "all"},
            "valid_from": "2026-04-20T00:00:00Z",
        },
    ),
    ("memory_delete", {"item_id": "mem-1"}),
    ("memory_list", {}),
    ("memory_list", {"limit": 3}),
    ("memory_stats", {}),
    (
        "memory_save_conversation",
        {
            "turns": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "hello"},
            ]
        },
    ),
    (
        "memory_save_conversation",
        {
            "turns": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "hello"},
            ],
            "conversation_id": "s-1",
        },
    ),
    (
        "memory_save_conversation",
        {"turns": [{"role": "user", "content": "hi"}]},
    ),
    ("memory_search_by_metadata", {"metadata_key": "source", "metadata_value": "test"}),
    ("memory_recall_pack", {"budget_tokens": 500}),
    ("memory_recall_pack", {"budget_tokens": 500, "query": "runbook"}),
    ("memory_policy_bundle", {}),
    ("memory_policy_bundle", {"workflow": "deploy"}),
    ("memory_feedback", {"search_session_id": "search:ws:abc", "result_used": []}),
    ("read_around", {"item_id": "mem-1"}),
    (
        "code_upload",
        {
            "bundle": {
                "repo": "test_ingest_repo",
                "entities": [
                    {
                        "name": "main",
                        "entity_type": "function",
                        "file_path": "main.py",
                        "line_number": 1,
                    }
                ],
                "relations": [],
                "commit_hash": "test_ingest_commit",
            }
        },
    ),
    ("code_effects", {"repo": "test_fx_repo", "source_snapshot": "sha256:test"}),
    (
        "code_effects",
        {
            "repo": "test_fx_repo",
            "source_snapshot": "sha256:test",
            "limit": 5,
            "offset": 2,
        },
    ),
    ("code_search", {"query": "def main"}),
    ("code_search", {"query": "def main", "repo": "smart-memory-mcp", "limit": 5}),
    ("code_dead_code", {"repo": "smart-memory-mcp"}),
    ("code_dead_code", {"repo": "smart-memory-mcp", "exclude_decorators": "tool"}),
    (
        "code_dead_code",
        {
            "repo": "smart-memory-mcp",
            "include_exported": True,
            "production_only": True,
        },
    ),
    ("code_dependencies", {"entity_name": "main"}),
    ("code_dependencies", {"entity_name": "main", "direction": "in"}),
    ("agent_get_recall_profile", {"agent_id": "agent-1"}),
    (
        "agent_set_recall_profile",
        {"agent_id": "agent-1", "memory_type_weights": {"semantic": 1.0}},
    ),
    ("reasoning_query_traces", {"query": "why"}),
    ("whoami", {}),
    ("list_workspaces", {}),
    ("switch_workspace", {"workspace": "team-B"}),
    ("switch_team", {"team_id": "team-B"}),  # deprecated alias
    ("create_workspace", {"name": "Scratch"}),  # WS-POLICY-10 B
]


def _assert_usable(
    name: str, arguments: dict[str, Any], result: dict[str, Any]
) -> None:
    text = _text(result).lower()
    assert result.get("isError") is not True, (
        f"{name}{arguments} errored: {_text(result)}"
    )
    for fragment in FORBIDDEN_RESULT_FRAGMENTS:
        assert fragment not in text, (
            f"{name}{arguments} is advertised hosted but answered with "
            f"{fragment!r}: {_text(result)}"
        )


def test_every_advertised_tool_is_callable(monkeypatch) -> None:
    harness = _Harness()
    monkeypatch.setattr(
        "smartmemory_mcp.backends.remote.httpx.request", fake_svc_api(harness.seen)
    )

    async def body(client):
        session_id = await harness.session(client)
        results = {}
        for name, arguments in SMOKE_CALLS:
            results[(name, json.dumps(arguments, sort_keys=True))] = await harness.call(
                client, session_id, name, arguments
            )
        return results

    results = harness.run(body)

    for (name, raw_arguments), result in results.items():
        _assert_usable(name, json.loads(raw_arguments), result)

    # Every allowlisted tool must appear in the smoke list, or the guarantee is
    # only as good as the coverage.
    smoked = {name for name, _ in SMOKE_CALLS}
    assert smoked == set(HOSTED_TOOLS)


def test_memory_search_returns_the_mocked_content(monkeypatch) -> None:
    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", fake_svc_api())

    async def body(client):
        session_id = await harness.session(client)
        return await harness.call(client, session_id, "memory_search", {"query": "q"})

    result = harness.run(body)

    assert "deploy runbook" in _text(result)


def test_memory_recall_returns_a_useful_result(monkeypatch) -> None:
    """Not merely 'did not raise': the default branch must return real content."""
    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", fake_svc_api())

    async def body(client):
        session_id = await harness.session(client)
        return await harness.call(client, session_id, "memory_recall", {"query": "q"})

    result = harness.run(body)

    assert result.get("isError") is not True
    assert "deploy runbook" in _text(result)


# --- the explicit hosted refusals -------------------------------------------------


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("memory_search", {"query": "q", "cite": True}, "cite=True"),
        ("memory_recall", {"query": "q", "cite": True}, "cite=True"),
        ("memory_recall", {"query": "q", "session_id": "s-1"}, "session_id"),
    ],
)
def test_core_only_branches_are_refused_explicitly(
    monkeypatch, name: str, arguments: dict[str, Any], expected: str
) -> None:
    """Refused loudly, never silently downgraded (round 3, must-fix 5)."""
    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", fake_svc_api())

    async def body(client):
        session_id = await harness.session(client)
        return await harness.call(client, session_id, name, arguments)

    result = harness.run(body)

    assert result["isError"] is True
    text = _text(result)
    assert expected in text
    assert "not available on the hosted server" in text


# --- session tools ----------------------------------------------------------------


def test_whoami_reports_the_hosted_identity(monkeypatch) -> None:
    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", fake_svc_api())

    async def body(client):
        session_id = await harness.session(client)
        return await harness.call(client, session_id, "whoami")

    text = _text(harness.run(body))

    assert "dev@test.com" in text
    assert "tenant-1" in text
    assert "team-personal" in text
    assert "api_key" in text


# The switch tool and its deprecated alias, one row each (MCP-SWITCH-WORKSPACE-1).
SWITCH_TOOLS = [("switch_workspace", "workspace"), ("switch_team", "team_id")]


@pytest.mark.parametrize(("tool", "param"), SWITCH_TOOLS)
def test_switch_then_whoami_reflects_the_new_workspace(
    monkeypatch, tool, param
) -> None:
    harness = _Harness()
    monkeypatch.setattr(
        "smartmemory_mcp.backends.remote.httpx.request", fake_svc_api(harness.seen)
    )

    async def body(client):
        session_id = await harness.session(client)
        before = await harness.call(client, session_id, "whoami")
        switched = await harness.call(client, session_id, tool, {param: "team-B"})
        after = await harness.call(client, session_id, "whoami")
        return before, switched, after

    before, switched, after = harness.run(body)

    assert "team-personal" in _text(before)
    assert switched["isError"] is not True
    assert "team-B" in _text(switched)
    assert "team-B" in _text(after)
    # The membership check is a real API call, not a local guess.
    assert ("GET", "/memory/workspaces") in harness.seen


@pytest.mark.parametrize(("tool", "param"), SWITCH_TOOLS)
def test_switch_refuses_a_workspace_you_are_not_in(monkeypatch, tool, param) -> None:
    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", fake_svc_api())

    async def body(client):
        session_id = await harness.session(client)
        refused = await harness.call(
            client, session_id, tool, {param: "someone-elses-team"}
        )
        after = await harness.call(client, session_id, "whoami")
        return refused, after

    result, after = harness.run(body)

    assert result["isError"] is True
    assert "not a member" in _text(result)
    assert "Still using workspace: team-personal" in _text(result)
    assert "Workspace: team-personal" in _text(after)


@pytest.mark.parametrize(("tool", "param"), SWITCH_TOOLS)
def test_a_switched_workspace_reaches_svc_api_as_the_header(
    monkeypatch, tool, param
) -> None:
    headers_seen: list[str] = []

    def spy(method, url, **kwargs):
        headers_seen.append((kwargs.get("headers") or {}).get("X-Workspace-Id", ""))
        return fake_svc_api()(method, url, **kwargs)

    harness = _Harness()
    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", spy)

    async def body(client):
        session_id = await harness.session(client)
        await harness.call(client, session_id, tool, {param: "team-B"})
        headers_seen.clear()
        await harness.call(client, session_id, "memory_search", {"query": "q"})

    harness.run(body)

    assert headers_seen == ["team-B"]


# --- /health ----------------------------------------------------------------------


def test_health_is_served_without_authentication() -> None:
    harness = _Harness()

    async def body(client):
        return await client.get("/health")

    response = harness.run(body)

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "hosted"}


# --- the core-less degradation is audible -----------------------------------------


def test_a_missing_core_origin_filter_is_logged_not_swallowed(
    monkeypatch, caplog
) -> None:
    """The hosted wheel ships no `smartmemory` core, so the CORE-ORIGIN-1 tier
    filter cannot run. It is the only thing hiding tier-3 speculative items from
    a search (the service's SearchRequest carries no origin field), so skipping
    it must be audible — `except Exception: pass` is the exact shape this repo's
    no-silent-degradation rule forbids."""
    import logging

    from smartmemory_mcp.tools import memory_tools

    monkeypatch.setattr(memory_tools, "_ORIGIN_FILTER_WARNED", False)

    with caplog.at_level(logging.WARNING):
        memory_tools._warn_origin_filter_unavailable(
            ImportError("No module named 'smartmemory'")
        )
        memory_tools._warn_origin_filter_unavailable(ImportError("again"))

    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1, "the warning must fire once per process, not per search"
    message = warnings[0].getMessage()
    assert "NOT" in message and "origin tier" in message
    assert "speculative" in message


@pytest.mark.parametrize("key", ["directory", "path", "source_path"])
def test_code_upload_refuses_server_checkout_keys(key):
    from fastmcp import FastMCP

    from smartmemory_mcp.hosted.tools import _CapturingRegistrar, register_upload_tool

    registrar = _CapturingRegistrar(FastMCP("test_ingest_upload_paths"))
    register_upload_tool(registrar)
    bundle = {
        "repo": "test_ingest_repo",
        "entities": [
            {
                "name": "main",
                "entity_type": "function",
                "file_path": "main.py",
                "line_number": 1,
            }
        ],
        key: "/server/private/checkout",
    }
    with pytest.raises(ValueError, match="parsed bundle envelope"):
        registrar.captured["code_upload"].function(bundle)


def test_code_upload_takes_every_key_the_indexer_emits(tmp_path):
    """The allowed list is checked against a real bundle, with every optional key present."""
    indexer_module = pytest.importorskip("smartmemory.code.indexer")
    import subprocess

    from smartmemory_mcp.hosted.tools import CODE_BUNDLE_KEYS

    def git(*args):
        identity = ["-c", "user.name=test", "-c", "user.email=test@invalid.test"]
        run = subprocess.run(
            ["git", "-C", str(tmp_path), *identity, *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return run.stdout.strip()

    (tmp_path / "a.py").write_text("def a():\n    return 1\n")
    (tmp_path / "large.py").write_text("#" * (3 * 1024 * 1024))
    git("init", "-q")
    git("add", "a.py")
    git("commit", "-qm", "one")
    base = git("rev-parse", "HEAD")
    bundle, _ = indexer_module.CodeIndexer(
        None, "test_ingest_repo", str(tmp_path)
    ).prepare_bundle(["python"], renames_base=base)

    assert "skipped_paths" in bundle
    assert set(bundle) | {"repo_identity"} == CODE_BUNDLE_KEYS


def test_code_upload_names_the_unknown_key():
    from fastmcp import FastMCP

    from smartmemory_mcp.hosted.tools import _CapturingRegistrar, register_upload_tool

    registrar = _CapturingRegistrar(FastMCP("test_ingest_unknown_key"))
    register_upload_tool(registrar)
    with pytest.raises(ValueError, match="Unknown key\\(s\\): test_ingest_extra$"):
        registrar.captured["code_upload"].function(
            {"repo": "test_ingest_repo", "entities": [], "test_ingest_extra": "secretish"}
        )


@pytest.mark.parametrize(
    "selector",
    [
        {"file_path": "a.py"},
        {"file_path": "../test_harden_u5_secret"},
        {"file_path": "/test_harden_u5_secret"},
        {"item_id": "code::r::a.py::a.helper"},
    ],
)
def test_hosted_code_selectors_are_forwarded_as_literal_service_filters(
    monkeypatch, selector
):
    harness = _Harness()
    calls = []
    svc = fake_svc_api()

    def handler(method, url, **kwargs):
        calls.append((method, httpx.URL(url).path, kwargs.get("params")))
        return svc(method, url, **kwargs)

    monkeypatch.setattr("smartmemory_mcp.backends.remote.httpx.request", handler)

    async def body(client):
        session = await harness.session(client)
        return await harness.call(
            client,
            session,
            "code_dependencies",
            {"entity_name": "a.helper", "repo": "r", **selector},
        )

    result = harness.run(body)
    _assert_usable("code_dependencies", selector, result)
    assert calls == [
        (
            "GET",
            "/memory/code/dependencies",
            {"entity_name": "a.helper", "direction": "both", "repo": "r", **selector},
        )
    ]


# MCP-HOSTED-DECISION-TOOLS-REST-1 route additions retained after main moved the old suite.
SERVICE_REPO = Path(
    os.environ.get(
        "SMARTMEMORY_SERVICE_CHECKOUT",
        Path(__file__).resolve().parents[2] / "smart-memory-service",
    )
)
SNAPSHOT = SERVICE_REPO / "tests" / "contracts" / "snapshots" / "openapi_schema.json"

# The route each hosted tool reaches, read off the backend method it calls.
# `None` means the tool makes no svc-api call of its own.
TOOL_ROUTES: dict[str, tuple[str, str] | None] = {
    "memory_save": ("post", "/memory/ingest"),  # pending: POST /memory/add
    "memory_search": ("post", "/memory/search"),
    # The hosted variant always takes RemoteBackend.recall, which is search.
    "memory_recall": ("post", "/memory/search"),
    "read_around": ("post", "/memory/read-around"),
    "memory_get": ("get", "/memory/{item_id}"),
    "memory_explain": ("get", "/memory/{memory_id}/explain"),
    "memory_audit_verify": ("get", "/memory/audit/verify"),  # REL-MCP-2-0-12 M2
    "memory_recall_pack": ("post", "/memory/recall/pack"),
    "memory_policy_bundle": ("get", "/memory/policy/bundle"),
    "memory_update": ("patch", "/memory/{item_id}"),
    "memory_ask": ("post", "/memory/ask"),
    "memory_supersede": ("post", "/memory/{item_id}/supersede"),
    "memory_delete": ("delete", "/memory/{item_id}"),
    "memory_list": ("get", "/memory/list"),
    "memory_stats": ("get", "/memory/health"),
    "memory_save_conversation": (
        "post",
        "/memory/ingest/conversation",
    ),  # a turn pair: POST /memory/add
    "memory_search_by_metadata": ("get", "/memory/by-metadata"),
    "memory_feedback": ("post", "/memory/result-feedback"),
    "code_effects": ("get", "/memory/list"),
    "code_upload": ("post", "/memory/code/index"),
    "code_search": ("get", "/memory/code/search"),
    "code_dead_code": ("get", "/memory/code/dead-code"),
    "code_dependencies": ("get", "/memory/code/dependencies"),
    "agent_set_recall_profile": ("put", "/memory/agents/{agent_id}/recall-profile"),
    "agent_get_recall_profile": ("get", "/memory/agents/{agent_id}/recall-profile"),
    "reasoning_query_traces": ("post", "/memory/search"),
    "switch_workspace": ("get", "/memory/workspaces"),
    "switch_team": (
        "get",
        "/memory/workspaces",
    ),  # deprecated alias of switch_workspace
    "list_workspaces": ("get", "/memory/workspaces"),
    "create_workspace": ("post", "/memory/workspaces"),  # WS-POLICY-10 B: no team_id
    "decision_create": ("post", "/memory/decisions/create"),
    "decision_supersede": ("post", "/memory/decisions/{decision_id}/supersede"),
    "decision_effects": ("get", "/memory/decisions/{decision_id}/effects"),
    "decision_get": ("get", "/memory/decisions/{decision_id}"),
    "decision_list": ("get", "/memory/decisions"),
    "decision_search": ("get", "/memory/decisions/search"),
    "decision_provenance": ("get", "/memory/decisions/{decision_id}/provenance"),
    "decision_history": (
        "get",
        "/memory/decisions/{decision_id}/history",
    ),  # STUDIO-DECISION-VIEW-1 U5
    "decision_sites": (
        "get",
        "/memory/decisions/{decision_id}/sites",
    ),  # STUDIO-DECISION-VIEW-1 U5
    "review_queue_list": ("get", "/memory/reasoning/reviews"),
    "review_queue_settle": ("post", "/memory/reasoning/reviews/{review_id}/settle"),
    # MCP-HOSTED-DECISION-TOOLS-REST-1
    "decision_retract": ("post", "/memory/decisions/{decision_id}/retract"),
    "decision_restore": ("post", "/memory/decisions/{decision_id}/restore"),
    "decision_find_conflicts": ("post", "/memory/decisions/{decision_id}/conflicts"),
    "decision_link_evidence": ("post", "/memory/decisions/{decision_id}/evidence"),
    "evidence_record": ("post", "/memory/evidence"),
    "decision_create_pending": ("post", "/memory/decisions/pending/create"),
    "decision_resolve_requirement": (
        "post",
        "/memory/decisions/pending/{decision_id}/resolve",
    ),
    "decision_try_activate": (
        "post",
        "/memory/decisions/pending/{decision_id}/activate",
    ),
    "whoami": None,  # session state only
}

_PARAMETER = re.compile(r"\{[^}]*\}")


def _shape(path: str) -> str:
    """Normalise path-parameter NAMES away.

    The service spells the id `{item_id}` where the MCP client calls it
    `{memory_id}`; on the wire they are the same route. Only the shape and the
    literal segments are contractual.
    """
    return _PARAMETER.sub("{}", path)


def _load_snapshot() -> dict:
    if not SERVICE_REPO.is_dir():
        pytest.skip(
            f"smart-memory-service is not checked out at {SERVICE_REPO}; the hosted "
            "route contract cannot be verified in this working copy."
        )
    # The directory IS here, so a missing or broken snapshot is a real failure,
    # never a skip: skipping is how this drift went unnoticed the first time.
    assert SNAPSHOT.is_file(), (
        f"{SERVICE_REPO.name} is checked out but its OpenAPI snapshot is missing at "
        f"{SNAPSHOT}. Regenerate it (smart-memory-service contract tests)."
    )
    try:
        return json.loads(SNAPSHOT.read_text())
    except (OSError, ValueError) as exc:  # pragma: no cover - corrupt snapshot
        raise AssertionError(f"could not read {SNAPSHOT}: {exc}") from exc


def _served_routes() -> set[tuple[str, str]]:
    paths = _load_snapshot().get("paths") or {}
    return {
        (method.lower(), _shape(path))
        for path, operations in paths.items()
        for method in operations
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }


@pytest.mark.parametrize(
    "tool",
    [
        "memory_audit_verify",  # REL-MCP-2-0-12 M2
        "decision_retract",
        "decision_restore",
        "decision_find_conflicts",
        "decision_link_evidence",
        "evidence_record",
        "decision_create_pending",
        "decision_resolve_requirement",
        "decision_try_activate",
    ],
)
def test_added_hosted_decision_route_is_served(tool):
    method, path = TOOL_ROUTES[tool]
    assert tool in HOSTED_TOOLS
    assert (method, _shape(path)) in _served_routes(), (
        f"hosted tool {tool!r} calls {method.upper()} {path}, which the "
        "smart-memory-service OpenAPI snapshot does not serve"
    )
