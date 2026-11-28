"""The frozen real-use notes of MCP-HOSTED-DECISION-TOOLS-REST-1, as one driver the hosted arm runs.

Notes: smart-memory-ops ``units/MCP-HOSTED-DECISION-TOOLS-REST-1/real-use-notes.md`` (frozen before the code change).
Each note is what a person says to an assistant; the driver makes the tool calls the assistant makes, with the
arguments it would send, and checks the answer in plain code. ``Story`` carries three tool sets: Priya (workspace
owner), Tom (a member of the same workspace, own connector session) and Sam (another tenant). A tool set maps a tool
name to a callable taking keyword arguments and returning ``(text, structured)`` as the MCP client sees it; every call
is also appended to ``Story.calls`` (the evidence written per call by the test file).

Loaded by path from ``test_hosted_decision_actions_notes.py``, so it imports nothing from a ``tests`` package.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

# --- 1. The people and the record of every call ------------------------------------------------------------------

Tools = dict[str, Callable[..., tuple[str, Any]]]
NOT_FOUND = re.compile(r"not found", re.I)
LEAK_WORDS = ("forbidden", "workspace", "tenant", "403")


@dataclass
class Story:
    priya: Tools
    tom: Tools
    sam: Tools
    priya_label: str  # what history records for Priya's connector writes (her user id appears in it)
    tom_label: str
    ids: dict[str, str] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    observed: dict[str, Any] = field(default_factory=dict)


def text(tools: Tools, name: str, **kwargs) -> str:
    return tools[name](**kwargs)[0]


def one(pattern: str, out: str) -> str:
    found = re.search(pattern, out)
    assert found, (pattern, out)
    return found.group(1)


# --- 2. Readers the notes share ----------------------------------------------------------------------------------


def state_of(tools: Tools, decision_id: str) -> str:
    return one(r"State: (\w+)", text(tools, "decision_get", decision_id=decision_id))


def confidence_of(tools: Tools, decision_id: str) -> float:
    return float(
        one(
            r"confidence ([0-9.]+)",
            text(tools, "decision_get", decision_id=decision_id),
        )
    )


def history_lines(tools: Tools, decision_id: str) -> list[str]:
    out = text(tools, "decision_history", decision_id=decision_id)
    return [line for line in out.splitlines() if line.startswith("- ")]


def current_ids(tools: Tools, topic: str) -> str:
    return text(tools, "decision_search", topic=topic)


def snapshot(tools: Tools, decision_id: str) -> dict:
    """Everything note 8 compares before and after Sam's calls, as Priya reads it."""
    return {
        "get": text(tools, "decision_get", decision_id=decision_id),
        "history": text(tools, "decision_history", decision_id=decision_id),
        "provenance": text(tools, "decision_provenance", decision_id=decision_id),
    }


def saved_id(tools: Tools, content: str) -> str:
    out, structured = tools["memory_save"](content=content)
    assert isinstance(structured, dict) and structured.get("item_id"), (out, structured)
    return structured["item_id"]


# --- 3. Setup and the eight notes --------------------------------------------------------------------------------


def setup(s: Story) -> None:
    t = uuid.uuid4().hex[:6]
    s.texts["d1"] = (
        f"Cohort B dosing for TRX-401 is 75 mg once daily with food, per the 26 Nov safety review. ({t})"
    )
    out = text(s.priya, "decision_create", content=s.texts["d1"], domain="dosing")
    s.ids["D1"] = one(r"Decision created: (\S+)", out)
    s.texts["lab"] = (
        f"Lab summary 27 Nov: Cohort B ALT stayed under 2x ULN for all 12 subjects on 75 mg. ({t})"
    )
    s.ids["M-LAB"] = saved_id(s.priya, s.texts["lab"])
    s.texts["ae"] = (
        f"Adverse event report 28 Nov: subject 14-007 on 75 mg had ALT at 4.1x ULN on day 9; dose held. ({t})"
    )
    s.ids["M-AE"] = saved_id(s.priya, s.texts["ae"])
    s.texts["tag"] = t


