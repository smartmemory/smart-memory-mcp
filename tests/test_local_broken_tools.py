"""MCP-LOCAL-BROKEN-TOOLS-1: tools that only error in local mode are not advertised there.

Real FastMCP registration through `server._register_tools` (PRO+ tier), listed through
the real capability middleware, in local, remote and hosted mode.

SM-LOCAL-TOOLS-1 fixed all fourteen, so the table is empty and every one is advertised
locally (behaviour per tool: test_local_tools_contract.py). The hide mechanism stays for
the next broken tool; the mechanism tests below put one row back to prove it still works.
"""

import asyncio
import logging

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from smartmemory_mcp.backends import dispatch
from smartmemory_mcp.backends.interface import LOCAL_BROKEN_TOOLS
from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.capabilities import BackendCapabilityMiddleware
from smartmemory_mcp.hosted import identity as hosted_identity
from smartmemory_mcp.hosted.exchange import ExchangeCache
from smartmemory_mcp.hosted.server import build_hosted_server
from smartmemory_mcp.hosted.tools import HOSTED_TOOLS
from smartmemory_mcp.tier import Tier
from smartmemory_mcp.tools import common

from ._hosted_fixtures import hosted_config, memory_store

# The 14 tools reproduced as failing in local mode (scratch/2026-10-10-mcp-broken-tools),
# all fixed by SM-LOCAL-TOOLS-1.
BROKEN = (
    "memory_search_advanced",
    "memory_policy_bundle",
    "pattern_list",
    "pattern_query",
    "memory_plan_active",
    "memory_anchor_list",
    "memory_anchor_check_drift",
    "dev_load_context",
    "zettel_clusters",
    "zettel_backlinks",
    "zettel_connections",
    "zettel_discover",
    "memory_plan_create",
    "memory_log_failure",
)

# The audited non-reproducer: it returns the contract's cold-start None, not an error,
# so it stays advertised in every mode.
STAYS = ("agent_evaluation_get",)

# All 15 audited tools as (name, expected to be advertised locally).
AUDITED = tuple((tool, True) for tool in BROKEN) + tuple((tool, True) for tool in STAYS)

# What remote hides: operations RemoteBackend does not implement (BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1).
REMOTE_HIDDEN = {
    "code_blame",
    "code_read_transcript",
    "peer_chat",
    "memory_anchor_set",
    "memory_anchor_list",
    "memory_anchor_clear",
    "memory_anchor_graduate",
    "memory_anchor_check_drift",
    "memory_plan_create",
    "memory_plan_active",
    "memory_plan_update_task",
    "memory_log_failure",
    "memory_check_failure",
    "evolution_trigger",
    "evolution_synthesize_opinions",
    "evolution_synthesize_observations",
    "evolution_reinforce_opinions",
    "clustering_run",
    "insight_health",
    "insight_reflect",
    "insight_maintenance_status",
    "insight_personalize",
    "insight_feedback",
    "insight_ground",
}

# A row put back for the mechanism tests: the hide still works for the next broken tool.
SAMPLE = "pattern_list"


@pytest.fixture
def one_row_back(monkeypatch):
    """LOCAL_BROKEN_TOOLS with one row, wired the way the import-time tables would be."""
    import smartmemory_mcp.capabilities as capabilities

    monkeypatch.setitem(
        LOCAL_BROKEN_TOOLS, SAMPLE, "test_reason: no attribute '_graph'"
    )
    monkeypatch.setitem(capabilities.TOOL_CAPABILITIES, SAMPLE, SAMPLE)
    monkeypatch.setattr(
        LocalBackend,
        "unsupported_capabilities",
        LocalBackend.unsupported_capabilities | {SAMPLE},
    )


@pytest.fixture(autouse=True)
def reset_backends():
    dispatch.reset_backend()
    common.reset_backend()
    yield
    dispatch.reset_backend()
    common.reset_backend()


def _server(monkeypatch, backend, *, middleware=True):
    """A FastMCP with every PRO+ tool registered the way `server.py` does it."""
    import smartmemory_mcp.server as server

    mcp = FastMCP("test_brokentools")
    middleware_instance = BackendCapabilityMiddleware()
    if middleware:
        mcp.add_middleware(middleware_instance)
    monkeypatch.setattr(server, "mcp", mcp)
    monkeypatch.setattr(server, "resolve_tier", lambda: Tier.PRO_PLUS)
    monkeypatch.setattr(server, "_TRANSCRIPT_TOOLS_REGISTERED", False)
    monkeypatch.setattr("smartmemory_mcp.capabilities.get_backend", lambda: backend)
    server._register_tools()
    return mcp


