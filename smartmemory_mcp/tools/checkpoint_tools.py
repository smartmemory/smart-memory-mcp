"""Checkpoint MCP tools (CONTINUITY-MCP-1; CORE-PLAN-NEXT-LOOP-1 contract ``mcp.tools``).

A checkpoint records where a line of work stands: progress, what blocks it and exactly one next action. A save never
edits an earlier checkpoint. Both backends return the contract's own JSON.

The feature is parked (CONTINUITY-EXIT-2): the server lists these tools only when ``SMARTMEMORY_CHECKPOINTS=on``, for
the local and the remote backend alike, the same setting smartmemory-core and the service read.
"""

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from ..backends.interface import CheckpointRefused
from .common import get_backend, graceful

logger = logging.getLogger(__name__)

SETTING_ENABLED = "SMARTMEMORY_CHECKPOINTS"
NO_CHECKPOINT = "No checkpoint."


NOT_CONFIRMED = (
    "Checkpoint save not confirmed: the answer named no stored checkpoint, so it may or may not have been stored. "
    "Call memory_checkpoint_get and look at the thread before saving again."
)
_STORED_ID = re.compile(r"ckpt_[0-9a-f]{12}")


def _refused(what: str, error: CheckpointRefused) -> ToolError:
    """A refusal is an MCP error (``isError``), never text a client would read as success."""
    return ToolError(f"{what} ({error.code}): {error}\n{json.dumps({'detail': error.detail})}")


def _refuse_empty(what: str, **selectors: Optional[str]) -> None:
    """An empty thread or plan_id is refused, not read as "none given": it would select other work."""
    for field, value in selectors.items():
        if value == "":
            detail = {"code": "checkpoint_invalid", "message": f"{field} must not be empty", "field": field}
            raise _refused(what, CheckpointRefused(detail))


def _is_stored(checkpoint: Any) -> bool:
    if not isinstance(checkpoint, dict) or checkpoint.get("kind") != "stored":
        return False
    return bool(_STORED_ID.fullmatch(str(checkpoint.get("checkpoint_id"))))


def switched_on() -> bool:
    """True only when the setting is ``on``; unset, ``off`` and any other value (with one WARNING) are off."""
    raw = os.environ.get(SETTING_ENABLED)
    if raw not in (None, "on", "off"):
        logger.warning("%s=%r is not on or off; the checkpoint tools are not listed", SETTING_ENABLED, raw)
    return raw == "on"


def register(mcp):
    """Register the checkpoint tools with the MCP server."""

    @mcp.tool(
        title="Save a work checkpoint",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @graceful
    def memory_checkpoint_save(
        progress: str,
        next_action: Dict[str, Any],
        thread: Optional[str] = None,
        plan_id: Optional[str] = None,
        blocker: Optional[Dict[str, Any]] = None,
        sources: Optional[List[Dict[str, Any]]] = None,
        visibility: Optional[str] = None,
        created_by: str = "",
        agent_id: Optional[str] = None,
    ) -> str:
        """Save where work stands, so the next session starts from it.

        Use when stopping with work unfinished, becoming blocked, or before a context compaction.
        next_action is exactly one step: {"text", "action_kind": "task"|"wait"|"ask"|"other", "task_id"?}.
        blocker: {"text", "waiting_on": "owner"|"job"|"dependency"|"external", "task_id"?}.
        sources: [{"ref_type": "item"|"file"|"commit"|"url"|"job", "ref", "field": "progress"|"blocker"|"next_action"}];
        cite the reference only, never paste a note's text. visibility: "workspace" or "personal".
        """
        _refuse_empty("Checkpoint not saved", thread=thread, plan_id=plan_id)
        try:
            checkpoint = get_backend().checkpoint_save(
                progress=progress,
                next_action=next_action,
                thread=thread,
                plan_id=plan_id,
                blocker=blocker,
                sources=sources,
                visibility=visibility,
                created_by=created_by,
                agent_id=agent_id,
            )
        except CheckpointRefused as error:
            raise _refused("Checkpoint not saved", error) from error
        if not _is_stored(checkpoint):
            raise ToolError(NOT_CONFIRMED)
        return json.dumps(checkpoint, indent=2, default=str)

    @mcp.tool(
        title="Get the latest work checkpoint",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def memory_checkpoint_get(
        thread: Optional[str] = None,
        plan_id: Optional[str] = None,
    ) -> str:
        """Get the checkpoint to resume from: saved, else derived from an active plan, else none.

        Name the thread or plan_id when resuming named work.
        """
        _refuse_empty("Checkpoint not read", thread=thread, plan_id=plan_id)
        try:
            latest = get_backend().checkpoint_latest(thread=thread, plan_id=plan_id)
        except CheckpointRefused as error:
            raise _refused("Checkpoint not read", error) from error
        body = json.dumps(latest, indent=2, default=str)
        return f"{NO_CHECKPOINT}\n{body}" if latest["state"] == "none" else body
