"""Server-level routing guidance sent to the model at MCP initialize (MCP-CAPTURE-ROUTING-1).

Without these, a model sees only per-tool docstrings and picks a write tool by its
title. The owner's 2026-10-17 report ("I decided..." and dated statements came back as
plain items) traced partly to that: no server instructions, a `memory_add` docstring
that was false on the hosted service, and a `decision_create` docstring that never said
when to use it. Both variants route decisions to decision_create; the hosted one also names
decision_supersede, and the hosted allowlist registers both (`hosted/tools.py` DECISION_TOOLS). On 2.0 the write tools are memory_save, memory_save_document and
memory_save_conversation (U4.42-FU-TOOLS retired memory_ingest and memory_add; FWD-MERGE-4 port).

SAME-ANSWER-U2 adds read routing: a question about what was decided or which rule applies goes to
the decision tools first, so the answer is the current decision and not a recalled note.
"""

from __future__ import annotations

_COMMON = (
    "SmartMemory keeps what the user tells you so it can be recalled later.\n"
    "- Facts, events, plans and anything naming people, places, organizations or dates: "
    "use memory_save with the text in content. It extracts entities, dates and the relations between them.\n"
    "- Asked what was decided or which rule applies: use decision_search first, sending the user's question in their own words as query, "
    "not a category or project name (it lists current decisions only), then decision_get or decision_provenance for what a decision replaced and why. "
    "memory_ask answers carry a current-decision record when one matches.\n"
)

#: MCP-DECISION-CAPTURE-GAPS-1: who said it is the caller's to say; left out, a decision is recorded as inferred.
_STATED_BY = (
    "Send stated_by='user' when the user stated the decision, stated_by='agent' when it is your own conclusion. "
    "Names in decided_by / recommended_by only when the user said them, never the account's name or email.\n"
)

LOCAL_INSTRUCTIONS = _COMMON + (
    "- A decision the user states ('I decided X', 'we chose X over Y', 'we are going with X'): "
    "use decision_create, with the decision as one sentence and "
    "rejected_alternatives / rationale when the user gave them. " + _STATED_BY
    "- memory_save with memory_type='pending' stores the text as-is with no entity, date or "
    "decision extraction. Use it only for verbatim notes.\n"
)

HOSTED_INSTRUCTIONS = _COMMON + (
    "- memory_save also takes metadata and tags when you need to attach them.\n"
    "- A decision the user states ('I decided X', 'we chose X over Y', 'we are going with X'): "
    "use decision_create, with the decision as one sentence and "
    "rejected_alternatives / rationale when the user gave them. " + _STATED_BY
    "- A decision the user says replaces an earlier one: use decision_supersede with the old "
    "decision's id (find it with decision_search or decision_list), the new decision as one sentence "
    "in new_content, the reason, and stated_by='user' when the user stated the new one.\n"
)
