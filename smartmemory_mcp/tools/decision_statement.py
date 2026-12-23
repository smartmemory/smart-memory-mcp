"""Who said a decision: what the assistant may record as stated by the user, and how a reader is told
(MCP-DECISION-CAPTURE-GAPS-1).

The caller says it with ``stated_by`` ("user" or "agent"). Only "user" is stored as core's ``source_type="explicit"``;
anything else keeps core's own default (``inferred``), so a decision is never "stated by the user" by accident. Replies
word the source the backend answers with, not the one that was asked for.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

# === Types ===

EXPLICIT = "explicit"
STATED = "stated by the user"
_STATED_BY = ("user", "agent")
#: (decision_type, confidence) used when the caller gives none. 0.9 is what the extractor gives a stated choice.
_USER_DEFAULTS = ("choice", 0.9)
_OTHER_DEFAULTS = ("inference", 0.8)
#: Characters of the reason, and of the rejected alternatives, in a list or search row.
ROW_WHY_CHARS = 200
#: What a correction of who said it takes over from the old decision, when the caller leaves it out.
CARRIED = ("rationale", "rejected_alternatives", "constraints", "recommended_by", "decided_by")
CONTRADICTED_MARKER = "⟨contradicted by recorded evidence⟩"


def _get(decision: Any, name: str) -> Any:
    return decision.get(name) if isinstance(decision, dict) else getattr(decision, name, None)


# === Writing ===


def write_fields(
    stated_by: Optional[str], decision_type: Optional[str], confidence: Optional[float], nothing: str = "Nothing was saved."
) -> tuple[str, float, dict[str, str]]:
    """The type, the confidence and the source fields to send. An unknown ``stated_by`` is refused before any write."""
    if stated_by is not None and stated_by not in _STATED_BY:
        raise ValueError(f'stated_by must be "user" or "agent", not {stated_by!r}. {nothing}')
    default_type, default_confidence = _USER_DEFAULTS if stated_by == "user" else _OTHER_DEFAULTS
    return (
        default_type if decision_type is None else decision_type,
        default_confidence if confidence is None else confidence,
        {"source_type": EXPLICIT} if stated_by == "user" else {},
    )


def stated_names(backend: Any, **names: Optional[str]) -> tuple[dict[str, str], list[str]]:
    """The names to store, and one line per name that needs a word to the assistant.

    The signed-in account's own email is the assistant's filler, not something the user stated: it is not stored.
    A local store has no account to compare with, so an email address is stored and pointed out. A signed-in backend
    whose account email cannot be read is not that case: an email address is then left out, and the reply says so."""
    kept: dict[str, str] = {}
    notes: list[str] = []
    account = getattr(backend, "signed_in_email", None)
    signed_in = callable(account)
    own = _bare_email(account()) if signed_in and any(_bare_email(value) for value in names.values()) else ""
    for field, value in names.items():
        if value is None or not value.strip():
            continue
        email = _bare_email(value)
        if email and email == own:
            notes.append(
                f"{field} was not stored: it is the signed-in account's own email, not a name the user stated. "
                "Send the name the user said, or leave it out."
            )
            continue
        if email and signed_in and not own:
            logger.warning("%s not stored: an email address, and the signed-in account could not be read", field)
            notes.append(
                f"{field} was not stored: it is an email address, and the signed-in account could not be read to tell "
                "whether it is the account's own. Send the name the user said."
            )
            continue
        kept[field] = value
        if email and not signed_in:
            notes.append(f"{field} is an email address. Keep it only if the user said it, else leave {field} out.")
    return kept, notes


def _bare_email(value: Any) -> str:
    """``value`` folded for comparison when it is an email address and nothing else, else empty."""
    text = value.strip().removeprefix("<").removesuffix(">").strip().casefold() if isinstance(value, str) else ""
    return text if "@" in text and " " not in text else ""


# === Correcting who said it ===


def carried_context(old: Any, new_content: str, given: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """What a correction ("the user did say this") takes over from the decision it replaces, and what to tell.

    Only for the same sentence: a different one has its own reason. ``given`` holds the caller's values; one that was
    given, also an empty one, wins. Domain and tags are taken over by core. The old decision is not changed."""
    if not old or _sentence(_get(old, "content")) != _sentence(new_content):
        return {}, []
    old_id = _get(old, "decision_id")
    fields = {name: _get(old, name) for name in CARRIED if given.get(name) is None and _get(old, name)}
    old_type = _get(old, "decision_type")
    if given.get("new_decision_type") is None and old_type and old_type != _OTHER_DEFAULTS[0]:
        fields["new_decision_type"] = old_type
    left = []
    for name, label in (("evidence_ids", "supporting evidence"), ("contradicting_ids", "contradicting evidence")):
        if ids := list(_get(old, name) or []):
            shown = ", ".join(str(item) for item in ids[:5])
            left.append(f"{label} ({shown}{f' and {len(ids) - 5} more' if len(ids) > 5 else ''})")
    if start := _get(old, "valid_start_time"):
        left.append(f"start date ({start})")
    if type_fields := _get(old, "type_fields"):
        left.append(f"type fields ({', '.join(sorted(type_fields))})")
    notes = []
    if fields:
        words = ", ".join(name.removeprefix("new_").replace("_", " ") for name in fields)
        notes.append(f"Carried over from decision {old_id}: {words}.")
    if left:
        notes.append(f"Not carried over, still on decision {old_id}: {'; '.join(left)}. Tell the user if it matters.")
    return fields, notes


def _sentence(text: Any) -> str:
    return " ".join(str(text or "").split()).rstrip(".").casefold()


def saved_source(backend: Any, reply: Any, stated_by: Optional[str], decision_id: Optional[str]) -> Optional[str]:
    """The source the record really has: the reply's own, else (a service that does not echo it) one read of the record.

    None when it cannot be told. Never turns a finished write into an error. Exactly one WARNING when a decision sent
    as stated by the user is not confirmed as stored that way."""
    source = _get(reply, "source_type")
    if stated_by != "user":
        return source or "inferred"  # no source was sent: the store's own default
    failed = ""
    if not source and decision_id:
        try:
            source = _get(backend.decision_get(decision_id) or {}, "source_type")
        except Exception as error:
            failed = f" (reading it back failed: {type(error).__name__})"
    if source != EXPLICIT:
        logger.warning(
            "A decision sent as stated by the user was answered with source %s%s", source or "unknown", failed
        )
    return source


def recorded_as(stated_by: Optional[str], source: Optional[str], decision_id: Optional[str]) -> str:
    """How the write was recorded, and for an unsaid source how to correct it (``decision_id`` None: a held or pending
    decision, which a replacement cannot correct yet)."""
    if stated_by == "user":
        if source == EXPLICIT:
            return f"Recorded as: {STATED}."
        if source is None:
            return f"Recorded as: unknown. It was sent as {STATED}, and the server did not confirm that."
        return (
            f"Recorded as: {source}, not recorded as {STATED}: the server did not keep that it was. "
            "Tell the user if it matters."
        )
    line = f"Recorded as: {source or 'inferred'} (the assistant's), not recorded as {STATED}."
    if stated_by == "agent":
        return line
    if decision_id is None:
        return f'{line} When the user states a decision, send stated_by="user".'
    return (
        f"{line} If the user did state it, correct it with decision_supersede: decision_id {decision_id}, the same "
        'sentence as new_content, stated_by="user" and a reason. What you leave out (rationale, rejected_alternatives, '
        "constraints, recommended_by, decided_by) is carried over."
    )


# === Reading ===


def source_words(decision: Any) -> str:
    """Who said it, for a reader; empty when the read does not carry it (withheld, or unknown at that instant)."""
    source = _get(decision, "source_type")
    if not isinstance(source, str) or not source:
        return ""
    return STATED if source == EXPLICIT else source


def source_line(decision: Any) -> str:
    words = source_words(decision)
    if not words:
        return ""
    if words == STATED:
        return f"Source: {STATED}, as reported when it was recorded"
    return f"Source: {words}, not recorded as {STATED}"


def is_stated(decision: Any) -> bool:
    return _get(decision, "source_type") == EXPLICIT


def is_contradicted(decision: Any) -> bool:
    count = _get(decision, "contradiction_count")
    return bool(_get(decision, "contradicting_ids")) or (isinstance(count, (int, float)) and count > 0)


def why_lines(decision: Any, *, row: bool) -> list[str]:
    """The reason and the rejected alternatives, whole or (``row``) short, saying which read has the rest."""
    alternatives = _get(decision, "rejected_alternatives")
    if isinstance(alternatives, (list, tuple)):
        alternatives = "; ".join(str(item) for item in alternatives)
    lines = []
    for label, value in (("Rationale", _get(decision, "rationale")), ("Rejected alternatives", alternatives)):
        if not value:
            continue
        text = str(value)
        if row:
            text = " ".join(text.split())
            if len(text) > ROW_WHY_CHARS:
                cut = text[:ROW_WHY_CHARS].rsplit(" ", 1)[0]
                text = (
                    f"{cut} [...cut at {ROW_WHY_CHARS} of {len(text)} chars; "
                    f"decision_get {_get(decision, 'decision_id')} has the rest]"
                )
        lines.append(f"{'  ' if row else ''}{label}: {text}")
    return lines
