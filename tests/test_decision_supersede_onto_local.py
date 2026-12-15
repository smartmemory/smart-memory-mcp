"""CORE-DECISION-CURRENT-BY-TIME-1 through MCP local mode: decision_supersede onto a decision already saved.

Real Lite store (core ``create_lite_memory``), the local backend, the real tool. The saved replacement is linked as it
is; an older one, the same one and an unknown id are refused with nothing written.
"""

from __future__ import annotations

import pytest

pytest.importorskip("smartmemory.decisions.stored_replacement")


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
    from smartmemory.decisions import DecisionManager
    from smartmemory.pipeline.config import PipelineConfig
    from smartmemory.tools.factory import create_lite_memory

    from smartmemory_mcp.backends.local import LocalBackend
    from smartmemory_mcp.tools import decision_tools

    for name in (
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.setenv(name, "")
    sm = create_lite_memory(
        data_dir=str(tmp_path),
        pipeline_profile=PipelineConfig.lite(llm_enabled=False),
        spawn_worker=False,
    )
    backend = LocalBackend()
    backend._mem = sm
    monkeypatch.setattr(decision_tools, "get_backend", lambda: backend)
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    manager = DecisionManager(sm)

    def dated(content: str, day: int) -> str:
        return manager.create(
            content, valid_start_time=f"2026-12-{day:02d}T00:00:00+00:00"
        ).decision_id

    yield mcp.tools, manager, dated
    sm.close()


@pytest.fixture
def world(lite):
    tools, manager, dated = lite
    return tools["decision_supersede"], manager, dated


def _text(result) -> str:
    return result.content[0].text if hasattr(result, "content") else str(result)


def test_older_replaced_by_a_saved_newer_one(world):
    supersede, manager, dated = world
    old, new = dated("kiosk paint is red", 1), dated("kiosk paint is blue", 10)
    out = _text(
        supersede(decision_id=old, reason="newer rule saved first", replacement_id=new)
    )
    assert f"Decision {old} superseded" in out and new in out
    from smartmemory.search.facade_readers import history_reads

    # Default reads hide a replaced decision; history still shows it (never rewritten).
    assert manager.get_decision(old) is None
    with history_reads():
        assert manager.get_decision(old).status == "superseded"
    assert manager.get_decision(new).status == "active"
    assert manager.get_decision(new).content == "kiosk paint is blue"


@pytest.mark.parametrize("case", ["older", "same"])
def test_refused_replacements_write_nothing(world, case):
    supersede, manager, dated = world
    old, new = dated("kiosk light is warm", 10), dated("kiosk light is cold", 1)
    target = old if case == "same" else new
    code = "same_record" if case == "same" else "replacement_older"
    out = _text(supersede(decision_id=old, reason="r", replacement_id=target))
    assert out.startswith(f"Replacement refused ({code})"), out
    assert manager.get_decision(old).status == "active"
    assert manager.get_decision(new).status == "active"


def test_unknown_replacement_is_not_found(world):
    supersede, manager, dated = world
    old = dated("kiosk door is open", 1)
    assert (
        _text(supersede(decision_id=old, reason="r", replacement_id="dec_000000000000"))
        == f"Decision not found: {old}"
    )
    assert manager.get_decision(old).status == "active"


def test_create_takes_a_stated_start_and_omitting_it_states_none(lite):
    tools, manager, _ = lite
    dated = _text(tools["decision_create"](content="kiosk sign is green", valid_start_time="2026-12-10"))
    plain = _text(tools["decision_create"](content="kiosk sign is lit"))
    firsts = [reply.splitlines()[0] for reply in (dated, plain)]
    ids = [line.split(": ", 1)[1].strip() for line in firsts if line.startswith("Decision created: ")]
    assert len(ids) == 2, (dated, plain)
    assert str(manager.get_decision(ids[0]).valid_start_time).startswith("2026-12-10")
    assert manager.get_decision(ids[1]).valid_start_time is None