def note1(s: Story) -> None:
    d1, reason = (
        s.ids["D1"],
        "Retracted pending the DSMB review of the day-9 ALT signal in subject 14-007.",
    )
    out = text(s.priya, "decision_retract", decision_id=d1, reason=reason)
    assert f"Decision retracted: {d1}" in out and "error" not in out.lower(), out
    assert d1 not in current_ids(s.priya, "Cohort B dosing")
    assert d1 not in text(s.priya, "decision_list", limit=200)
    got = text(s.priya, "decision_get", decision_id=d1)
    assert "State: retracted" in got and reason in got, got
    lines = history_lines(s.priya, d1)
    assert "retract" in lines[0] and reason in lines[0] and s.priya_label in lines[0], (
        lines
    )
    assert any("creat" in line or "record" in line for line in lines[1:]), lines


def note2(s: Story) -> None:
    d1 = s.ids["D1"]
    out = text(
        s.priya,
        "decision_restore",
        decision_id=d1,
        reason="DSMB cleared Cohort B to continue at 75 mg on 29 Nov.",
    )
    assert f"Decision restored: {d1}" in out, out
    s.observed["note2_restore_answer"] = out
    found = current_ids(s.priya, "Cohort B dosing")
    assert d1 in found and "75 mg" in found, found
    lines = history_lines(s.priya, d1)
    acts = [line.split(" ")[2].rstrip(",") for line in lines]
    assert acts.index("restore") < acts.index("retract"), (
        lines
    )  # newest first: restore above retract
    assert all(s.priya_label in line for line in lines[:2]), lines


def note3(s: Story) -> None:
    d1 = s.ids["D1"]
    out = text(
        s.priya,
        "decision_retract",
        decision_id=d1,
        reason="Second hold for the renal-function review.",
    )
    assert f"Decision retracted: {d1}" in out, out
    before = history_lines(s.priya, d1)
    refused = text(
        s.tom, "decision_restore", decision_id=d1, reason="Restoring for the site call."
    )
    s.observed["note3_tom_answer"] = refused
    assert "Restore refused (not_owner)" in refused, refused
    assert state_of(s.priya, d1) == "retracted"
    after = history_lines(s.priya, d1)
    assert after == before and not any(s.tom_label in line for line in after), (
        before,
        after,
    )
    ok = text(s.priya, "decision_restore", decision_id=d1, reason="Renal review done.")
    assert f"Decision restored: {d1}" in ok and state_of(s.priya, d1) == "active", ok


def note4(s: Story) -> None:
    d1 = s.ids["D1"]
    before = confidence_of(s.priya, d1)
    out = text(
        s.priya, "decision_contradict", decision_id=d1, evidence_id=s.ids["M-AE"]
    )
    after = float(one(r"New confidence: ([0-9.]+)", out))
    assert d1 in out and after < before and "Contradiction count: 1" in out, (
        before,
        out,
    )
    assert (
        abs(confidence_of(s.priya, d1) - after) < 0.01
        and state_of(s.priya, d1) == "active"
    )
    prov = text(s.priya, "decision_provenance", decision_id=d1)
    got = text(s.priya, "decision_get", decision_id=d1)
    s.observed["note4_provenance"] = prov
    assert s.ids["M-AE"] in prov or s.ids["M-AE"] in got, (prov, got)


def note5(s: Story) -> None:
    content = f"Cohort B dosing for TRX-401 stays at 50 mg once daily until the DSMB signs off on 75 mg. ({s.texts['tag']})"
    s.ids["D2"] = one(
        r"Decision created: (\S+)",
        text(s.tom, "decision_create", content=content, domain="dosing"),
    )
    d1, d2 = s.ids["D1"], s.ids["D2"]
    before = {d: (state_of(s.priya, d), confidence_of(s.priya, d)) for d in (d1, d2)}
    out = text(s.tom, "decision_find_conflicts", decision_id=d2)
    s.observed["note5_answer"] = out
    if out.startswith("No conflicts found"):
        raise InvalidNote(
            "find-conflicts-setup: the conflict search ranked nothing for an obvious same-domain pair"
        )
    assert f"[{d1}]" in out and "75 mg" in out, out
    after = {d: (state_of(s.priya, d), confidence_of(s.priya, d)) for d in (d1, d2)}
    assert before == after, (before, after)


