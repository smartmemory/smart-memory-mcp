"""BUG-MCP-DECISION-SEARCH-TOPIC-WORDING-1: decision_search asks for the question and keeps topic."""

from unittest.mock import patch

from smartmemory_mcp.instructions import HOSTED_INSTRUCTIONS, LOCAL_INSTRUCTIONS
from smartmemory_mcp.tools import decision_tools


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, *a, **k):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


class _Backend:
    def __init__(self):
        self.calls = []

    def decision_search(self, **kw):
        self.calls.append(kw)
        return []


def _call(*args, **kw):
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    be = _Backend()
    with patch("smartmemory_mcp.tools.decision_tools.get_backend", return_value=be):
        out = mcp.tools["decision_search"](*args, **kw)
    return out, be.calls


def _doc():
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    return mcp.tools["decision_search"].__doc__


def test_a_description_asks_for_the_question_not_a_category():
    doc = _doc()
    assert "user's question" in doc and "own words" in doc
    assert "Do not send a category" in doc


def test_b_topic_keyword_and_positional_still_work():
    out, calls = _call(topic="kiosk")
    assert out == "No decisions found about: kiosk" and calls[0]["topic"] == "kiosk"
    _, calls = _call("kiosk")
    assert calls[0]["topic"] == "kiosk"


def test_c_query_is_accepted_and_reaches_the_backend_as_topic():
    out, calls = _call(query="do we sign off a call?")
    assert calls[0]["topic"] == "do we sign off a call?"
    assert "do we sign off a call?" in out


def test_c_both_same_ok_both_different_refused_neither_refused():
    _, calls = _call(query="x", topic="x")
    assert calls and calls[0]["topic"] == "x"
    out, calls = _call(query="a", topic="b")
    assert not calls and "differ" in out
    out, calls = _call()
    assert not calls and "needs the question in query" in out
    out, calls = _call(query="  ")
    assert not calls


def test_d_instructions_say_the_same():
    for text in (LOCAL_INSTRUCTIONS, HOSTED_INSTRUCTIONS):
        assert "question in their own words as query" in text
