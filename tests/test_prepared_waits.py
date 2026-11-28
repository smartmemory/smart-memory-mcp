"""Each prepared public wait still deferred to its owner unit runs against the public helpers.

Kept from the retired save-then-read census (TEST-MCP-CLIENT-BOARD-TRIAGE-1 fix r1, review r1 M2): the census
tooling is gone, but the prepared expressions it held are still the planned waits for the deferred units, so each
one keeps its check. Body unchanged from ``tests/test_save_then_read_census.py``
``test_each_prepared_wait_runs_against_the_public_helpers``; the rows now live in ``tests/data/prepared_waits.json``.
"""

import json
from pathlib import Path

from smartmemory_mcp.backends.remote import RemoteBackend
from tests.public_wait import await_public, observe_get

FIXTURE = Path(__file__).resolve().parent / "data" / "prepared_waits.json"


def test_the_deferred_rows_are_present():
    rows = json.loads(FIXTURE.read_text())["deferred"]
    assert rows and all(
        r["key"] and r["owner"] and r["where"] and r["prepared"] for r in rows
    )


def test_each_prepared_wait_runs_against_the_public_helpers():
    carrier = {
        "extraction_state": "extraction_pending",
        "processing_stage": "extracted",
        "execution_state": "completed",
        "outcome": "completed",
        "revision": 1,
    }
    backend = RemoteBackend(
        api_url="https://api.test", api_key="sk_test", team_id="ws-1"
    )
    backend._request = lambda *args, **kwargs: {
        "item_id": "m-1",
        "content": "x",
        "memory_type": "semantic",
        "read_status": carrier,
    }
    names = {"backend": backend, "item_id": "m-1"}
    names |= {"await_public": await_public, "observe_get": observe_get}
    for item_row in json.loads(FIXTURE.read_text())["deferred"]:
        result = eval(
            item_row["prepared"], dict(names)
        )  # the prepared text is data we authored, run it once
        assert (result.outcome, result.attempts) == ("reached", 1), item_row["key"]
