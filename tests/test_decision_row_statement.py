"""BUG-PILOT-R4-MISSES-1: a decision row shows the whole statement (up to DECISION_ROW_CHARS), and a cut is marked.

Pilot round 4 (units/OPS-STATE-PILOT-RERUN-1/report-r4.md, q17): the row printed content[:100] with no mark, so the
"re-asked for anything not in the dump" and "enforced inside each tool" halves of a found decision never reached the
reader. Rows come from one helper for search, list and conflicts.
"""

from unittest.mock import patch

from smartmemory_mcp.tools import decision_tools

ITEM13 = (
    "File permissions come from Google, cached. OWNER 12-11: \"for perms can't it just ask google for what perms "
    "someone has?  get a dump, save it then ask if something shows up not in the dump\". Then: \"and enforce it in "
    "the tools she's allowed to use\": the check sits inside each tool she can call (the tool refuses or filters for "
    "the requesting person), never only in her instructions."
)


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, *a, **k):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


class _Backend:
    def __init__(self, rows):
        self.rows = rows

    def decision_search(self, **kw):
        return self.rows

    def decision_list(self, **kw):
        return self.rows

    def decision_find_conflicts(self, decision_id):
        return {"conflicts": self.rows}


def _row(content, did="dec_1"):
    return {"decision_id": did, "decision_type": "policy", "confidence": 0.8, "content": content}


def _tool(name, rows, *args, **kw):
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    with patch("smartmemory_mcp.tools.decision_tools.get_backend", return_value=_Backend(rows)):
        return mcp.tools[name](*args, **kw)


def test_search_row_carries_the_detail_past_character_100():
    out = _tool("decision_search", [_row(ITEM13)], "How are Google Drive file permissions enforced for Maya?")
    assert ITEM13.index("inside each tool") > 100  # positive control: the old row could not show it
    assert "not in the dump" in out and "inside each tool she can call" in out
    assert "cut at" not in out  # it fits, so nothing is marked


def test_list_and_conflict_rows_use_the_same_statement():
    for name, args in (("decision_list", ()), ("decision_find_conflicts", ("dec_0",))):
        out = _tool(name, [_row(ITEM13)], *args)
        assert "inside each tool she can call" in out, name


def test_a_statement_over_the_cap_is_cut_at_a_word_and_says_so():
    long = " ".join(["word%04d" % i for i in range(400)])  # ~3600 chars
    text = decision_tools._row_statement(_row(long, "dec_long"))
    kept = text.split(" [...cut at ")[0]
    assert len(kept) <= decision_tools.DECISION_ROW_CHARS
    assert long.startswith(kept) and kept.split(" ")[-1] in long.split(" ")  # ends on a whole word
    assert f"cut at {decision_tools.DECISION_ROW_CHARS} of {len(long)} chars" in text
    assert "decision_get dec_long has the rest" in text


def test_an_empty_or_missing_statement_is_an_empty_string():
    assert decision_tools._row_statement({"decision_id": "d"}) == ""
    assert decision_tools._row_statement(_row(None)) == ""