def evidence_receipt(t: str) -> dict:
    return {
        "id": "ev:" + uuid.uuid4().hex[:16],
        "evidence": {
            "kind": "log",
            "at": "2026-11-27T10:00:00+08:00",
            "by": f"lab-{t}",
        },
        "checked_at": "2026-11-27T10:05:00Z",
        "checks": ["ALT under 2x ULN, 12 of 12"],
        "subject": {"claim": "TRX-401 Cohort B ALT check, 27 Nov"},
    }


def note6(s: Story) -> None:
    d1 = s.ids["D1"]
    before = confidence_of(s.priya, d1)
    out = text(
        s.priya, "decision_reinforce", decision_id=d1, evidence_id=s.ids["M-LAB"]
    )
    assert (
        float(one(r"New confidence: ([0-9.]+)", out)) > before
        and "Reinforcement count: 1" in out
    ), (before, out)
    rec = evidence_receipt(s.texts["tag"])
    recorded = text(s.priya, "evidence_record", record=rec)
    s.ids["EV"] = one(r"Evidence recorded: (\S+)", recorded)
    conf = confidence_of(s.priya, d1)
    linked = text(
        s.priya, "decision_link_evidence", decision_id=d1, evidence_id=s.ids["EV"]
    )
    assert (
        f"Evidence linked: {s.ids['EV']}" in linked
        and abs(confidence_of(s.priya, d1) - conf) < 0.001
    ), linked
    count = one(r"Evidence count: (\d+)", linked)
    prov = text(s.priya, "decision_provenance", decision_id=d1)
    s.observed["note6_provenance"] = prov
    assert s.ids["M-LAB"] in prov and rec["id"] in prov and s.ids["M-AE"] in prov, prov
    again = text(
        s.priya, "decision_link_evidence", decision_id=d1, evidence_id=s.ids["EV"]
    )
    assert one(r"Evidence count: (\d+)", again) == count, (linked, again)


def note7(s: Story) -> None:
    out = text(
        s.priya,
        "decision_create_pending",
        content=f"Open Cohort C at 75 mg once daily. ({s.texts['tag']})",
        requirements=[
            {
                "description": "DSMB sign-off memo for Cohort C",
                "requirement_type": "approval",
            }
        ],
    )
    s.ids["D3"] = d3 = one(r"Pending decision created: (\S+)", out)
    req = one(r"(req_\w+):", out)
    s.ids["REQ"] = req
    first = text(s.priya, "decision_try_activate", decision_id=d3)
    assert "still pending" in first and d3 not in current_ids(s.priya, "Cohort C"), (
        first
    )
    s.ids["M-MEMO"] = memo = saved_id(
        s.priya, f"DSMB memo 30 Nov: Cohort C may open at 75 mg. ({s.texts['tag']})"
    )
    resolved = text(
        s.priya,
        "decision_resolve_requirement",
        decision_id=d3,
        requirement_id=req,
        memory_id=memo,
    )
    assert f"Requirement {req} resolved on {d3}" == resolved, resolved
    second = text(s.priya, "decision_try_activate", decision_id=d3)
    assert "activated" in second and "still pending" not in second, second
    assert d3 in current_ids(s.priya, "Cohort C")


def foreign_calls(s: Story) -> list[tuple[str, dict]]:
    i = s.ids
    return [
        ("decision_retract", {"decision_id": i["D1"], "reason": "x"}),
        ("decision_restore", {"decision_id": i["D1"], "reason": "x"}),
        ("decision_contradict", {"decision_id": i["D1"], "evidence_id": i["M-AE"]}),
        ("decision_reinforce", {"decision_id": i["D1"], "evidence_id": i["M-LAB"]}),
        (
            "decision_link_evidence",
            {"decision_id": i["D1"], "evidence_id": i.get("EV", "ev:0000000000000000")},
        ),
        ("decision_find_conflicts", {"decision_id": i["D2"]}),
        (
            "decision_resolve_requirement",
            {
                "decision_id": i["D3"],
                "requirement_id": i["REQ"],
                "memory_id": i["M-MEMO"],
            },
        ),
        ("decision_try_activate", {"decision_id": i["D3"]}),
        ("decision_provenance", {"decision_id": i["D1"]}),
        ("decision_history", {"decision_id": i["D1"]}),
    ]


