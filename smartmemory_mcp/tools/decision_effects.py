"""Presentation of the decision effects counts supplied by the backend."""

import logging
from collections.abc import Mapping
from typing import Any

from fastmcp.tools import ToolResult

from smartmemory_mcp.backends.interface import MemoryBackend

logger = logging.getLogger(__name__)


def counts_summary(counts: Mapping[str, int]) -> str:
    conflicts = counts["conflicts"]
    noun = "conflict" if conflicts == 1 else "conflicts"
    return f"{conflicts} {noun} · {counts['replaced']} replaced · {counts['to_review']} to review"


def reply(text: str, /, **fields: Any) -> ToolResult:
    """One decision write's answer. ``message`` repeats the text: a client that gets structured content shows that
    instead of the text, so what the text says must be in it too (MCP-DECISION-CAPTURE-GAPS-1)."""
    return ToolResult(content=text, structured_content={**fields, "message": text})


def write_reply(text: str, backend: MemoryBackend, effects_of: str, /, **saved: Any) -> ToolResult:
    """Attach the standing counts of ``effects_of`` without turning a completed write into a retryable tool error.
    ``saved`` says what was written (its id and statement)."""
    try:
        counts = backend.decision_effects(effects_of)["counts"]
        fields = {"counts": counts, "summary": counts_summary(counts)}
    except Exception:
        logger.warning("Could not read decision effects after write", exc_info=True)
        fields = {
            "counts": None,
            "summary": "Effects unavailable. Retry decision_effects for the saved decision.",
        }
    return reply(text, **saved, **fields)
