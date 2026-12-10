"""BUG-MCP-DECISION-REPLIES-PORT-1: both decision readbacks pass the one withheld boundary (common.withheld_view).

The reviewed fixes predate BUG-MCP-WITHHELD-STATE-1; on main a withheld decision shows ids only, never text or state."""

from unittest.mock import patch

from smartmemory_mcp.tools import decision_tools
from smartmemory_mcp.tools.decision_replies import activation_text

SECRET = "Secret budget review"


def _withheld(status):
    return {
        "decision_id": "dec_2",
        "status": status,
        "content": "Close the Lisbon office",
        "content_withheld": True,
        "pending_requirements": [{"description": SECRET, "resolved": False}],
    }


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


class _Backend:
    def __init__(self, alt):
        self.alt = alt

    def decision_retract(self, decision_id, **kw):
        return {"decision_id": decision_id, "status": "retracted"}

    def decision_get(self, decision_id, **kw):
        return self.alt


def test_withheld_pending_decision_names_no_requirement_and_no_state():
    out = activation_text("dec_2", False, read=lambda _id: _withheld("pending"))
    assert out == "Decision dec_2 still pending (unresolved requirements remain)"
    assert SECRET not in out


def test_withheld_active_decision_does_not_say_already_active():
    out = activation_text("dec_2", False, read=lambda _id: _withheld("active"))
    assert "already active" not in out


def test_positive_control_readable_pending_names_its_requirement():
    row = dict(_withheld("pending"), content_withheld=False)
    assert SECRET in activation_text("dec_2", False, read=lambda _id: row)


def test_retract_readback_of_withheld_alternative_shows_no_text():
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    with patch("smartmemory_mcp.tools.decision_tools.get_backend", return_value=_Backend(_withheld("active"))):
        out = mcp.tools["decision_retract"](decision_id="dec_1", reason="x", alternative_id="dec_2")
    text = "".join(block.text for block in out.content)
    assert text.splitlines()[0] == "Decision retracted: dec_1"
    assert "Lisbon" not in text and SECRET not in text