def made_up(args: dict) -> tuple[dict, str]:
    """The same call with a decision id that never existed (same prefix and length as the real one)."""
    real = args["decision_id"]
    fake = (
        real[: len(real) - 12] + uuid.uuid4().hex[:12]
        if len(real) > 12
        else uuid.uuid4().hex
    )
    return {**args, "decision_id": fake}, fake


def priya_words(s: Story) -> list[str]:
    return [
        s.texts["d1"][:40],
        s.texts["lab"][:40],
        s.texts["ae"][:40],
        "TRX-401",
        "Cohort",
        "DSMB",
        "ULN",
    ]


def note8(s: Story) -> None:
    ids = ("D1", "D2", "D3")
    before = {k: snapshot(s.priya, s.ids[k]) for k in ids}
    before["notes"] = {
        k: text(s.priya, "memory_get", item_id=s.ids[k])
        for k in ("M-LAB", "M-AE", "M-MEMO")
    }
    answers = {}
    for name, args in foreign_calls(s):
        got = text(s.sam, name, **args)
        fake_args, fake_id = made_up(args)
        fake = text(s.sam, name, **fake_args)
        answers[name] = {"real_id": got, "made_up_id": fake}
        assert NOT_FOUND.search(got), (name, got)
        assert got.replace(args["decision_id"], "<id>") == fake.replace(
            fake_id, "<id>"
        ), (name, got, fake)
        assert not any(
            w.lower() in got.lower() for w in LEAK_WORDS + tuple(priya_words(s))
        ), (name, got)
    s.observed["note8_answers"] = answers
    after = {k: snapshot(s.priya, s.ids[k]) for k in ids}
    after["notes"] = {
        k: text(s.priya, "memory_get", item_id=s.ids[k])
        for k in ("M-LAB", "M-AE", "M-MEMO")
    }
    assert before == after, "Priya's decisions changed after Sam's calls"
    own_workspace_evidence(s)


def own_workspace_evidence(s: Story) -> None:
    """Note 8 last item: Sam's own decision, with Priya's memory ids as evidence. Refused, or stores nothing readable."""
    mine = one(
        r"Decision created: (\S+)",
        text(
            s.sam,
            "decision_create",
            content=f"Sam's rule ({s.texts['tag']}).",
            domain="ops",
        ),
    )
    contra = text(
        s.sam, "decision_contradict", decision_id=mine, evidence_id=s.ids["M-AE"]
    )
    reinf = text(
        s.sam, "decision_reinforce", decision_id=mine, evidence_id=s.ids["M-LAB"]
    )
    prov = text(s.sam, "decision_provenance", decision_id=mine)
    hist = text(s.sam, "decision_history", decision_id=mine)
    got = text(s.sam, "decision_get", decision_id=mine)
    s.observed["note8_own_workspace"] = {
        "contradict": contra,
        "reinforce": reinf,
        "provenance": prov,
        "history": hist,
    }
    refused = bool(NOT_FOUND.search(contra)) and bool(NOT_FOUND.search(reinf))
    s.observed["note8_own_workspace_outcome"] = (
        "refused as not found" if refused else "stored, checked for leaks"
    )
    for answer in (contra, reinf, prov, hist, got):
        assert not any(w in answer for w in priya_words(s)), answer
        assert "14-007" not in answer and "12 subjects" not in answer, answer
    for item in ("M-AE", "M-LAB"):
        assert "not found" in text(s.sam, "memory_get", item_id=s.ids[item]).lower()


class InvalidNote(Exception):
    """A precondition of the note is false (``VERDICT: INVALID <precondition>``), not a pass and not a fail."""


NOTES = (note1, note2, note3, note4, note5, note6, note7, note8)
