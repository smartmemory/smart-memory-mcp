"""Checkpoint MCP tools (CONTINUITY-MCP-1; CORE-PLAN-NEXT-LOOP-1 contract ``mcp.tools``).

A checkpoint records where a line of work stands: progress, what blocks it and exactly one next action. A save never
edits an earlier checkpoint. Both backends return the contract's own JSON.
"""

import json
from typing import Any, Dict, List, Optional

from mcp.types import ToolAnnotations

from ..backends.interface import CheckpointRefused
from .common import get_backend, graceful

NO_CHECKPOINT = "No checkpoint."


def _refused(what: str, error: CheckpointRefused) -> str:
    return f"{what} ({error.code}): {error}\n{json.dumps({'detail': error.detail})}"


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
            return _refused("Checkpoint not saved", error)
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
        try:
            latest = get_backend().checkpoint_latest(thread=thread, plan_id=plan_id)
        except CheckpointRefused as error:
            return _refused("Checkpoint not read", error)
        body = json.dumps(latest, indent=2, default=str)
        return f"{NO_CHECKPOINT}\n{body}" if latest["state"] == "none" else body
