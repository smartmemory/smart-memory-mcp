"""MCP-DECISION-CAPTURE-GAPS-1: the notes shared by the local (Lite) and the hosted (real service) run.

``call(name, **arguments)`` is one tool call through a real MCP client and answers ``(text, structured)`` as the
client receives them. ``stored(decision_id)`` is the store's own record, read outside the MCP tools.
The numbers are the rows of units/MCP-DECISION-CAPTURE-GAPS-1/notes.md.
"""

from __future__ import annotations

import uuid

import pytest

WHY = "we need multi-row transactions and the team already runs Postgres"
OUT = ["DynamoDB", "SQLite"]
DOUBT = "not enough evidence"
STATED = "stated by the user"


def statement() -> str:
    """A statement of its own per call, so no two notes contradict each other."""
    return f"Ledger {uuid.uuid4().hex[:10]} runs on Postgres"


def created(call, **arguments) -> tuple[str, str, dict, str]:
    said = arguments.pop("content", None) or statement()
    text, data = call("decision_create", content=said, **arguments)
    assert data and data.get("decision_id"), (text, data)
    return data["decision_id"], text, data, said


def user_statement_is_recorded_as_stated(call, stored) -> None:  # N1
    ident, text, data, _ = created(call, stated_by="user", rationale=WHY, rejected_alternatives=OUT)
    record = stored(ident)
    assert (record["source_type"], record["decision_type"], record["confidence"]) == ("explicit", "choice", 0.9)
    assert STATED in text and STATED in data["message"]
    assert data["source_type"] == "explicit"


def given_type_and_confidence_win(call, stored) -> None:  # N2
    ident, *_ = created(call, stated_by="user", decision_type="policy", confidence=0.6)
    record = stored(ident)
    assert (record["source_type"], record["decision_type"], record["confidence"]) == ("explicit", "policy", 0.6)


def assistant_or_unsaid_stays_an_inference(call, stored) -> None:  # N3, N4, N12, N21
    for arguments in ({"stated_by": "agent"}, {}):
        ident, text, data, _ = created(call, **arguments)
        record = stored(ident)
        assert (record["source_type"], record["decision_type"], record["confidence"]) == ("inferred", "inference", 0.8)
        assert "not recorded as stated by the user" in text and "not recorded as stated by the user" in data["message"]
        assert DOUBT in call("decision_get", decision_id=ident)[0]
    assert "decision_supersede" in text and 'stated_by="user"' in text  # the unsaid case says how to correct it


def the_correction_works(call, stored) -> None:  # N4
    ident, _, _, said = created(call)
    text, data = call(
        "decision_supersede", decision_id=ident, new_content=said, reason="the user stated it", stated_by="user"
    )
    assert stored(data["decision_id"])["source_type"] == "explicit", text
    assert stored(ident)["source_type"] == "inferred"  # nothing recorded earlier is rewritten


def a_correction_keeps_the_context(call, stored) -> None:  # N4, review r1 M1
    context = {
        "rationale": WHY, "rejected_alternatives": OUT, "constraints": ["Keep the billing region"],
        "decided_by": "Maria Chen", "recommended_by": "Sam", "domain": "billing", "tags": ["ledger"],
    }
    proof, *_ = created(call)
    old, _, _, said = created(call, evidence_ids=[proof], decision_type="policy", **context)
    before = stored(old)
    text, data = call("decision_supersede", decision_id=old, new_content=said, reason="the user said it", stated_by="user")
    new = data["decision_id"]
    record = stored(new)
    assert {name: record[name] for name in context} == context, text
    assert (record["decision_type"], record["confidence"]) == ("policy", 0.9)
    assert f"Carried over from decision {old}: rationale, rejected alternatives, constraints" in data["message"]
    assert f"Not carried over, still on decision {old}: supporting evidence ({proof})" in text
    for name, arguments in _reads(new, said):
        shown = call(name, **arguments)[0]
        assert new in shown and WHY in shown and "DynamoDB" in shown and "SQLite" in shown, (name, shown)
    for name in ("decision_get", "decision_provenance"):
        assert "Maria Chen" in call(name, decision_id=new)[0], name
    after = stored(old)
    assert {name: after[name] for name in (*context, "source_type")} == {name: before[name] for name in (*context, "source_type")}
    # What the caller gives wins, an empty value included.
    text, data = call(
        "decision_supersede", decision_id=new, new_content=said, reason="again", stated_by="user",
        rationale="", rejected_alternatives=[], constraints=["No downtime"], decided_by="Ana", recommended_by="",
    )
    record = stored(data["decision_id"])
    assert not record["rationale"] and not record["rejected_alternatives"] and not record["recommended_by"]
    assert (record["constraints"], record["decided_by"]) == (["No downtime"], "Ana")
    # Another sentence is another decision: the old reason is not put under it.
    text, data = call(
        "decision_supersede", decision_id=data["decision_id"], new_content=statement(), reason="changed", stated_by="user"
    )
    record = stored(data["decision_id"])
    assert not record["constraints"] and not record["decided_by"] and "Carried over" not in text


def an_unknown_value_saves_nothing(call, stored) -> None:  # N5
    said = statement()
    text, _ = call("decision_create", content=said, stated_by="someone", refused=True)
    assert "stated_by" in text and "Nothing was saved" in text
    assert said not in call("decision_list", limit=200)[0]


