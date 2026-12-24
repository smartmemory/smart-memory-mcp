"""BUG-CORE-ASK-LOSES-REPLACED-DECISION-WHY-1: what a decision search and a provenance answer say.

A search in which nothing matches says so and still shows the nearest rows; a match is never hidden and never counted
together with the others. The provenance lists the replaced decision's own reason and rejected options as the reason of
then, apart from the reason of the change.
"""

from __future__ import annotations

import logging
import sys
from types import SimpleNamespace

import pytest

from smartmemory_mcp.backends.interface import DecisionRows
from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.backends.remote import RemoteBackend
from tests.test_decision_tools_as_of import _tools, _use

ROWS = [
    {"decision_id": "dec_b", "content": "Store billing data in MongoDB", "decision_type": "choice", "confidence": 0.9},
    {"decision_id": "dec_t", "content": "Hold planning on Tuesday", "decision_type": "choice", "confidence": 0.9},
]


def _remote(monkeypatch, body):
    backend = RemoteBackend.__new__(RemoteBackend)
    backend._request = lambda method, path, **kw: body
    _use(backend, monkeypatch)
    return _tools()


def _search(monkeypatch, **body):
    return _remote(monkeypatch, {"decisions": ROWS, "count": 2, **body})["decision_search"](query="billing")


def test_nothing_matches_says_so_and_keeps_the_rows(monkeypatch):
    text = _search(monkeypatch, matched_ids=[])
    assert text.splitlines()[0] == "No decision clearly matches 'billing'. The nearest ones are:"
    assert "Found" not in text and "dec_b" in text and "dec_t" in text


def test_a_match_is_counted_alone_and_the_others_are_called_less_close(monkeypatch):
    text = _search(monkeypatch, matched_ids=["dec_t"])
    found, nearest = text.split("Other decisions, less close:")
    assert found.startswith("Found 1 decisions about 'billing':") and "dec_t" in found and "dec_b" not in found
    assert "dec_b" in nearest


def test_all_match_reads_as_found(monkeypatch):
    text = _search(monkeypatch, matched_ids=["dec_b", "dec_t"])
    assert text.startswith("Found 2 decisions about 'billing':\n")
    assert "nearest" not in text and "less close" not in text


@pytest.mark.parametrize("body", [{"matched_ids": None}, {}], ids=["cannot-tell", "older-service"])
def test_nothing_is_claimed_when_it_cannot_be_told(monkeypatch, body):
    text = _search(monkeypatch, **body)
    assert text.startswith("2 decisions returned for 'billing', nearest first:\n")
    assert "Found" not in text and "match" not in text and "dec_b" in text and "dec_t" in text


def _local(monkeypatch, decisions_module):
    backend = LocalBackend.__new__(LocalBackend)
    backend._mem = SimpleNamespace()
    queries = SimpleNamespace(get_decisions_about=lambda **kw: [dict(r) for r in ROWS])
    monkeypatch.setattr(LocalBackend, "_decision_queries", lambda self: queries)
    monkeypatch.setattr("smartmemory_mcp.backends.local._decision_dict", lambda d: d)
    monkeypatch.setitem(sys.modules, "smartmemory.decisions", decisions_module)
    return backend.decision_search("billing")


def test_the_local_backend_asks_the_library_which_rows_match(monkeypatch):
    rows = _local(monkeypatch, SimpleNamespace(matched_decision_ids=lambda mem, topic, found: ["dec_b"]))
    assert isinstance(rows, DecisionRows) and rows.matched_ids == ["dec_b"] and len(rows) == 2


def test_an_older_library_makes_no_claim_and_warns(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        rows = _local(monkeypatch, SimpleNamespace())
    assert rows.matched_ids is None and len(rows) == 2
    assert "cannot say which rows match" in caplog.text


# --- provenance ---------------------------------------------------------------------------------------------------
OLD = {"decision_id": "dec_a", "content": "Store billing data in PostgreSQL", "context_snapshot": {}}
LINK = {
    "decision_id": "dec_a",
    "own_reason": "Invoices need transactions",
    "own_rejected": ["MongoDB: no joins"],
}


def _provenance(monkeypatch, row=OLD, link=LINK, **kw):
    body = {
        "decision": ROWS[0],
        "evidence": [],
        "superseded": [row],
        "superseded_by": [],
        "why": {"replaces": [link], "replaced_by": None},
    }
    return _remote(monkeypatch, body)["decision_provenance"]("dec_b", **kw)


def test_the_replaced_decision_brings_its_own_reason_of_then(monkeypatch):
    text = _provenance(monkeypatch)
    assert "  - why it was chosen then: Invoices need transactions" in text
    assert "  - rejected then: MongoDB: no joins" in text


@pytest.mark.parametrize(
    "case",
    [
        {"link": {"hidden": True}},
        {"link": {"decision_id": "dec_a"}},
        {"row": {**OLD, "content_withheld": True}},
        {"as_of": "2026-01-15T00:00:00Z"},
    ],
    ids=["hidden", "older-server", "withheld", "dated"],
)
def test_no_own_reason_is_printed_without_one_to_read(monkeypatch, case):
    text = _provenance(monkeypatch, **case)
    assert "chosen then" not in text and "rejected then" not in text and "None" not in text
