"""CORE-DECISION-BELIEF-SURFACE-1 — the belief reads reach the MCP surface.

``decision_get`` returns ``Decision.to_dict()`` verbatim, so it inherits
``belief_hold`` / ``plausibility_hold`` / ``ignorance`` with no code change. That is
exactly the kind of thing a later refactor drops silently, so it is pinned here.

``decision_list`` / ``decision_search`` render a fixed one-line summary that would not
show a new dict key at all, so they gain a words-not-maths uncertainty marker: an agent
scanning the list must not read an unevidenced decision as a settled assertion just
because its prior ``confidence`` is high.

Driven through ``LocalBackend`` since MCP-REMOTE-DECISIONS-1 moved manager
construction into the backend. The belief contract is transport-agnostic: both
backends hand the tool the same ``Decision.to_dict()`` shape, so these assertions
hold in remote mode too (pinned in test_decision_tools_remote_backend.py).
"""

from types import SimpleNamespace
from unittest.mock import patch

from smartmemory.models.decision import Decision

from smartmemory_mcp.backends.local import LocalBackend


class _FakeMCP:
    def __init__(self):
        self.tools: dict = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


def _tools():
    from smartmemory_mcp.tools import decision_tools

    mcp = _FakeMCP()
    decision_tools.register(mcp)
    return mcp.tools


def _local_backend(manager=None, queries=None):
    """A LocalBackend without running its smartmemory-importing __init__.

    ``decision_get``/``decision_list`` call the core facade (``self._mem.get_decision``, ``get_active_decisions``) since
    1b9d475 (SM-ASOF-DECISIONS-1), so the stand-in facade hands out what the fake manager/queries would.
    """
    backend = LocalBackend.__new__(LocalBackend)
    mem = SimpleNamespace()
    if manager is not None:
        mem.get_decision = lambda decision_id, **kw: manager(None).get_decision(decision_id)
    if queries is not None:
        mem.get_active_decisions = lambda **kw: queries(None).get_active_decisions(**kw)
    backend._mem = mem
    return backend


def _decision(decision_id: str, *, supports: int = 0, contradicts: int = 0) -> Decision:
    d = Decision(decision_id=decision_id, content="Use JWT for auth", confidence=0.9)
    for i in range(supports):
        d.reinforce(f"e{i}")
    for i in range(contradicts):
        d.contradict(f"x{i}")
    return d


def _run(tool_name, tools, manager=None, queries=None, **kwargs):
    patches = [patch("smartmemory_mcp.tools.decision_tools.get_backend")]
    if manager is not None:
        patches.append(patch("smartmemory.decisions.manager.DecisionManager", manager))
    if queries is not None:
        patches.append(patch("smartmemory.decisions.queries.DecisionQueries", queries))
    started = [p.start() for p in patches]
    try:
        started[0].return_value = _local_backend(manager, queries)
        return tools[tool_name](**kwargs)
    finally:
        for p in patches:
            p.stop()


def test_decision_get_returns_the_three_belief_reads():
    evidenced = _decision("dec_get", supports=4, contradicts=1)

    class _FakeManager:
        def __init__(self, mem):
            pass

        def get_decision(self, decision_id):
            return evidenced

    out = _run("decision_get", _tools(), manager=_FakeManager, decision_id="dec_get")

    for key in ("belief_hold", "plausibility_hold", "ignorance"):
        assert key in out, f"{key} missing from decision_get output: {out!r}"


def test_decision_get_belief_values_match_the_model():
    vacuous = _decision("dec_vac")

    class _FakeManager:
        def __init__(self, mem):
            pass

        def get_decision(self, decision_id):
            return vacuous

    out = _run("decision_get", _tools(), manager=_FakeManager, decision_id="dec_vac")

    # decision_get renders readable lines, not the raw dict repr (c29b07a, DECISION-GET-READABLE, 2026-11-23)
    assert "ignorance=1.00" in out
    assert "belief_hold=0.00" in out
    assert "confidence 0.90" in out, "the prior is untouched by the evidence read"


def test_decision_list_marks_an_unevidenced_decision_in_words():
    """The 0.9 confidence must not read as settled when nothing has evidenced it."""
    unevidenced = _decision("dec_unev")

    class _FakeQueries:
        def __init__(self, mem):
            pass

        def get_active_decisions(self, **kw):
            return [unevidenced]

    out = _run("decision_list", _tools(), queries=_FakeQueries)

    assert "not enough evidence" in out
    assert "dec_unev" in out
    assert "1.0" not in out.split("dec_unev")[1], "the marker is words, not a float"


def test_decision_list_leaves_a_well_evidenced_decision_unmarked():
    evidenced = _decision("dec_ev", supports=5)

    class _FakeQueries:
        def __init__(self, mem):
            pass

        def get_active_decisions(self, **kw):
            return [evidenced]

    out = _run("decision_list", _tools(), queries=_FakeQueries)

    assert "dec_ev" in out
    assert "not enough evidence" not in out


def test_decision_search_marks_uncertainty_the_same_way():
    unevidenced = _decision("dec_search")

    class _FakeQueries:
        def __init__(self, mem):
            pass

        def get_decisions_about(self, **kw):
            return [unevidenced]

    out = _run("decision_search", _tools(), queries=_FakeQueries, topic="auth")

    assert "not enough evidence" in out
    assert "dec_search" in out


def test_the_marker_threshold_is_the_contracted_value():
    from smartmemory_mcp.tools import decision_tools

    assert decision_tools._UNCERTAINTY_THRESHOLD == 0.7
