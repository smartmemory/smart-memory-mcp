"""Audit every direct backend call in tools, including intentionally absent APIs."""

import ast
import asyncio
import inspect
import textwrap
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from smartmemory_mcp.backends.interface import LOCAL_BROKEN_TOOLS
from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.capabilities import BackendCapabilityMiddleware, TOOL_CAPABILITIES
from smartmemory_mcp.hosted.backend import HostedRemoteBackend
from smartmemory_mcp.tools import (
    anchor_tools,
    code_tools,
    evolution_tools,
    insight_tools,
    peer_tools,
    plan_tools,
    save_tools,
)

# Unsupported operations that need no tool gate, because the tool still works without them:
# method -> what the tool does instead.
UNGATED = {
    "request": "REST calls have local fallbacks",
    "ingest_structured_with_receipt": "memory_save saves content; only its data argument errors",
    "get_all_items_debug": "memory_stats reads stats() and uses this only as a fallback",
    "find_old_notes": "insight_health and insight_maintenance_status are gated on another method",
}


def _is_backend(node):
    """``backend`` or ``get_backend()``: both spellings are used by the tools."""
    if isinstance(node, ast.Name):
        return node.id == "backend"
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "get_backend"
    )


def only_raises(function):
    """True when the body is nothing but ``raise NotImplementedError``, a docstring aside."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError):
        return False
    body = getattr(tree.body[0], "body", [])
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
    ):
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Raise):
        return False
    raised = body[0].exc
    raised = raised.func if isinstance(raised, ast.Call) else raised
    return isinstance(raised, ast.Name) and raised.id == "NotImplementedError"


def backend_calls():
    for path in (Path(__file__).parents[1] / "smartmemory_mcp" / "tools").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and _is_backend(node.func.value)
            ):
                yield path.name, node.lineno, node.func.attr


@pytest.mark.parametrize("backend", [LocalBackend, RemoteBackend, HostedRemoteBackend])
def test_every_tool_backend_call_is_implemented_or_explicitly_unsupported(backend):
    calls = list(backend_calls())
    assert calls, "The audit must actually discover backend calls"
    for filename, line, method in calls:
        function = getattr(backend, method, None)
        defined = callable(function) and not only_raises(function)
        assert defined or method in backend.unsupported_capabilities, (
            f"{filename}:{line}: {backend.__name__}.{method} is missing or only raises "
            "and has no unsupported capability declaration"
        )
        if not defined:
            assert not backend.supports(method)
            # Every other absent operation must have a listing/call gate, not just
            # an unsupported declaration.
            assert method in UNGATED or method in TOOL_CAPABILITIES.values()


@pytest.mark.parametrize("backend", [LocalBackend, RemoteBackend, HostedRemoteBackend])
def test_a_method_that_only_raises_is_declared_unsupported(backend):
    """A stub is callable, so ``callable`` alone read it as supported and its tool was advertised."""
    stubs = {
        name
        for name, function in inspect.getmembers(backend, inspect.isfunction)
        if not name.startswith("_") and only_raises(function)
    }
    assert stubs <= backend.unsupported_capabilities
    if backend is not LocalBackend:
        assert {"plan_create", "run_evolver"} <= stubs, "the audit must find the stubs"


def test_the_stub_audit_flags_an_undeclared_stub():
    """Positive control: an undeclared stub is seen, a working method is not."""

    class Stubbed(RemoteBackend):
        def new_operation(self, *args):
            """Not available."""
            raise NotImplementedError("Not available in remote mode.")

    assert only_raises(Stubbed.new_operation)
    assert Stubbed.supports("new_operation")  # the gap: only the audit catches it
    assert not only_raises(RemoteBackend.stats)


class NoDocumentBackend(RemoteBackend):
    unsupported_capabilities = RemoteBackend.unsupported_capabilities | {
        "ingest_document_with_receipt"
    }


@pytest.mark.parametrize(
    "backend_class", [LocalBackend, RemoteBackend, NoDocumentBackend]
)
def test_capabilities_filter_listings_and_reject_unsupported_calls(
    monkeypatch, backend_class
):
    backend = backend_class.__new__(backend_class)
    monkeypatch.setattr("smartmemory_mcp.capabilities.get_backend", lambda: backend)
    server = FastMCP("capability-test")
    server.add_middleware(BackendCapabilityMiddleware())
    save_tools.register_pro(server)
    code_tools.register(server)
    peer_tools.register(server)
    for module in (anchor_tools, plan_tools, evolution_tools, insight_tools):
        module.register(server)

    async def check():
        async with Client(server) as client:
            names = {tool.name for tool in await client.list_tools()}
            assert "code_search" in names  # REST has a local fallback.
            for tool, capability in TOOL_CAPABILITIES.items():
                if tool in LOCAL_BROKEN_TOOLS:
                    continue  # registered by other modules, see test_local_broken_tools.py
                assert (tool in names) == backend.supports(capability)
                if not backend.supports(capability):
                    with pytest.raises(
                        ToolError, match="not supported by the active backend"
                    ):
                        await client.call_tool(tool, {})

    asyncio.run(check())


@pytest.mark.parametrize("backend_class", [LocalBackend, RemoteBackend])
@pytest.mark.parametrize(
    "status,chunk_ids",
    [("ingested", ["c1", "c2"]), ("existing", []), ("resumed", ["c2"])],
)
def test_advertised_document_tool_executes(
    monkeypatch, backend_class, status, chunk_ids
):
    result = {"document_id": "doc1", "chunk_ids": chunk_ids, "status": status}
    if backend_class is LocalBackend:
        backend = backend_class.__new__(backend_class)
        backend._mem = Mock(spec=["ingest_document"])
        backend._mem.ingest_document.return_value = result
    else:
        # Built through __init__: target_workspace() reads active_workspace_id -> _session (0a53eed, WS-ROUTING-5),
        # which a __new__-built backend never has.
        backend = backend_class(
            api_url="https://api.test", api_key="test", team_id="ws1"
        )
        backend._request = Mock(return_value=result)
    monkeypatch.setattr("smartmemory_mcp.capabilities.get_backend", lambda: backend)
    monkeypatch.setattr(save_tools, "get_backend", lambda: backend)
    server = FastMCP("ingest-test")
    server.add_middleware(BackendCapabilityMiddleware())
    save_tools.register_pro(server)

    async def check():
        async with Client(server) as client:
            response = await client.call_tool(
                "memory_save_document", {"source": "https://example.com/doc"}
            )
            assert (
                response.content[0].text
                == f"Document processed. ID: doc1, chunks: {len(chunk_ids)}, status: {status}"
            )

    asyncio.run(check())


@pytest.mark.parametrize(
    "backend_class", [LocalBackend, RemoteBackend, HostedRemoteBackend]
)
def test_scoped_validity_backend_signatures(backend_class):
    """U12 public kwargs must be accepted on each explicitly supported read/write."""
    import inspect

    for name in (
        "decision_get",
        "decision_list",
        "decision_search",
        "decision_provenance",
    ):
        parameters = inspect.signature(getattr(backend_class, name)).parameters
        assert {"as_of", "business_scope", "valid_at"} <= parameters.keys()
    parameters = inspect.signature(backend_class.decision_supersede).parameters
    assert {"scope_go_lives", "valid_from"} <= parameters.keys()
