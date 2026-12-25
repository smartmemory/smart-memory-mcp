"""Evolution, clustering, and synthesis MCP tools."""

import logging
from typing import Any

from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from ..backends.models import partial_note, partial_reasons
from .common import get_backend, graceful

logger = logging.getLogger(__name__)

_NOTHING_RAN = {
    "no_workflow_installed": "no evolution steps are set up here",
    "workflow_executed_nothing": "every evolution step was skipped",
}

_NOTHING_TO_DO = {
    "no episodic memories": "there are no recent events to learn from",
    "no significant patterns detected": "no repeated pattern was found",
    "no entities with facts": "nothing has facts to summarize",
    "no entities meet min_facts_per_entity": "nothing has enough facts to summarize",
    "no opinions found": "there are no opinions to update",
}


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _cycle_answer(outcome) -> str:
    """Words for one evolution cycle outcome. A failed run raises, so it never reads as success."""
    if not isinstance(outcome, dict) or "status" not in outcome:
        return "The memory service did not report whether any memory evolution ran."
    status = outcome["status"]
    errors = outcome.get("errors") or {}
    if status == "ok" and not errors:
        return "Memory evolution cycle completed successfully."
    if status in ("ok", "partial"):
        return (
            f"Memory evolution ran in part: {_count(len(errors), 'step', 'steps')} failed. "
            "Check the server log for details."
        )
    if status == "noop" and not errors:
        why = _NOTHING_RAN.get(outcome.get("reason"), "the memory service did not say why")
        return f"Nothing ran: {why}. No memories were changed."
    raise ToolError("Memory evolution failed. Check the server log for details.")


def _evolver_answer(name: str, result) -> str:
    """Words for one evolver result (core's EvolverResult). A run that only failed raises."""
    data = result.to_dict() if hasattr(result, "to_dict") else result
    if not isinstance(data, dict):
        return f"{name}: the memory service did not report what happened."
    errors = data.get("errors") or {}
    counts = [
        (len(data.get(key) or []), verb)
        for key, verb in (("created_ids", "created"), ("updated_ids", "updated"), ("deleted_ids", "deleted"))
    ]
    changes = []
    for number, verb in counts:
        if number:
            noun = "" if changes else f"{'memory' if number == 1 else 'memories'} "
            changes.append(f"{number} {noun}{verb}")
    changed = ", ".join(changes)
    if errors:
        failed = f"{_count(len(errors), 'item', 'items')} failed"
        if not changed:
            raise ToolError(f"{name} failed: {failed}. Check the server log for details.")
        return f"{name} ran in part: {changed}, {failed}."
    if changed:
        return f"{name} completed: {changed}."
    for note in data.get("notes") or []:
        why = _NOTHING_TO_DO.get(str(note).split("=")[0])
        if why:
            return f"{name} had nothing to do: {why}."
    return f"{name} ran and reported no new or updated memories."


def _opinion_changes(result: Any) -> list[str]:
    """What a reinforcement run changed, as lines: ids and values, never an opinion's text.

    Empty when the installed ``smartmemory`` does not name its changes.
    """
    stats = getattr(result, "stats", None) or {}
    if "lowered" not in stats or "archived_ids" not in stats:
        return []
    lines: list[str] = []
    for title, rows, left_out in (
        (
            "Lowered",
            [f"{c['id']}: {c['from']:.2f} to {c['to']:.2f}" for c in stats["lowered"]],
            stats.get("lowered_left_out", 0),
        ),
        ("Archived", stats["archived_ids"], stats.get("archived_left_out", 0)),
    ):
        if rows:
            lines.append(f"{title} ({len(rows) + left_out}):")
            lines.extend(f"- {row}" for row in rows)
        if left_out:
            lines.append(f"- and {left_out} more, not listed here")
    if not lines:
        return ["No opinion was lowered or archived."]
    if stats["archived_ids"]:
        lines.append(
            "Archived opinions are kept but no longer show in a normal search. To see them, use memory_search "
            'with memory_type="opinion" and include_archived=true. To bring one back, use memory_update with '
            'its id and properties={"archived": false}.'
        )
    return lines


