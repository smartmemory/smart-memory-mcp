"""BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1: over a remote service a tool works or errors, never a refusal as plain text.

Every tool the remote backend lists is called through a real FastMCP client. The REST layer is a stand-in, HOME and
the transcript store are temp folders, so nothing on this machine is read and nothing leaves it.
"""

import asyncio
import re

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from smartmemory_mcp.backends import dispatch
from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.capabilities import BackendCapabilityMiddleware
from smartmemory_mcp.hosted.tools import HOSTED_TOOLS
from smartmemory_mcp.tier import Tier
from smartmemory_mcp.tools import common, transcript_tools

# Tools whose backend operation has no remote implementation: hidden, and refused when called anyway.
UNAVAILABLE = (
    "memory_anchor_set",
    "memory_anchor_list",
    "memory_anchor_clear",
    "memory_anchor_graduate",
    "memory_anchor_check_drift",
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
    "memory_plan_create",
    "memory_plan_active",
    "memory_plan_update_task",
    "memory_log_failure",
    "memory_check_failure",
)

# Listed remotely, but they read the in-process store and refuse without it.
NEEDS_LOCAL_STORE = {
    "agent_evaluation_get": {
        "agent_id": "a",
        "dimension": "decision_volume",
        "domain": "python",
    },
    "memory_search_advanced": {"query": "q"},
    "reasoning_challenge": {"assertion": "a"},
    "reasoning_resolve_conflict": {"existing_item_id": "i", "new_fact": "f"},
    "zettel_backlinks": {"note_id": "n"},
    "zettel_connections": {"note_id": "n"},
    "zettel_clusters": {},
    "zettel_discover": {"note_id": "n"},
}

REFUSAL = re.compile(
    r"not available in remote|requires? (the )?(local|smartmemory)|not supported in|backend not reachable"
    r"|not installed|not initialized",
    re.IGNORECASE,
)


@pytest.fixture
def server(monkeypatch, tmp_path):
    """Every PRO+ tool, registered as server.py does it, over a remote backend with a stand-in REST layer."""
    import smartmemory_mcp.server as server_module

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SMARTMEMORY_TRANSCRIPTS_DIR", str(tmp_path / "transcripts"))
    monkeypatch.chdir(tmp_path)
    backend = RemoteBackend(
        api_url="http://127.0.0.1:1", api_key="test_key", team_id="test_ws"
    )
    monkeypatch.setattr(backend, "_request", lambda *a, **k: {})
    dispatch.reset_backend()
    common.reset_backend()
    transcript_tools.reset_memory()
    monkeypatch.setattr(dispatch, "_backend", backend, raising=False)
    monkeypatch.setattr(common, "resolve_backend", lambda: backend)
    mcp = FastMCP("test_remote_never_silent")
    mcp.add_middleware(BackendCapabilityMiddleware())
    monkeypatch.setattr(server_module, "mcp", mcp)
    monkeypatch.setattr(server_module, "resolve_tier", lambda: Tier.PRO_PLUS)
    monkeypatch.setattr(server_module, "_TRANSCRIPT_TOOLS_REGISTERED", False)
    server_module._register_tools()
    yield mcp
    dispatch.reset_backend()
    common.reset_backend()
    transcript_tools.reset_memory()


def _run(mcp, body):
    async def go():
        async with Client(mcp) as client:
            return await body(client)

    return asyncio.run(go())


def _argument(schema):
    """A small made-up value for one required parameter."""
    if schema.get("enum"):
        return schema["enum"][0]
    kind = schema.get("type") or next(
        (o.get("type") for o in schema.get("anyOf", []) if o.get("type") != "null"),
        "string",
    )
    return {
        "string": "test_x",
        "integer": 1,
        "number": 1.0,
        "boolean": False,
        "array": [],
        "object": {},
    }.get(kind, "test_x")


def _text(result):
    return "\n".join(getattr(block, "text", "") for block in result.content)


def test_no_listed_remote_tool_answers_a_refusal_as_success(server):
    async def body(client):
        silent, called = {}, 0
        for tool in await client.list_tools():
            schema = tool.inputSchema
            args = {
                name: _argument(schema["properties"][name])
                for name in schema.get("required", [])
            }
            result = await client.call_tool(tool.name, args, raise_on_error=False)
            called += 1
            if not result.is_error and REFUSAL.search(_text(result)):
                silent[tool.name] = _text(result)[:120]
        return silent, called

    silent, called = _run(server, body)
    assert called > 50, "the audit must actually call the remote tool list"
    assert silent == {}


@pytest.mark.parametrize("tool", UNAVAILABLE)
def test_an_unavailable_tool_is_hidden_and_refused(server, tool):
    async def body(client):
        names = {t.name for t in await client.list_tools()}
        return names, await client.call_tool(tool, {}, raise_on_error=False)

    names, result = _run(server, body)
    assert tool not in names
    assert result.is_error
    assert "not supported by the active backend" in _text(result)


@pytest.mark.parametrize("tool", sorted(NEEDS_LOCAL_STORE))
def test_a_tool_that_needs_the_local_store_errors(server, tool):
    pytest.importorskip("smartmemory.reasoning.challenger")
    result = _run(
        server,
        lambda client: client.call_tool(
            tool, NEEDS_LOCAL_STORE[tool], raise_on_error=False
        ),
    )
    assert result.is_error
    assert re.search("local", _text(result), re.IGNORECASE), _text(result)


def test_the_hosted_list_names_none_of_them():
    assert not set(HOSTED_TOOLS) & (set(UNAVAILABLE) | set(NEEDS_LOCAL_STORE))


@pytest.mark.parametrize(
    ("raised", "said"),
    [
        (NotImplementedError("Not available in remote mode."), "remote mode"),
        (ImportError("No module named 'smartmemory'"), "requires the smartmemory"),
        (ModuleNotFoundError("smartmemory"), "requires the smartmemory"),
        (ConnectionRefusedError("refused"), "backend not reachable"),
        (RuntimeError("request timed out"), "backend not reachable"),
    ],
)
def test_the_wrapper_turns_a_refusal_into_a_tool_error(raised, said):
    @common.graceful
    def tool():
        raise raised

    with pytest.raises(ToolError, match=said) as caught:
        tool()
    assert caught.value.__cause__ is raised
