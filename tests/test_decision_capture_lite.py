"""MCP-DECISION-CAPTURE-GAPS-1 on a local store: real Lite memory, real tool registration, a real MCP client."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from fastmcp import FastMCP

pytest.importorskip("smartmemory.decisions.held_supersession")

_spec = importlib.util.spec_from_file_location(
    "_decision_capture_notes", Path(__file__).parent / "real_service" / "_decision_capture_notes.py"
)
notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notes)


@pytest.fixture
def world(tmp_path, monkeypatch):
    from smartmemory.pipeline.config import PipelineConfig
    from smartmemory.tools.factory import create_lite_memory

    from smartmemory_mcp.backends.local import LocalBackend
    from smartmemory_mcp.tools import decision_tools, review_tools

    for name in ("OPENAI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(name, "")
    memory = create_lite_memory(
        data_dir=str(tmp_path), pipeline_profile=PipelineConfig.lite(llm_enabled=False), spawn_worker=False
    )
    backend = LocalBackend()
    backend._mem = memory
    server = FastMCP("capture-notes")
    for module in (decision_tools, review_tools):
        monkeypatch.setattr(module, "get_backend", lambda: backend)
        module.register(server)
    try:
        yield notes.client_call(server), lambda ident: memory.get_decision(ident).to_dict(), memory
    finally:
        memory.close()


@notes.each_note
def test_note(world, note):
    call, stored, _ = world
    note(call, stored)


def test_contradicted_stated_decision_still_warns(world):  # N11
    call, _, memory = world
    ident, _, _, said = notes.created(call, stated_by="user")
    evidence = call("decision_create", content=notes.statement())[1]["decision_id"]
    call("decision_contradict", decision_id=ident, evidence_id=evidence)
    for name, arguments in notes._reads(ident, said):
        assert "contradicted by recorded evidence" in call(name, **arguments)[0].lower(), name


def test_held_replacement_keeps_who_said_it_through_approval(world, monkeypatch):  # N6, N13
    call, stored, memory = world
    ident, *_ = notes.created(call)
    policy = {"is_personal": False, "supersession_policy": "propose"}
    monkeypatch.setattr(
        memory.scope_provider, "get_workspace_supersession_policy", lambda: dict(policy), raising=False
    )
    said = notes.statement()
    text, data = call("decision_supersede", decision_id=ident, new_content=said, reason="r", stated_by="user")
    assert data["status"] == "held_for_review" and data["review_id"] in text
    assert data["decision_id"] is None and data["content"] == said and said in text
    memory.settle_conflict_review(data["review_id"], action="keep_b", reason="approved", actor="human:owner")
    current = next(d for d in memory.get_active_decisions(limit=50) if d.content == said)
    assert current.source_type == "explicit"


def test_bare_email_is_pointed_out(world):  # N19 local: there is no account to compare with
    call, stored, _ = world
    ident, text, _, _ = notes.created(call, decided_by="someone@example.com")
    assert stored(ident)["decided_by"] == "someone@example.com"
    assert "email address" in text and "leave decided_by out" in text
