"""Plain-words answers of the decision action tools that need more than one line of logic (MCP-HOSTED-DECISION-TOOLS-REST-1).

Kept out of ``decision_tools.py`` (over the 600-line standard already): each helper takes what the backend returned and
gives the text the assistant reads.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from .common import is_withheld, withheld_view


def _get(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def readable_requirements(reqs: Any) -> list:
    """The requirements a reply may name, count or hint at: a requirement the read marks ``visible: False`` or
    withheld (``common.is_withheld``) is dropped entirely (BUG-MCP-DECISION-REPLIES-PORT-1 review r1 M2).
    Shared by ``activation_text`` and ``decision_tools._decision_text`` (decision_get and the retract readback)."""
    if not isinstance(reqs, (list, tuple)):
        return []
    return [req for req in reqs if _get(req, "visible") is not False and not is_withheld(req)]


def activation_text(
    decision_id: str, activated: bool | None, read: Optional[Callable[[str], Any]] = None
) -> str:
    """``decision_try_activate``'s answer. None (no readable decision: unknown, or another workspace's) is "not found",
    the same answer every other decision tool gives for such an id.

    BUG-MCP-ACTIVATE-REPLY-1: on False, ``read`` (the backend's ordinary ``decision_get``) words why: not found,
    already active, or still pending naming each open requirement the caller may read. A requirement the read marks
    ``visible: False`` or withheld is never named, counted or hinted at (review r1 M1). A withheld decision answers
    with its id only (port review r1 M1). No ``read``, a failing read, another
    status or no nameable open requirement keeps the plain pending line. A staged record is not in the item store,
    so it reads as not found here (telling it apart needs a core signal)."""
    if activated is None:
        return f"Decision not found: {decision_id}"
    if activated:
        return f"Decision {decision_id} activated (pending -> active)"
    old = f"Decision {decision_id} still pending (unresolved requirements remain)"
    if read is None:
        return old
    try:
        # The one withheld boundary (common.withheld_view): a withheld record keeps ids only, no status or text.
        decision = withheld_view(read(decision_id))
    except Exception:
        return old
    if not decision:
        return f"Decision not found: {decision_id}"
    if is_withheld(decision):
        # Port review r1 M1: a withheld decision shows its id only: no state, no requirement, no generic pending hint.
        return f"Decision {decision_id} was not activated"
    status = _get(decision, "status")
    if status == "active":
        return f"Decision {decision_id} is already active"
    if status != "pending":
        return old
    names = [
        str(_get(req, "description") or "unnamed requirement")
        for req in readable_requirements(_get(decision, "pending_requirements"))
        if not _get(req, "resolved")
    ]
    if not names:
        return old
    return f"Decision {decision_id} still pending: waiting on " + "; ".join(names)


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
