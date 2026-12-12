"""PLAT-AUDIT-VERIFY-MCP-1: `memory_audit_verify` words, refusals and local mode (real-use notes V1, V2, V5, V6 shape)."""

from unittest.mock import patch

from smartmemory_mcp.backends.remote import RemoteBackend
from tests._tools import tool_fn, tool_names


class FakeRemote(RemoteBackend):
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def _request(self, method, path, workspace_id=None, timeout=30, **kwargs):
        self.calls.append((method, path, kwargs.get("params")))
        return self.reply


class FakeLocal:
    def __init__(self, explained):
        self.explained = explained

    def explain(self, memory_id, **kwargs):
        return self.explained


def _call(backend, **kwargs):
    with patch("smartmemory_mcp.tools.common._backend", backend):
        return tool_fn("memory_audit_verify")(**kwargs)


def test_tool_is_registered():
    assert "memory_audit_verify" in tool_names()


def test_v1_workspace_verdict_names_state_coverage_and_window():
    body = {
        "mode": "workspace", "state": "verified", "trust": "witnessed", "items_checked": 100, "items_total": 412,
        "item_offset": 0, "checkpoint": {"started_at": "2026-08-29T04:00Z"},
        "unverified_window": {"since": "2026-08-29T04:00Z", "post_sweep_write_count": 3},
    }
    backend = FakeRemote(body)
    text = _call(backend)
    assert backend.calls == [("GET", "/memory/audit/verify", {"item_limit": 100, "item_offset": 0})]
    assert "VERIFIED" in text and "2026-08-29T04:00Z" in text and "100 of 412" in text
    assert "PARTIAL" in text and "not a whole-workspace verdict" in text
    assert "3 item(s) changed after the sweep" in text


def test_v2_402_is_a_refusal_naming_memory_explain_never_a_verdict():
    text = _call(FakeRemote({"error": "API error 402: x", "status_code": 402, "body": {}}))
    assert "Enterprise" in text and "memory_explain" in text
    assert "VERIFIED" not in text and "verified: false" not in text.lower()


def test_503_says_no_verdict_was_computed():
    text = _call(FakeRemote({"error": "API error 503", "status_code": 503, "body": {}}))
    assert "No verdict was computed" in text and "VERIFIED" not in text


def test_a_state_is_rendered_as_given_and_no_digest_is_not_a_verdict():
    assert "MISMATCH" in _call(FakeRemote({"mode": "workspace", "state": "mismatch", "items_checked": 2, "items_total": 2, "diverging_items": ["a"]}))
    text = _call(FakeRemote({"mode": "workspace", "state": "no_digest", "note": "none yet"}))
    assert "NO CHECKPOINT" in text and "VERIFIED" not in text


def test_item_mode_remote_sends_item_id_and_reads_chain_state():
    backend = FakeRemote(
        {"mode": "item", "item_id": "n1", "chain_verified": None, "chain_state": "legacy", "legacy_prefix_count": 1}
    )
    with patch.object(backend, "request", wraps=backend.request) as request:
        text = _call(backend, item_id="n1", item_limit=7, item_offset=14)
    request.assert_called_once_with(
        "GET", "/memory/audit/verify", params={"item_id": "n1", "item_limit": 7, "item_offset": 14}
    )
    assert backend.calls[0][2]["item_id"] == "n1"
    assert "LEGACY" in text and "not verified" in text


def test_v5_local_item_mode_equals_explain():
    assert "VERIFIED" in _call(FakeLocal({"chain_verified": True}), item_id="n1")
    assert "BROKEN" in _call(FakeLocal({"chain_verified": False}), item_id="n1")
    assert "not found" in _call(FakeLocal(None), item_id="gone")


def test_v6_local_workspace_mode_says_the_store_is_absent_and_gives_no_verdict():
    text = _call(FakeLocal({"chain_verified": True}))
    assert "checkpoint store unavailable in local mode" in text
    assert "VERIFIED" not in text and "No verdict" in text


def test_m2_null_verdict_with_resolution_errors_says_the_check_could_not_run():
    flags = {"legacy_prefix_count": 0, "resolution_errors": ["chain verification unavailable (TimeoutError)"]}
    text = _call(FakeLocal({"chain_verified": None, "status_flags": flags}), item_id="n1")
    assert "could not run" in text and "TimeoutError" in text and "LEGACY" not in text and "VERIFIED" not in text
    top = _call(FakeRemote({"mode": "item", "chain_verified": None, "resolution_errors": ["boom"]}), item_id="n1")
    assert "could not run" in top and "LEGACY" not in top
    assert "LEGACY" not in _call(FakeLocal({"chain_verified": None}), item_id="n1")


def test_m3_verified_item_names_the_unverified_prefix_and_coverage_start():
    top = {"chain_state": "verified", "chain_verified": True, "legacy_prefix_count": 3, "coverage_start_version": 4}
    for body in (top, {"chain_verified": True, "status_flags": {"legacy_prefix_count": 3, "coverage_start_version": 4}}):
        text = _call(FakeLocal(body), item_id="n1")
        assert "VERIFIED" in text and "3 earlier version(s)" in text and "NOT verified" in text and "version 4" in text
    assert "earlier version" not in _call(FakeLocal({"chain_verified": True, "legacy_prefix_count": 0}), item_id="n1")


def test_m4_workspace_line_labels_survivors_and_names_the_checkpoint_size_and_missing():
    body = {
        "mode": "workspace", "state": "verified", "checkpoint": {"leaf_count": 6}, "items_checked": 0, "items_total": 0,
        "missing_since_checkpoint": list("abcdef"),
    }
    text = _call(FakeRemote(body))
    assert "0 of 0 surviving items" in text and "manifest items" not in text
    assert "originally covered 6 items" in text and "6 of them are missing" in text and "not full coverage" in text


def test_m5_post_sweep_line_counts_changed_items_not_writes():
    body = {"mode": "workspace", "state": "verified", "unverified_window": {"post_sweep_write_count": 1}}
    text = _call(FakeRemote(body))
    assert "1 item(s) changed after the sweep" in text and "writes landed" not in text


def test_broken_item_keeps_index_zero_and_reads_nested_flags():
    text = _call(FakeLocal({"chain_verified": False, "status_flags": {"chain_break_at": 0, "chain_break_reason": "hash"}}), item_id="n1")
    assert "BROKEN at 0 (hash)" in text
