"""BUG-MCP-DECISION-REPLIES-PORT-1: both decision readbacks pass the one withheld boundary (common.withheld_view).

The reviewed fixes predate BUG-MCP-WITHHELD-STATE-1; on main a withheld decision shows ids only, never text or state."""

import logging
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


# Every lifecycle-state or requirement hint a withheld decision's reply must not carry (review r1 M1).
_STATE_OR_REQUIREMENT_HINTS = ("pending", "already active", "requirement", "waiting on", "remain", "Lisbon", SECRET)


def _assert_id_only(out):
    assert out == "Decision dec_2 was not activated"
    for hint in _STATE_OR_REQUIREMENT_HINTS:
        assert hint not in out


def test_withheld_pending_decision_names_no_requirement_and_no_state():
    _assert_id_only(activation_text("dec_2", False, read=lambda _id: _withheld("pending")))


def test_withheld_active_decision_does_not_say_already_active():
    _assert_id_only(activation_text("dec_2", False, read=lambda _id: _withheld("active")))


def test_withheld_flag_in_metadata_is_id_only_too():
    row = dict(_withheld("pending"), content_withheld=False, metadata={"content_withheld": True})
    _assert_id_only(activation_text("dec_2", False, read=lambda _id: row))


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


# ---- review r1 M2: the alternative readback (and decision_get's renderer) drops unreadable requirements ----

HIDDEN = "[masked:keyed]"


def _with_reqs(*reqs):
    return {"decision_id": "dec_2", "status": "pending", "content": "Open the Porto office", "pending_requirements": list(reqs)}


def test_alternative_readback_hides_requirement_marked_unreadable():
    row = _with_reqs({"description": HIDDEN, "resolved": False, "visible": False})
    out = decision_tools._alternative_readback(_Backend(row), "dec_2")
    assert out.splitlines()[0] == "Decision dec_2: Open the Porto office"
    assert HIDDEN not in out
    assert "Requirements" not in out and "[open]" not in out and "requirement" not in out.lower()


def test_alternative_readback_hides_withheld_requirement():
    row = _with_reqs({"description": HIDDEN, "resolved": False, "content_withheld": True})
    out = decision_tools._alternative_readback(_Backend(row), "dec_2")
    assert HIDDEN not in out and "Requirements" not in out and "[open]" not in out


def test_positive_control_readable_requirement_is_listed_beside_a_hidden_one():
    row = _with_reqs(
        {"description": "Lease signed", "resolved": False},
        {"description": HIDDEN, "resolved": False, "visible": False},
    )
    out = decision_tools._alternative_readback(_Backend(row), "dec_2")
    assert "Requirements:\n- [open] Lease signed" in out
    assert HIDDEN not in out and out.count("[open]") == 1


def test_activation_never_names_a_withheld_requirement():
    row = _with_reqs({"description": HIDDEN, "resolved": False, "content_withheld": True})
    out = activation_text("dec_2", False, read=lambda _id: row)
    assert HIDDEN not in out and "unnamed requirement" not in out and "waiting on" not in out


# ---- review r1 M3: a readback failure logs a fixed message and the exception type only ----

RAW_ID = "review-user@example.invalid/"


class _FailingBackend:
    def decision_get(self, decision_id, **kw):
        raise ValueError(f"Invalid id {decision_id!r}: an id cannot contain '/' or '\\'")


def test_readback_failure_log_carries_no_caller_input_or_exception_text(caplog):
    with caplog.at_level(logging.DEBUG, logger="smartmemory_mcp.tools.decision_tools"):
        out = decision_tools._alternative_readback(_FailingBackend(), RAW_ID)
    assert out == f"The alternative {RAW_ID} could not be read back."
    assert caplog.records, "the failure is still logged"
    for record in caplog.records:
        assert record.exc_info is None and not record.exc_text
        assert RAW_ID not in record.getMessage() and "Invalid id" not in record.getMessage()
    assert "ValueError" in caplog.text and RAW_ID not in caplog.text
