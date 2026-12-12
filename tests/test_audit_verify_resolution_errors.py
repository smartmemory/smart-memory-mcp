"""Item audit verdicts and independent provenance errors."""

import pytest

from smartmemory_mcp.tools.audit_tools import _item_words

CITING = "citing decisions unavailable (TimeoutError)"
CHAIN = "chain verification unavailable (RuntimeError)"
LEGACY = (
    "Item n: chain LEGACY. Nothing was hashed, so there is nothing to verify. "
    "This is not a failure and it is not verified."
)
VERIFIED = "Item n: chain VERIFIED. Its hashed history is intact."
BROKEN = "Item n: chain BROKEN at 0 (hash). Its history does not match its hashes."


def test_n1_legacy_survives_citing_timeout():
    flags = {"legacy_prefix_count": 1, "chain_break_at": None, "resolution_errors": [CITING]}
    text = _item_words({"chain_verified": None, "status_flags": flags}, "n")
    assert text == f"{LEGACY} Provenance warning: {CITING}."


@pytest.mark.parametrize("errors", [[CHAIN], [CITING, CHAIN]])
def test_n2_chain_read_failure_blocks_legacy(errors):
    flags = {"legacy_prefix_count": 1, "resolution_errors": errors}
    text = _item_words({"chain_verified": None, "status_flags": flags}, "n")
    assert f"could not run ({CHAIN})" in text and "No verdict" in text
    assert "LEGACY" not in text and "VERIFIED" not in text
    if CITING in errors:
        assert f"Provenance warning: {CITING}" in text


def test_n3_verified_keeps_warning():
    text = _item_words({"chain_verified": True, "resolution_errors": [CITING]}, "n")
    assert text == f"{VERIFIED} Provenance warning: {CITING}."


def test_n4_broken_keeps_break_at_zero():
    flags = {"chain_break_at": 0, "chain_break_reason": "hash", "resolution_errors": [CITING]}
    assert _item_words({"chain_verified": False, "status_flags": flags}, "n") == BROKEN


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"chain_verified": True}, VERIFIED),
        ({"chain_verified": False, "chain_break_at": 0, "chain_break_reason": "hash"}, BROKEN),
        ({"chain_verified": None, "legacy_prefix_count": 1, "resolution_errors": []}, LEGACY),
        (
            {"chain_verified": None},
            "Item n: the chain check could not run. No verdict was given: this is not verified and not a legacy result.",
        ),
    ],
)
def test_n5_no_errors_preserves_words(body, expected):
    assert _item_words(body, "n") == expected


@pytest.mark.parametrize("extra", [{}, {"legacy_prefix_count": True}, {"legacy_prefix_count": 1, "chain_break_at": 0}])
def test_n6_null_without_legacy_evidence_gives_no_verdict(extra):
    flags = {"resolution_errors": [CITING], **extra}
    text = _item_words({"chain_verified": None, "status_flags": flags}, "n")
    assert "No verdict" in text and CITING in text
    assert "LEGACY" not in text and "VERIFIED" not in text


def test_n6_missing_verdict_keeps_warning_without_inferring_legacy():
    flags = {"legacy_prefix_count": 1, "chain_break_at": None, "resolution_errors": [CITING]}
    text = _item_words({"status_flags": flags}, "n")
    assert "No verdict" in text and f"Provenance warning: {CITING}" in text
    assert "LEGACY" not in text and "VERIFIED" not in text


@pytest.mark.parametrize(
    "evidence",
    [
        {"legacy_prefix_count": 1},
        {"chain_verified": None},
        {"chain_verified": None, "legacy_prefix_count": 0},
        {"chain_verified": None, "legacy_prefix_count": True},
        {"chain_verified": None, "legacy_prefix_count": 1, "chain_break_at": 0},
    ],
)
def test_n6_explicit_legacy_without_evidence_gives_no_verdict(evidence):
    text = _item_words({"chain_state": "legacy", **evidence}, "n")
    assert "could not run" in text and "No verdict" in text
    assert "LEGACY" not in text and "VERIFIED" not in text
