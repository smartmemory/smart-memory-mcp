"""Plain-words answers of the decision action tools that need more than one line of logic (MCP-HOSTED-DECISION-TOOLS-REST-1).

Kept out of ``decision_tools.py`` (over the 600-line standard already): each helper takes what the backend returned and
gives the text the assistant reads.
"""

from __future__ import annotations


def activation_text(decision_id: str, activated: bool | None) -> str:
    """``decision_try_activate``'s answer. None (no readable decision: unknown, or another workspace's) is "not found",
    the same answer every other decision tool gives for such an id."""
    if activated is None:
        return f"Decision not found: {decision_id}"
    if activated:
        return f"Decision {decision_id} activated (pending -> active)"
    return f"Decision {decision_id} still pending (unresolved requirements remain)"


def contradiction_lines(decision) -> list[str]:
    """``decision_provenance``'s contradicting items: the ids recorded by ``decision_contradict`` (the decision's own
    ``contradicting_ids``), named as stored. Nothing is read for them, so no other item's text is shown here."""
    ids = (
        decision.get("contradicting_ids")
        if isinstance(decision, dict)
        else getattr(decision, "contradicting_ids", None)
    ) or []
    if not ids:
        return []
    return [f"Contradicted by: {len(ids)} items", *(f"- {item}" for item in ids)]
