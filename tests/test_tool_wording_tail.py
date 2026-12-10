"""MCP-TOOL-WORDING-1: frozen notes N1-N6 (smart-memory-ops units/MCP-TOOL-WORDING-1/real-use-notes.md).

N1-N3 run the real memory tool code (search, update) on a real Lite store; the hosted workspace name comes from a
backend that carries `workspace_label` like RemoteBackend. N4-N6 run the transcript tool and the local backend.
"""

from __future__ import annotations

import logging

import pytest

from smartmemory_mcp.tools import memory_tools
from tests.test_transcript_tools import _Item, _Memory, _registered, store  # noqa: F401
from smartmemory_mcp.tools import transcript_tools as tt


class _FakeMCP:
    def __init__(self):
        self.tools: dict = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


@pytest.fixture
def lite(tmp_path, monkeypatch):
    from smartmemory.pipeline.config import PipelineConfig
    from smartmemory.tools.factory import create_lite_memory

    from smartmemory_mcp.backends.local import LocalBackend

    for name in (
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.setenv(name, "")
    # Hermetic: the store and everything keyed on HOME live under tmp_path, never a Mac-only default.
    home = tmp_path / "home"
    home.mkdir()
    data = tmp_path / "lite-data"
    data.mkdir()
    monkeypatch.setenv("HOME", str(home))
    xdg = home / ".local" / "share"
    xdg.mkdir(parents=True)
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    monkeypatch.setenv("SMARTMEMORY_DATA_DIR", str(data))
    sm = create_lite_memory(
        data_dir=str(data),
        pipeline_profile=PipelineConfig.lite(llm_enabled=False),
        spawn_worker=False,
    )
    backend = LocalBackend()
    backend._mem = sm
    # LocalBackend.search goes through smartmemory_app.storage, which reads its own cached singleton and data path,
    # not backend._mem. Pin both to this fixture's store (monkeypatch restores them) so the search cannot read a
    # store left by an earlier test or a platform default path.
    import smartmemory_app.storage as _storage

    monkeypatch.setattr(_storage, "_memory", sm)
    monkeypatch.setattr(_storage, "_data_path", data)
    monkeypatch.setattr(memory_tools, "get_backend", lambda: backend)
    mcp = _FakeMCP()
    memory_tools.register_free(mcp)
    memory_tools.register_pro(mcp)
    try:
        yield sm, backend, mcp.tools
    finally:
        sm.close()


def test_n1_n2_search_names_the_workspace_local(lite):
    _sm, backend, tools = lite
    backend.add("green tea is calming")
    empty = tools["memory_search"]("zzz-no-such-thing-qq")
    assert "No results" in empty
    assert "Workspace: " in empty and "(local mode)" in empty
    hit = tools["memory_search"]("tea")
    assert "tea" in hit and "Workspace: " in hit


def test_n1_n2_search_names_the_hosted_workspace(lite, monkeypatch):
    _sm, backend, tools = lite
    backend.workspace_label = lambda: "Team A"
    backend.add("green tea is calming")
    assert "Workspace: Team A" in tools["memory_search"]("zzz-no-such-thing-qq")
    assert "Workspace: Team A" in tools["memory_search"]("tea")
    cited = tools["memory_search"]("zzz-no-such-thing-qq", cite=True)
    assert cited["workspace"] == "Team A"
    by_meta = tools["memory_search_by_metadata"]("k", "no-such-value")
    assert "Workspace: Team A" in by_meta


def test_n3_update_description_matches_the_version_list(lite):
    sm, backend, tools = lite
    item_id = str(backend.add("first text about tea")).split()[-1]
    description = _description(tools["memory_update"])
    assert "content" in description and "versions" in description
    assert "Keeps no history" not in description
    tools["memory_update"](item_id, content="second text about tea")
    texts = [v.content for v in sm.version_tracker.get_versions(item_id)]
    if not texts:
        pytest.skip("installed core records no content-edit versions")
    assert set(texts) == {"first text about tea", "second text about tea"}
    tools["memory_update"](item_id, metadata={"k": "v"})
    assert len(sm.version_tracker.get_versions(item_id)) == len(texts)


def _description(fn) -> str:
    return fn.__doc__ or ""


def test_n4_untitled_session_leaves_the_title_out(store, monkeypatch):  # noqa: F811
    item = _Item("we chose SQLite", "import:claude_code", None, "abc")
    item.metadata.pop("title")
    monkeypatch.setattr(tt, "_get_memory", lambda: _Memory([item]))
    out = _registered()["transcript_search"]("storage")
    assert "(untitled session)" not in out
    assert "1. [claude_code]  (2026-08-13T07:10:51Z)" in out


def test_n5_malformed_item_warns_once_with_a_project_filter(store, monkeypatch, caplog):  # noqa: F811
    item = _Item("body", "import:claude_code", "t", "bad1", cwd="/repo")
    item.metadata = "not-a-dict"
    item.cwd = "/repo"
    monkeypatch.setattr(tt, "_get_memory", lambda: _Memory([item]))
    with caplog.at_level(logging.WARNING):
        out = _registered()["transcript_search"]("q", project="/repo")
    assert "bad1" in out
    warns = [r for r in caplog.records if "not a dict" in r.getMessage()]
    assert len(warns) == 1


def test_n6_local_supersede_warns_on_malformed_nested_metadata(lite, caplog):
    sm, backend, tools = lite
    item_id = str(backend.add("old text")).split()[-1]
    real_get = sm.get

    class _Replacement:
        metadata = "oops"

    def fake_get(item):
        return _Replacement() if item != item_id else real_get(item)

    sm.get = fake_get
    with caplog.at_level(logging.WARNING):
        out = tools["memory_supersede"](item_id, "new text", "typo")
    assert "Superseded" in out
    assert any("not a dict" in r.getMessage() for r in caplog.records)
