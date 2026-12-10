"""BUG-MCP-DECISION-REPLIES-PORT-1: frozen real-use notes N1-N7 (smart-memory-ops units/BUG-MCP-DECISION-REPLIES-PORT-1/
real-use-notes.md) on the LOCAL backend over a real Lite store, called the way an MCP client calls the tool (the
registered tool function). N8 (stdio catalog) is tests/test_decision_tool_guidance_catalog.py.

Lite is one person: "a decision the caller cannot read" (N6) is an id the store does not hold; a requirement the
caller cannot read (N3's hidden half) has no form in a real store (core keeps no per-requirement visibility), so it
is pinned with a fake read in tests/test_decision_try_activate_reply.py (a6) and tests/test_decision_replies_withheld.py.
"""

from __future__ import annotations

import pytest

from smartmemory_mcp.tools import decision_tools
from tests.test_tool_wording_tail import _FakeMCP, lite  # noqa: F401  (the hermetic Lite fixture)


def _text(out) -> str:
    return out if isinstance(out, str) else "".join(block.text for block in out.content)


@pytest.fixture
def dtools(lite, monkeypatch):  # noqa: F811
    sm, backend, _memory_tools = lite
    monkeypatch.setattr(decision_tools, "get_backend", lambda: backend)
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    return backend, mcp.tools


def _active(backend, content):
    return backend.decision_create(content)["decision_id"]


def test_n1_missing_id_is_not_found(dtools):
    _backend, tools = dtools
    out = _text(tools["decision_try_activate"](decision_id="dec_missing"))
    assert "not found" in out and "still pending" not in out


def test_n2_already_active(dtools):
    backend, tools = dtools
    d = _active(backend, "Ship on Fridays only after the smoke run passes.")
    out = _text(tools["decision_try_activate"](decision_id=d))
    assert "already active" in out and "still pending" not in out


def test_n3_pending_names_the_open_requirement(dtools):
    backend, tools = dtools
    p = backend.decision_create_pending(
        "Move the clinic to the new building.",
        requirements=[
            {"description": "Wall-load check", "requirement_type": "evidence"},
            {"description": "Facilities sign-off", "requirement_type": "confirmation"},
        ],
    )
    pid = p["decision_id"]
    done = next(r for r in p["pending_requirements"] if r["description"] == "Facilities sign-off")
    proof = str(backend.add("Facilities signed off on the move.")).split()[-1]
    assert backend.decision_resolve_requirement(pid, done["requirement_id"], proof)
    out = _text(tools["decision_try_activate"](decision_id=pid))
    assert "still pending" in out and "Wall-load check" in out
    assert "Facilities sign-off" not in out


def test_n4_all_resolved_activates(dtools):
    backend, tools = dtools
    p = backend.decision_create_pending(
        "Open on Saturdays.", requirements=[{"description": "Staff rota", "requirement_type": "evidence"}]
    )
    proof = str(backend.add("The Saturday rota is staffed.")).split()[-1]
    assert backend.decision_resolve_requirement(p["decision_id"], p["pending_requirements"][0]["requirement_id"], proof)
    out = _text(tools["decision_try_activate"](decision_id=p["decision_id"]))
    assert out == f"Decision {p['decision_id']} activated (pending -> active)"


def test_n5_retract_reads_back_the_alternative(dtools):
    backend, tools = dtools
    a = _active(backend, "Close at 17:00 every day.")
    r = _active(backend, "Close at 19:00 on weekdays.")
    out = _text(tools["decision_retract"](decision_id=a, reason="replaced", alternative_id=r))
    lines = out.splitlines()
    assert lines[0] == f"Decision retracted: {a}"
    assert "Close at 19:00 on weekdays." in out and "active" in out
    assert backend.decision_get(a)["status"] == "retracted"


def test_n6_unreadable_alternative_shows_nothing_of_it(dtools):
    backend, tools = dtools
    a2 = _active(backend, "Use the blue forms.")
    out = _text(tools["decision_retract"](decision_id=a2, reason="x", alternative_id="dec_not_yours"))
    assert out.splitlines() == [f"Decision retracted: {a2}", "Alternative dec_not_yours not found"]
    assert backend.decision_get(a2)["status"] == "retracted"


def test_n7_failed_readback_is_named_and_the_retraction_stays(dtools, monkeypatch):
    backend, tools = dtools
    a3 = _active(backend, "Keep paper backups.")
    r = _active(backend, "Keep scanned backups.")
    real_get = backend.decision_get

    def get(decision_id, *args, **kwargs):
        if decision_id == r:
            raise RuntimeError("store read failed")
        return real_get(decision_id, *args, **kwargs)

    monkeypatch.setattr(backend, "decision_get", get)
    out = _text(tools["decision_retract"](decision_id=a3, reason="x", alternative_id=r))
    assert out.splitlines()[0] == f"Decision retracted: {a3}"
    assert "could not be read back" in out
    assert real_get(a3)["status"] == "retracted"
