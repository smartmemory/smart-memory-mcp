"""Advertise optional tools only when the active backend implements them."""

import logging

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware

from smartmemory_mcp.backends.interface import LOCAL_BROKEN_TOOLS
from smartmemory_mcp.tools.common import get_backend

logger = logging.getLogger(__name__)

# Keep the mapping explicit: REST's `request` is a branch with local fallbacks,
# whereas these tools depend on a specific backend operation in every mode.
TOOL_CAPABILITIES = {
    "memory_save_document": "ingest_document_with_receipt",
    "code_blame": "blame_code",
    "code_read_transcript": "read_transcript_centered",
    "peer_chat": "peer_chat",
    # BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1: operations with no remote implementation. RemoteBackend declares
    # them unsupported; a tool that calls several is named by the first one it cannot do without.
    "memory_anchor_set": "anchor_set",
    "memory_anchor_list": "anchor_list",
    "memory_anchor_clear": "anchor_clear",
    "memory_anchor_graduate": "anchor_graduate",
    "memory_anchor_check_drift": "anchor_check_drift",
    "memory_plan_create": "plan_create",
    "memory_plan_active": "plan_active",
    "memory_plan_update_task": "plan_update_task",
    "memory_log_failure": "log_failure",
    "memory_check_failure": "check_failure",
    "evolution_trigger": "run_evolution_cycle",
    "evolution_synthesize_opinions": "run_evolver",
    "evolution_synthesize_observations": "run_evolver",
    "evolution_reinforce_opinions": "run_evolver",
    "clustering_run": "run_clustering",
    "insight_health": "summary",
    "insight_reflect": "reflect",
    "insight_maintenance_status": "orphaned_notes",
    "insight_personalize": "personalize",
    "insight_feedback": "update_from_feedback",
    "insight_ground": "ground",
    # MCP-LOCAL-BROKEN-TOOLS-1: one capability per tool, named after the tool. Local
    # declares them unsupported; the bug behind each is in LOCAL_BROKEN_TOOLS.
    **{tool: tool for tool in LOCAL_BROKEN_TOOLS},
}


class BackendCapabilityMiddleware(Middleware):
    """Resolve at listing/call time, preserving lazy backend initialization."""

    def __init__(self):
        self._warned_hidden: frozenset[str] = frozenset()

    async def on_list_tools(self, context, call_next):
        tools = await call_next(context)
        if not any(tool.name in TOOL_CAPABILITIES for tool in tools):
            return tools
        backend = get_backend()
        visible = [
            tool
            for tool in tools
            if tool.name not in TOOL_CAPABILITIES
            or backend.supports(TOOL_CAPABILITIES[tool.name])
        ]
        self._warn_hidden_broken(tools, visible)
        return visible

    def _warn_hidden_broken(self, tools, visible):
        """Say once which known-broken tools this backend hides, and why."""
        kept = {tool.name for tool in visible}
        hidden = frozenset(
            tool.name
            for tool in tools
            if tool.name in LOCAL_BROKEN_TOOLS and tool.name not in kept
        )
        if not hidden or hidden == self._warned_hidden:
            return
        self._warned_hidden = hidden
        logger.warning(
            "Hiding %d tools that fail on this backend (MCP-LOCAL-BROKEN-TOOLS-1): %s",
            len(hidden),
            "; ".join(
                f"{name} ({LOCAL_BROKEN_TOOLS[name]})" for name in sorted(hidden)
            ),
        )

    async def on_call_tool(self, context, call_next):
        capability = TOOL_CAPABILITIES.get(context.message.name)
        if capability and not get_backend().supports(capability):
            raise ToolError(
                f"{context.message.name} is not supported by the active backend."
            )
        return await call_next(context)