def a_stated_replacement_is_stated(call, stored) -> None:  # N6, N7, N14
    old, *_ = created(call, stated_by="user")
    said = statement()
    text, data = call(
        "decision_supersede", decision_id=old, new_content=said, reason="changed", stated_by="user", rationale=WHY
    )
    record = stored(data["decision_id"])
    assert (record["source_type"], record["decision_type"], record["confidence"]) == ("explicit", "choice", 0.9)
    assert said in text and said == data["content"] and STATED in data["message"] and data["old_decision_id"] == old
    saved, *_ = created(call)
    text, _ = call("decision_supersede", decision_id=data["decision_id"], replacement_id=saved, reason="x", stated_by="user")
    assert "stated_by" in text and "Nothing was written" in text
    assert stored(data["decision_id"])["status"] == "active"


def a_scheduled_replacement_is_stated(call, stored) -> None:  # N6, N13
    old, *_ = created(call)
    said = statement()
    text, data = call(
        "decision_supersede", decision_id=old, new_content=said, reason="next year", stated_by="user",
        scope_go_lives=[{"scope": None, "valid_from": "2999-01-01T00:00:00Z"}],
    )
    assert data["status"] == "scheduled" and data["content"] == said and said in text
    assert stored(data["decision_id"])["source_type"] == "explicit"


def a_stated_pending_decision(call, stored) -> None:  # N8
    said = statement()
    text, _ = call(
        "decision_create_pending", content=said, stated_by="user",
        requirements=[{"description": "load test", "requirement_type": "evidence"}],
    )
    ident = text.split("Pending decision created: ")[1].split()[0]
    assert stored(ident)["source_type"] == "explicit"
    assert said in text and STATED in text


def no_doubt_on_a_stated_decision(call, stored) -> None:  # N10, N18
    ident, _, _, said = created(call, stated_by="user", rationale=WHY, rejected_alternatives=OUT)
    for name, arguments in _reads(ident, said):
        text = call(name, **arguments)[0]
        assert ident in text and DOUBT not in text and STATED in text and "ignorance" not in text, (name, text)
    other, _, _, said = created(call)
    for name, arguments in _reads(other, said):
        text = call(name, **arguments)[0]
        assert "inferred" in text and STATED not in text.replace("not recorded as " + STATED, ""), (name, text)


def _reads(ident: str, said: str):
    return (
        ("decision_get", {"decision_id": ident}),
        ("decision_search", {"query": said, "limit": 1}),
        ("decision_provenance", {"decision_id": ident}),
    )


def the_reply_says_what_was_saved(call, stored) -> None:  # N13, N14
    ident, text, data, said = created(call, stated_by="user")
    assert ident in text and said in text
    assert data["content"] == said and data["recorded"] is True and data["message"] == text
    assert {"counts", "summary"} <= set(data)  # existing callers keep both
    text, data = call(
        "decision_create", content=(said := statement()), stated_by="user",
        scope_go_lives=[{"scope": None, "valid_from": "2999-01-01T00:00:00Z"}],
    )
    assert data["decision_id"] in text and said in text and data["content"] == said
    text, data = call("decision_retract", decision_id=ident, reason="test")
    assert data["decision_id"] == ident and ident in data["message"]


def rows_and_provenance_carry_the_why(call, stored) -> None:  # N15, N16
    ident, _, _, said = created(call, rationale=WHY, rejected_alternatives=OUT)
    for name, arguments in _reads(ident, said):
        text = call(name, **arguments)[0]
        assert WHY in text and "DynamoDB" in text and "SQLite" in text, (name, text)
    long = "because " + "transactions matter " * 40 + "THE-END"
    ident, _, _, said = created(call, rationale=long, rejected_alternatives=[long, "SQLite"])
    row = call("decision_search", query=said, limit=1)[0]
    assert "THE-END" not in row and f"decision_get {ident} has the rest" in row
    assert "THE-END" in call("decision_provenance", decision_id=ident)[0]


def a_stated_name_is_kept(call, stored) -> None:  # N20
    ident, text, _, _ = created(call, decided_by="Maria Chen", recommended_by="Sam")
    record = stored(ident)
    assert (record["decided_by"], record["recommended_by"]) == ("Maria Chen", "Sam")
    assert "Maria Chen" in text


SHARED = [
    user_statement_is_recorded_as_stated,
    given_type_and_confidence_win,
    assistant_or_unsaid_stays_an_inference,
    the_correction_works,
    a_correction_keeps_the_context,
    an_unknown_value_saves_nothing,
    a_stated_replacement_is_stated,
    a_scheduled_replacement_is_stated,
    a_stated_pending_decision,
    no_doubt_on_a_stated_decision,
    the_reply_says_what_was_saved,
    rows_and_provenance_carry_the_why,
    a_stated_name_is_kept,
]
each_note = pytest.mark.parametrize("note", SHARED, ids=lambda note: note.__name__)


def client_call(server):
    """``call`` over a real in-memory MCP client of ``server``."""
    import asyncio

    from fastmcp import Client

    async def run(name, arguments):
        async with Client(server) as client:
            return await client.call_tool(name, arguments, raise_on_error=False)

    def call(name, *, refused=False, **arguments):
        result = asyncio.run(run(name, arguments))
        text = "\n".join(getattr(block, "text", "") for block in result.content)
        assert refused or not result.is_error, (name, text)
        return text, result.structured_content

    return call
