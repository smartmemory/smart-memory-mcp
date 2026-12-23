"""MCP-DECISION-CAPTURE-GAPS-1 review r1: the account's email never passes as a stated name when the account cannot be
read (M2), and a stated source that was not stored gives exactly one WARNING (L2)."""

import logging

import httpx
import pytest

from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.tools.decision_statement import carried_context, saved_source, stated_names

OWN = "owner@example.invalid"
OTHER = "someone.else@example.org"


@pytest.fixture
def lookups(monkeypatch):
    """A signed-in backend whose /auth/me answers with ``replies`` in turn; answers (backend, calls)."""

    def make(*replies):
        calls = []

        def get(url, **_):
            calls.append(url)
            status = replies[min(len(calls), len(replies)) - 1]
            if status is None:
                raise httpx.ConnectError("down")
            return httpx.Response(status, json={"email": OWN, "tenant_id": "t"} if status == 200 else {})

        monkeypatch.setattr(httpx, "get", get)
        return RemoteBackend(api_url="https://api.invalid", api_key="fixture", team_id="ws"), calls

    return make


@pytest.mark.parametrize("failure", [None, 503])
def test_an_unreadable_account_leaves_an_email_out_and_says_so(lookups, failure):
    backend, calls = lookups(failure)
    kept, told = stated_names(backend, recommended_by="Maria Chen", decided_by=OWN)
    assert kept == {"recommended_by": "Maria Chen"}
    assert len(calls) == 2  # the first lookup and one more
    assert len(told) == 1 and "decided_by was not stored" in told[0] and "could not be read" in told[0]
    assert OWN not in told[0]


def test_the_second_lookup_decides(lookups):
    backend, calls = lookups(None, 200)
    kept, told = stated_names(backend, recommended_by=OTHER, decided_by=f"<{OWN.upper()}>")
    assert kept == {"recommended_by": OTHER} and len(calls) == 2
    assert len(told) == 1 and "the signed-in account's own email" in told[0]


def test_a_plain_name_needs_no_lookup(lookups):
    backend, calls = lookups(None)
    assert stated_names(backend, decided_by="Maria Chen", recommended_by="") == ({"decided_by": "Maria Chen"}, [])
    assert calls == []


def test_the_email_is_not_sent_when_the_lookup_fails(lookups, monkeypatch):
    from tests.test_decision_tools_remote_backend import _run

    backend, _ = lookups(None)
    sent = []

    def request(method, path, **kwargs):
        sent.append(kwargs.get("json"))
        return {"decision_id": "dec_1", "content": "c", "source_type": "explicit"}

    monkeypatch.setattr(backend, "_request", request)
    out = _run("decision_create", backend, monkeypatch, content="c", stated_by="user", decided_by=OWN)
    assert "decided_by" not in sent[0] and OWN not in str(sent) and "decided_by was not stored" in out


class _Reads:
    def __init__(self, answer):
        self.answer = answer

    def decision_get(self, _):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.mark.parametrize(
    ("reply", "read", "decision_id", "source"),
    [
        ({"source_type": "inferred"}, None, "dec_1", "inferred"),
        ({}, {"source_type": "inferred"}, "dec_1", "inferred"),
        ({}, None, "dec_1", None),
        ({}, RuntimeError("down"), "dec_1", None),
        ({}, None, None, None),
    ],
    ids=["echoed", "read back", "gone", "read failed", "held"],
)
def test_one_warning_when_a_stated_source_was_not_stored(caplog, reply, read, decision_id, source):
    with caplog.at_level(logging.WARNING):
        assert saved_source(_Reads(read), reply, "user", decision_id) == source
    assert len(caplog.records) == 1 and "answered with source" in caplog.text


@pytest.mark.parametrize("stated_by", [None, "agent", "user"])
def test_no_warning_when_the_record_is_as_sent(caplog, stated_by):
    reply = {"source_type": "explicit"} if stated_by == "user" else {}
    with caplog.at_level(logging.WARNING):
        assert saved_source(_Reads(None), reply, stated_by, "dec_1") == ("explicit" if stated_by == "user" else "inferred")
    assert not caplog.records


def test_what_a_correction_leaves_behind_is_named():
    old = {
        "decision_id": "dec_1", "content": "Use Postgres.", "valid_start_time": "2026-12-10",
        "evidence_ids": [f"e{n}" for n in range(7)], "contradicting_ids": ["c1"], "type_fields": {"site": "03"},
    }
    fields, told = carried_context(old, "use  postgres", {})
    assert fields == {} and len(told) == 1
    for part in ("e0, e1, e2, e3, e4 and 2 more", "contradicting evidence (c1)", "2026-12-10", "type fields (site)"):
        assert part in told[0]


def test_a_failed_read_of_the_old_decision_writes_nothing(lookups, monkeypatch):
    from tests.test_decision_tools_remote_backend import _run

    backend, _ = lookups(200)
    methods = []

    def request(method, path, **kwargs):
        methods.append(method)
        return {"error": "API error 503: down", "status_code": 503}

    monkeypatch.setattr(backend, "_request", request)
    try:
        _run("decision_supersede", backend, monkeypatch, decision_id="d", new_content="c", reason="r", stated_by="user")
    except Exception:
        pass
    assert methods == ["GET"]
