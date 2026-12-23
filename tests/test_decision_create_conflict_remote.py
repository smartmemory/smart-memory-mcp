"""DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: ``decision_create`` renders the create door's conflict check.

The service refuses a create that contradicts a rule in force (409 ``decision_conflict``) and a create whose check
could not run (503 ``decision_conflict_check_unavailable``); nothing is stored either way. The tool answers both as
plain text an agent can act on (not a tool error) and sends the person's choice on the second call. The run on the
real app and stores is the unit's real-use script (smart-memory-ops units/DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1);
this file pins the wire shape both ways.
"""

import pytest
from fastmcp.tools import ToolResult

from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.backends.remote import RemoteBackend

MONTHLY = "dec_monthly"
CONFLICT_409 = {
    "error": "API error 409: ...",
    "status_code": 409,
    "body": {
        "detail": {
            "error_code": "decision_conflict",
            "message": "This decision contradicts 1 rule(s) in force, so it was not recorded.",
            "conflicts": [
                {
                    "id": MONTHLY,
                    "content": "Site 07 source data verification is monthly.",
                    "kind": "replaces",
                    "why": "same check, different frequency",
                }
            ],
            "choices": ["replace", "keep_both", "cancel"],
        }
    },
}


class _FakeMCP:
    def __init__(self):
        self.tools: dict = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


def _remote(response):
    backend = RemoteBackend.__new__(RemoteBackend)
    calls = []

    def transport(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return response(kwargs) if callable(response) else response

    backend._request = transport
    return backend, calls


def _run(backend, monkeypatch, **kwargs):
    from smartmemory_mcp.tools import decision_tools

    monkeypatch.setattr(decision_tools, "get_backend", lambda: backend)
    mcp = _FakeMCP()
    decision_tools.register(mcp)
    return mcp.tools["decision_create"](**kwargs)


def test_a_conflict_is_plain_text_naming_the_rule_and_the_choices(monkeypatch):
    backend, calls = _remote(CONFLICT_409)
    result = _run(
        backend, monkeypatch, content="Site 07 source data verification is weekly."
    )

    assert isinstance(result, ToolResult)
    text = result.content[0].text
    assert text.startswith("Not recorded")
    assert MONTHLY in text and "Site 07 source data verification is monthly." in text
    assert (
        f'{{"{MONTHLY}": "replace"}}' in text
        and "keep_both" in text
        and "cancel" in text
    )
    assert result.structured_content["recorded"] is False
    assert result.structured_content["conflicts"][0]["id"] == MONTHLY
    assert (
        "conflict_choices" not in calls[0][2]["json"]
    )  # the first call is the old client's body


@pytest.mark.parametrize(
    "given,sent",
    [
        ("replace", {"choice": "replace"}),
        (
            {"choice": "keep_both", "scope": "site 07 only"},
            {"choice": "keep_both", "scope": "site 07 only"},
        ),
    ],
)
def test_the_second_call_sends_the_choice_and_renders_the_replacement(
    monkeypatch, given, sent
):
    reply = {
        "decision_id": "dec_weekly",
        "new_decision_id": "dec_weekly",
        "old_decision_id": MONTHLY,
        "status": "superseded",
        "replaced": [MONTHLY],
        "decision_type": "inference",
        "confidence": 0.8,
    }
    backend, calls = _remote(lambda _kw: reply)
    backend.decision_effects = lambda _id: {"counts": {}}
    result = _run(
        backend,
        monkeypatch,
        content="Site 07 source data verification is weekly.",
        conflict_choices={MONTHLY: given},
    )

    assert calls[0][2]["json"]["conflict_choices"] == {MONTHLY: sent}
    text = result.content[0].text
    assert text.startswith("Decision created: dec_weekly")
    assert f"Replaced: {MONTHLY}" in text


def test_a_held_replacement_says_the_old_rule_stays(monkeypatch):
    backend, _calls = _remote(
        {
            "status": "held_for_review",
            "review_id": "rev_1",
            "new_decision_id": None,
            "replaced": [MONTHLY],
        }
    )
    result = _run(
        backend, monkeypatch, content="x weekly", conflict_choices={MONTHLY: "replace"}
    )
    assert "held for review rev_1" in result.content[0].text
    assert result.structured_content["recorded"] is False


def test_an_unavailable_check_says_nothing_was_recorded(monkeypatch):
    backend, _calls = _remote(
        {
            "error": "API error 503: ...",
            "status_code": 503,
            "body": {
                "detail": {
                    "error_code": "decision_conflict_check_unavailable",
                    "check_error": "effects_judge_unavailable",
                    "message": "The conflict check could not run to the end, so the decision was not recorded.",
                }
            },
        }
    )
    result = _run(
        backend, monkeypatch, content="Site 07 source data verification is weekly."
    )
    text = result.content[0].text
    assert text.startswith("Not recorded: the conflict check could not run")
    assert text.count("could not run") == 1, (
        text
    )  # said once, not wrapped around the service's own sentence
    assert result.structured_content == {
        "recorded": False,
        "check_error": "effects_judge_unavailable",
        "decision_id": None,
        "content": "Site 07 source data verification is weekly.",
        "message": text,
    }
    assert "Site 07 source data verification is weekly." in text


def test_choices_are_refused_in_local_mode_never_dropped(monkeypatch):
    backend = LocalBackend.__new__(LocalBackend)
    with pytest.raises(ValueError, match="local mode runs no conflict check"):
        _run(backend, monkeypatch, content="x", conflict_choices={MONTHLY: "cancel"})


def test_an_unknown_choice_is_refused_before_any_call(monkeypatch):
    backend, calls = _remote(CONFLICT_409)
    with pytest.raises(ValueError, match="must be one of replace, keep_both, cancel"):
        _run(backend, monkeypatch, content="x", conflict_choices={MONTHLY: "overwrite"})
    assert calls == []