def _names(mcp):
    async def go():
        async with Client(mcp) as client:
            return {tool.name for tool in await client.list_tools()}

    return asyncio.run(go())


def _local():
    return LocalBackend()


def _remote():
    return RemoteBackend(api_key="sk_test_key_123")


@pytest.mark.parametrize(("tool", "present_locally"), AUDITED)
def test_each_audited_tool_listing_locally_and_remotely(
    monkeypatch, tool, present_locally
):
    remote = _names(_server(monkeypatch, _remote()))
    assert (tool in remote) is (tool not in REMOTE_HIDDEN)
    assert (tool in _names(_server(monkeypatch, _local()))) is present_locally


def test_local_list_equals_the_unfiltered_list(
    monkeypatch,
):
    everything = _names(_server(monkeypatch, _local(), middleware=False))
    local = _names(_server(monkeypatch, _local()))
    assert local == everything
    assert set(BROKEN) <= local
    # Literal names, not derived from this branch's registration: a tool dropped from
    # both the unfiltered and the local registry would pass the subtraction above.
    assert set(STAYS) <= everything
    assert set(STAYS) <= local
    # Remote hides exactly the operations it does not implement.
    remote = _names(_server(monkeypatch, _remote()))
    assert everything - remote == REMOTE_HIDDEN


def test_a_row_put_back_hides_its_tool_and_refuses_the_call(monkeypatch, one_row_back):
    assert SAMPLE in _names(_server(monkeypatch, _remote()))
    mcp = _server(monkeypatch, _local())
    assert SAMPLE not in _names(mcp)

    async def go():
        async with Client(mcp) as client:
            with pytest.raises(ToolError, match="not supported by the active backend"):
                await client.call_tool(SAMPLE, {})

    asyncio.run(go())


def test_listing_warns_once_naming_a_row_put_back(monkeypatch, caplog, one_row_back):
    mcp = _server(monkeypatch, _local())
    with caplog.at_level(logging.WARNING, logger="smartmemory_mcp.capabilities"):
        _names(mcp)
        _names(mcp)
    records = [r for r in caplog.records if r.name == "smartmemory_mcp.capabilities"]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert SAMPLE in records[0].getMessage()
    assert "no attribute '_graph'" in records[0].getMessage()


def test_local_listing_does_not_warn_with_the_table_empty(monkeypatch, caplog):
    mcp = _server(monkeypatch, _local())
    with caplog.at_level(logging.WARNING, logger="smartmemory_mcp.capabilities"):
        _names(mcp)
    assert not [r for r in caplog.records if r.name == "smartmemory_mcp.capabilities"]


def test_remote_listing_does_not_warn(monkeypatch, caplog):
    mcp = _server(monkeypatch, _remote())
    with caplog.at_level(logging.WARNING, logger="smartmemory_mcp.capabilities"):
        _names(mcp)
    assert not [r for r in caplog.records if r.name == "smartmemory_mcp.capabilities"]


def test_hosted_surface_is_unchanged():
    before = hosted_identity.hosted_mode_enabled()
    try:
        mcp = build_hosted_server(
            hosted_config(), redis_store=memory_store(), exchange_cache=ExchangeCache()
        )
        advertised = {tool.name for tool in asyncio.run(mcp.list_tools())}
    finally:
        hosted_identity.set_hosted_mode(before)
    assert advertised == set(HOSTED_TOOLS)
    # Hosted never installs the capability middleware; its allowlist carries one of the
    # fourteen and still excludes the others, as before.
    assert advertised & set(BROKEN) == {"memory_policy_bundle"}


def test_every_backend_has_a_method_behind_the_fixed_tools():
    """Each backend answers the backend method the tool calls: Local runs it, Remote and Hosted
    refuse it by name and declare it unsupported (remote client: a follow-up unit)."""
    from smartmemory_mcp.hosted.backend import HostedRemoteBackend

    methods = (
        "pattern_query",
        "pattern_get",
        "pattern_list",
        "plan_create",
        "plan_get",
        "plan_active",
        "plan_update_task",
        "anchor_set",
        "anchor_list",
        "anchor_clear",
        "anchor_graduate",
        "anchor_check_drift",
        "log_failure",
        "check_failure",
    )
    for backend in (LocalBackend, RemoteBackend, HostedRemoteBackend):
        assert all(callable(getattr(backend, m, None)) for m in methods), (
            backend.__name__
        )
    remote = _remote()
    # Patterns reach /memory/patterns since SM-PATTERN-CRUD-1; plans are still refused by name.
    with pytest.raises(NotImplementedError, match="Not available in remote mode"):
        remote.plan_active()