def register(mcp):
    """Register evolution tools with the MCP server."""

    @mcp.tool(
        title="Run memory evolution",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_trigger() -> str:
        """Trigger a memory evolution cycle. Evolution steps run only when they are set up;
        otherwise the answer says that nothing ran."""
        backend = get_backend()
        return _cycle_answer(backend.run_evolution_cycle())

    @mcp.tool(
        title="Run the deprecated dream phase",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_dream() -> str:
        """**Deprecated:** CORE-MEMORY-DYNAMICS-1 M1b moved routing to at-ingest
        via the ConsolidationRouter.  This tool is a no-op kept for caller
        compatibility."""
        logger.warning(
            "evolution_dream is deprecated (CORE-MEMORY-DYNAMICS-1 M1b) — no-op."
        )
        return (
            "Dream phase is deprecated. Routing happens at ingest via the "
            "ConsolidationRouter (CORE-MEMORY-DYNAMICS-1). Nothing to do."
        )

    @mcp.tool(
        title="Get evolution status",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_status() -> str:
        """Get status of memory evolution processes."""
        backend = get_backend()

        # CORE-MEMORY-DYNAMICS-1 M1b: "working" memory_type renamed to "pending".
        # A failed read is raised (see ``graceful``): it must not be reported as "idle".
        found = backend.search("*", memory_type="pending", top_k=100)
        partial = partial_reasons(found)
        pending_count = len(found or [])

        # a partial answer with nothing visible is not "idle": the count is a lower bound (U5.21 F1)
        status = "ready" if pending_count >= 1 else ("unknown" if partial else "idle")
        text = (
            f"Evolution status: {status}\n"
            f"Pending memory items (formerly 'working'): {pending_count}"
        )
        if partial:
            text += f"\n{partial_note(partial)} The pending count is a lower bound."
        return text

    @mcp.tool(
        title="Synthesize opinions",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_synthesize_opinions() -> str:
        """Run opinion synthesis — detect patterns in episodic memories and form opinions."""
        backend = get_backend()
        result = backend.run_evolver("opinion_synthesis", log=logger)
        return _evolver_answer("Opinion synthesis", result)

    @mcp.tool(
        title="Synthesize observations",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_synthesize_observations() -> str:
        """Run observation synthesis — create entity summaries from scattered facts."""
        backend = get_backend()
        result = backend.run_evolver("observation_synthesis", log=logger)
        return _evolver_answer("Observation synthesis", result)

    @mcp.tool(
        title="Reinforce opinions",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def evolution_reinforce_opinions() -> str:
        """Run opinion reinforcement — update confidence scores based on new evidence.

        An opinion without new support is lowered at most once per 30 days, so a repeated
        run changes nothing more. The answer names each opinion that was lowered (id, from,
        to) and each one that was archived, and says how to find archived ones.
        """
        backend = get_backend()
        result = backend.run_evolver("opinion_reinforcement", log=logger)
        return "\n".join(
            [_evolver_answer("Opinion reinforcement", result), *_opinion_changes(result)]
        )

    @mcp.tool(
        title="Cluster duplicate entities",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def clustering_run(distance_threshold: float = 0.1) -> str:
        """Run entity clustering/deduplication — merge duplicate entities by vector similarity."""
        backend = get_backend()
        result = backend.run_clustering()

        if result.get("error"):
            raise ToolError(f"Clustering failed: {result['error']}")

        merged = result.get("merged_count", 0)
        clusters = result.get("clusters_found", 0)
        total = result.get("total_entities", 0)
        if not total:
            return "Nothing to merge: there are no entities to compare."
        return (
            f"Clustering completed.\n"
            f"Total entities: {total}\n"
            f"Clusters found: {clusters}\n"
            f"Entities merged: {merged}"
        )
