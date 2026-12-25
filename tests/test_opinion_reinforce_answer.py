"""BUG-OPINION-REINFORCE-REPEAT-WEAKENS-1: the answer of ``evolution_reinforce_opinions`` names what changed.

The real tools over a real Lite store, through a real MCP client. Every way the answer names is walked here.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastmcp import Client, FastMCP

from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.tools import evolution_tools, memory_tools

ONE = "Opinion reinforcement completed: 1 memory updated."
TWO = "Opinion reinforcement completed: 2 memories updated."
NONE = "Opinion reinforcement ran and reported no new or updated memories."


def _server(monkeypatch, backend):
    server = FastMCP("opinions")
    for module in (evolution_tools, memory_tools):
        monkeypatch.setattr(module, "get_backend", lambda: backend)
    evolution_tools.register(server)
    memory_tools.register_free(server)
    memory_tools.register_pro(server)

    def call(name, **arguments):
        async def go():
            async with Client(server) as client:
                reply = await client.call_tool(name, arguments)
                return "\n".join(getattr(block, "text", "") for block in reply.content)

        return asyncio.run(go())

    return call


@pytest.fixture
def world(tmp_path, monkeypatch):
    from smartmemory.pipeline.config import PipelineConfig
    from smartmemory.tools.factory import create_lite_memory

    for name in (
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.setenv(name, "")
    memory = create_lite_memory(
        data_dir=str(tmp_path),
        pipeline_profile=PipelineConfig.lite(llm_enabled=False),
        spawn_worker=False,
    )
    # a local search goes through the app's one store, which reads the user's setup: hand it this store
    monkeypatch.setattr("smartmemory_app.storage.get_memory", lambda *a, **k: memory)
    backend = LocalBackend()
    backend._mem = memory
    try:
        yield _server(monkeypatch, backend), memory
    finally:
        memory.close()


def _opinion(memory, item_id, confidence):
    from smartmemory.models.memory_item import MemoryItem

    formed = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    memory.add(
        MemoryItem(
            item_id=item_id,
            content=f"The team likes short meetings {item_id}",
            memory_type="opinion",
            origin="evolver:opinion_synthesis",
            confidence=confidence,
            metadata={"confidence": confidence, "formed_at": formed},
        )
    )


def test_the_answer_names_the_changes_and_a_second_run_has_none(world):
    call, memory = world
    _opinion(memory, "test_kept", 0.6)
    _opinion(memory, "test_gone", 0.22)
    first = call("evolution_reinforce_opinions")
    assert first.startswith(f"{TWO}\n")
    assert "Lowered (2):" in first
    assert "- test_kept: 0.60 to 0.55" in first
    assert "- test_gone: 0.22 to 0.17" in first
    assert "Archived (1):\n- test_gone\n" in first
    assert "short meetings" not in first
    second = call("evolution_reinforce_opinions")
    assert second == f"{NONE}\nNo opinion was lowered or archived."


def test_the_named_way_finds_an_archived_opinion_and_brings_it_back(world):
    call, memory = world
    _opinion(memory, "test_gone", 0.22)
    answer = call("evolution_reinforce_opinions")
    assert 'memory_type="opinion" and include_archived=true' in answer
    asked = {"query": "short meetings", "memory_type": "opinion"}
    assert "test_gone" not in call("memory_search", **asked)
    assert "test_gone" in call("memory_search", **asked, include_archived=True)
    assert 'properties={"archived": false}' in answer
    call("memory_update", item_id="test_gone", properties={"archived": False})
    assert "test_gone" in call("memory_search", **asked)
    call("evolution_reinforce_opinions")
    assert "test_gone" in call("memory_search", **asked)


@pytest.mark.parametrize(
    ("stats", "said"),
    [
        (
            {
                "lowered": [{"id": "a", "from": 0.6, "to": 0.55}],
                "lowered_left_out": 7,
                "archived_ids": [],
            },
            "Lowered (8):\n- a: 0.60 to 0.55\n- and 7 more, not listed here",
        ),
        ({"decayed": 1}, ""),  # an installed smartmemory that does not name its changes
    ],
)
def test_a_cut_list_says_what_is_left_out(monkeypatch, stats, said):
    from smartmemory.plugins.evolvers.result import EvolverResult

    result = EvolverResult(updated_ids=["a"], stats=stats)
    backend = SimpleNamespace(run_evolver=lambda name, **_: result)
    answer = _server(monkeypatch, backend)("evolution_reinforce_opinions")
    assert answer == "\n".join(line for line in (ONE, said) if line)
