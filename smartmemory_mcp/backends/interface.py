"""MemoryBackend protocol — structural interface for local and remote backends."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .models import MemoryResult


# MCP-LOCAL-BROKEN-TOOLS-1: tools that register but only error in local mode.
# tool name -> the bug that breaks it. Empty since SM-LOCAL-TOOLS-1 fixed all fourteen; the
# mechanism stays for the next one. Each tool is its own capability (named after
# the tool, not a backend method): LocalBackend declares them unsupported, remote and
# hosted backends keep them. Delete a row here when its bug is fixed; the tool comes
# back in local mode with no other change. Tool names in capabilities.TOOL_CAPABILITIES.
LOCAL_BROKEN_TOOLS: dict[str, str] = {}


class DecisionRows(list):
    """The rows of a decision search, plus which of them match its topic.

    ``matched_ids``: the ids that match, ``[]`` for a measured "no match" (the rows are only the nearest ones), None when
    that cannot be told. The rows are never filtered by it."""

    def __init__(self, rows: Any = (), matched_ids: list[str] | None = None):
        super().__init__(rows)
        self.matched_ids = matched_ids


class EvidenceRefused(ValueError):
    """SM-EVIDENCE-TYPE-1: the store refused an evidence write or link, with the cause in the message.

    Local mode re-raises core's ValueError as this; remote mode raises it for the route's 404/409/422. A path-guard
    refusal (``path_guard.path_id``) stays a plain ValueError, so the tools render only store refusals as text.
    """


class DecisionRestoreRefused(ValueError):
    """DECISION-RESTORE-ONE-ACTION-1: the store refused a restore; ``code`` is one of the contract refusal codes
    (not_owner, not_retired, scheduled, replaced_again, replacement_unreadable). ``not_found`` is returned as None."""

    def __init__(
        self, code: str, message: str = "", newer_decision_id: str | None = None
    ):
        super().__init__(message or code)
        self.code = code
        self.newer_decision_id = newer_decision_id


class DecisionReplacementRefused(ValueError):
    """CORE-DECISION-CURRENT-BY-TIME-1: a saved decision named as the replacement cannot take the old one's place;
    nothing was written. ``code`` is ``same_record``, ``replacement_not_current`` or ``replacement_older`` (an
    unreadable or unknown replacement is "not found", None)."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


#: The answer codes the supersede route gives a refused saved replacement (409 ``{"code", "message"}``).
REPLACEMENT_REFUSAL_CODES = ("same_record", "replacement_not_current", "replacement_older")


def refuse_onto_extras(new_content: Any, new_decision_type: str, new_confidence: float, **fields: Any) -> None:
    """Refuse a replacement field sent with ``replacement_id``: the saved decision is linked as it is."""
    extra = sorted(name for name, value in fields.items() if value is not None)
    if new_content is not None:
        extra.insert(0, "new_content")
    if new_decision_type != "inference" or new_confidence != 0.8:
        extra.append("new_decision_type/new_confidence")
    if extra:
        raise TypeError(f"replacement_id names a saved decision; drop {', '.join(extra)}")


class DecisionAlreadyDecided(ValueError):
    """A re-sent decision change whose review is already settled: nothing is held, the outcome stands.

    Local mode re-raises core's ``AlreadyDecided`` as this; remote mode raises it for the 409 ``already_decided``.
    """

    def __init__(self, review_id: str, action: str | None, outcome: str):
        super().__init__(f"already decided: {outcome} (review {review_id})")
        self.review_id = review_id
        self.action = action
        self.outcome = outcome


class DecisionReplaceHeld(RuntimeError):
    """A general replace (``memory_supersede``) named a decision in a workspace that holds rule changes for a person.

    Nothing was written. ``str(self)`` is the store's own refusal ("use decision_supersede, which files the review"),
    shown to the assistant as is. Local mode re-raises core's ``GeneralReplaceRefused`` as this; remote mode raises it
    for the 409 ``decision_replace_held``.
    """


class DecisionConflict(ValueError):
    """DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the store refused a create (409 ``decision_conflict``) because the
    text contradicts rules in force. Nothing was stored.

    ``conflicts`` is the server's list of rules, each ``{id, content, kind, why?, dropped?}`` (``kind`` is ``replaces``
    or ``clash``); ``choices`` the accepted choices (``replace``, ``keep_both``, ``cancel``); ``str(self)`` the server's
    own message. Remote mode only: local mode runs no create check (Lite frozen).
    """

    def __init__(
        self, message: str, conflicts: list[dict[str, Any]], choices: list[str]
    ):
        super().__init__(message or "decision_conflict")
        self.conflicts = conflicts
        self.choices = choices


class DecisionConflictCheckUnavailable(RuntimeError):
    """DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the create's conflict check could not run to the end under the
    workspace's refuse setting (503, or 409 for a partial check, ``decision_conflict_check_unavailable``). Nothing was
    stored. ``check_error`` is core's code (``effects_preview_unavailable``, ``effects_judge_unavailable``,
    ``effects_check_partial``)."""

    def __init__(self, message: str, check_error: str | None = None):
        super().__init__(message or "decision_conflict_check_unavailable")
        self.check_error = check_error


class CheckpointRefused(ValueError):
    """CONTINUITY-MCP-1: the store refused a checkpoint call; nothing was written. ``code`` is a contract error code
    (checkpoint_invalid, plan_not_found, next_action_not_ready, checkpoints_off), ``detail`` the contract's Error
    detail (``code``, ``message``, and ``field`` or ``unmet_dependencies`` where they apply)."""

    def __init__(self, detail: dict[str, Any]) -> None:
        super().__init__(str(detail.get("message") or detail.get("code")))
        self.code = str(detail.get("code"))
        self.detail = detail


class BackendCapabilities:
    """Central capability check, including explicitly unsupported operations."""

    unsupported_capabilities: frozenset[str] = frozenset()
    #: DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the backend's store runs the create conflict check and reads
    #: ``conflict_choices``. Local mode does not (Lite frozen), so the tool refuses choices there instead of dropping them.
    create_conflict_check: bool = False

    @classmethod
    def supports(cls, method: str) -> bool:
        # Tool-level capabilities (LOCAL_BROKEN_TOOLS) have no backend method.
        return method not in cls.unsupported_capabilities and (
            method in LOCAL_BROKEN_TOOLS or callable(getattr(cls, method, None))
        )


@runtime_checkable
class MemoryBackend(Protocol):
    """Duck-typed interface that all backend implementations must satisfy.

    Tools call these methods without knowing whether the backend is local (in-process
    SmartMemory) or remote (REST API via httpx). Methods use **kwargs liberally so
    backends can accept extra parameters without protocol changes.
    """

    def supports(self, method: str) -> bool:
        """Whether this backend implements an operation."""
        ...

    # --- Core CRUD ---------------------------------------------------------------

    def add(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> dict[str, Any]:
        """Store a memory item."""
        ...

    def get(self, item_id: str, **kwargs: Any) -> MemoryResult | None:
        """Get a single memory by ID."""
        ...

    def update(self, item_id: str, **kwargs: Any) -> str | dict[str, Any]:
        """Update a memory item.

        An edit held for review is ``{"status": "held_for_review", "review_id", "item_id"}`` from every backend:
        nothing was written. An applied edit is the backend's own answer (local: text, remote: the service body).
        """
        ...

    def supersede(
        self, item_id: str, content: str, reason: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Replace a memory with a new version; the old one is kept and closed."""
        ...

    def delete(self, item_id: str, **kwargs: Any) -> dict[str, Any]:
        """Delete a memory item."""
        ...

    # --- Search & Recall ---------------------------------------------------------

    def search(self, query: str, top_k: int = 5, **kwargs: Any) -> list[MemoryResult]:
        """Semantic similarity search."""
        ...

    def search_by_metadata(
        self, metadata_key: str, metadata_value: str, top_k: int = 10, **kwargs: Any
    ) -> list[MemoryResult]:
        """Search by metadata key-value match."""
        ...

    def explain(self, memory_id: str, **kwargs: Any) -> dict[str, Any] | None:
        """Full provenance answer for one memory (PLAT-AUDITABLE-MEMORY-1 explain contract)."""
        ...

    def ask(
        self, question: str, limit: int = 5, *, reasoning: bool = True
    ) -> dict[str, Any]:
        """Answer with workspace evidence (DIST-LITE-9 ask-contract.json)."""
        ...

    def recall(self, cwd: str | None = None, top_k: int = 10, **kwargs: Any) -> str:
        """Recall recent and relevant memories, formatted as markdown."""
        ...

    def policy_bundle(
        self,
        workflow: str | None = None,
        domain: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Compile the active workspace's policy bundle for an enforcement runner."""
        ...

    # --- Pipeline ----------------------------------------------------------------

    def ingest_code(
        self,
        directory: str,
        repo: str,
        exclude_dirs: list[str] | None = None,
        languages: list[str] | None = None,
    ) -> Any:
        """Index a client checkout and return the core IndexResult summary fields."""
        ...

    def ingest(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> dict[str, Any] | str:
        """Ingest content through the full extraction pipeline."""
        ...

    def ingest_structured(
        self, data: dict[str, Any], schema: str | None = None, **kwargs: Any
    ) -> str:
        """Ingest structured data with an optional schema."""
        ...

    # --- Receipt-reading saves (U4.42-FU-TOOLS): the save tools' one seam ---------
    # Each returns a ``SaveReturn``: the legacy value on the legacy arm, the receipt plus its summary on the receipt arm.

    def add_with_receipt(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> Any:
        """``add`` that keeps the save receipt."""
        ...

    def ingest_with_receipt(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> Any:
        """``ingest`` that keeps the save receipt."""
        ...

    def ingest_structured_with_receipt(
        self, data: dict[str, Any], schema: str | None = None, **kwargs: Any
    ) -> Any:
        """``ingest_structured`` that keeps the save receipt."""
        ...

    def ingest_document_with_receipt(self, source: str, **kwargs: Any) -> Any:
        """``ingest_document`` that keeps the save receipt."""
        ...

    def ingest_conversation_with_receipt(self, turns: list, **kwargs: Any) -> Any:
        """``ingest_conversation_sync`` that keeps the save receipt."""
        ...

    def ingest_document(
        self,
        source: str,
        *,
        source_type: str = "auto",
        chunk_size: int = 2000,
        chunk_strategy: str = "paragraph",
        reference: bool = False,
    ) -> dict[str, Any]:
        """Return document_id, chunk_ids, and a status:

        ingested: a new document and its chunks were created.
        existing: the document was already fully present.
        resumed: a prior incomplete ingest created its missing chunks.
        """
        ...

    def ingest_conversation_sync(
        self,
        turns: list,
        session_boundaries: list | None = None,
        conversation_id: str | None = None,
        session_dates: list | None = None,
        turns_per_chunk: int = 15,
        max_chunk_chars: int = 12000,
        max_concurrent: int = 4,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Ingest a conversation as session chunks (RLM-1g)."""
        ...

    # --- Collection operations ---------------------------------------------------

    def list_memories(self, **kwargs: Any) -> dict[str, Any] | list[MemoryResult]:
        """List memory items, preserving pagination metadata when available."""
        ...

    def clear_user_memories(self, **kwargs: Any) -> dict[str, Any]:
        """Delete all memories for the current user."""
        ...

    def get_all_items_debug(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Return all items including internal nodes (debug only)."""
        ...

    def stats(self, **kwargs: Any) -> dict[str, Any]:
        """Return memory statistics (total, by type, health score)."""
        ...

    # --- Evolution & clustering --------------------------------------------------

    def run_evolution_cycle(self, **kwargs: Any) -> dict[str, Any]:
        """Run a full evolution cycle across all evolvers."""
        ...

    # CORE-MEMORY-DYNAMICS-1 M1b: commit_working_to_episodic / commit_working_to_procedural
    # removed from the protocol. The core façades are gone — the ConsolidationRouter
    # now routes pending items at ingest. Backends that previously implemented these
    # methods should drop them; callers should use add()/ingest() with
    # memory_type="pending".

    def run_evolver(self, evolver_name: str, **kwargs: Any) -> dict[str, Any]:
        """Run a specific evolver by name."""
        ...

    def run_clustering(self, **kwargs: Any) -> dict[str, Any]:
        """Run clustering analysis on stored memories."""
        ...

    # --- Insight & reflection ----------------------------------------------------

    def reflect(self, **kwargs: Any) -> dict[str, Any]:
        """Generate reflections from stored memories."""
        ...

    def summary(self, **kwargs: Any) -> dict[str, Any]:
        """Generate a summary of stored memories."""
        ...

    def orphaned_notes(self, **kwargs: Any) -> list[MemoryResult]:
        """Find notes without links to other memories."""
        ...

    def find_old_notes(self, **kwargs: Any) -> list[MemoryResult]:
        """Find notes that haven't been accessed recently."""
        ...

    # --- Personalization ---------------------------------------------------------

    def personalize(self, query: str, **kwargs: Any) -> dict[str, Any]:
        """Personalize a response using stored memory context."""
        ...

    def update_from_feedback(
        self, item_id: str, feedback: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Update a memory item based on user feedback."""
        ...

    # --- Grounding & linking -----------------------------------------------------

    def ground(self, item_id: str, **kwargs: Any) -> dict[str, Any]:
        """Ground a memory item with external references."""
        ...

    def link(self, source_id: str, target_id: str, **kwargs: Any) -> dict[str, Any]:
        """Create a link between two memory items."""
        ...

    def add_edge(
        self, source_id: str, target_id: str, relation: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Add a typed edge between two items in the knowledge graph."""
        ...

    def get_links(self, item_id: str, **kwargs: Any) -> list[MemoryResult]:
        """Get all links for a memory item."""
        ...

    def get_neighbors(self, item_id: str, **kwargs: Any) -> dict[str, Any]:
        """Get neighboring nodes in the knowledge graph."""
        ...

    def find_shortest_path(
        self, source_id: str, target_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Find the shortest path between two nodes in the graph."""
        ...

    # --- Retrieval feedback (SELF-IMPROVE-6) -------------------------------------

    def submit_feedback(
        self, search_session_id: str, result_used: list[str], **kwargs: Any
    ) -> dict[str, Any]:
        """Submit result-selection feedback for a completed search session."""
        ...

    # --- Decision lifecycle (MCP-REMOTE-DECISIONS-1) -------------------------------
    #
    # Every method here returns a PLAIN DICT in `Decision.to_dict()` shape (or a
    # list of them, or a bool), never a core `Decision` object. That is what makes
    # the rendered tool output byte-identical between local and remote mode: the
    # tool formats one shape and neither branch on `_mem` nor re-implement
    # rendering. Absence is `None`; every other failure raises.

    def decision_create(self, content: str, **kwargs: Any) -> dict[str, Any]:
        """Create a decision. Returns at least decision_id/decision_type/confidence.

        ``source_type`` "explicit" is sent only for a decision the user stated (MCP-DECISION-CAPTURE-GAPS-1).

        Remote mode: a create that contradicts rules in force raises ``DecisionConflict`` (nothing stored); the
        caller sends the same create again with ``conflict_choices`` ({rule id: {"choice": ..., "scope"?: ...}}).
        A check that cannot run raises ``DecisionConflictCheckUnavailable``. The reply of a choice may carry
        ``status`` ``cancelled`` / ``superseded`` / ``held_for_review`` / ``scheduled`` and ``replaced``."""
        ...

    def decision_effects(self, decision_id: str) -> dict[str, Any]:
        """Read the standing DecisionEffectsSnapshot for a saved decision."""
        ...

    def decision_effects_preview(self, text: str) -> dict[str, Any]:
        """Read the DecisionEffectsSnapshot for unsaved text."""
        ...

    def decision_get(
        self,
        decision_id: str,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> dict[str, Any] | None:
        """Full `Decision.to_dict()`, or None when the decision does not exist (at `as_of` when set)."""
        ...

    def decision_list(
        self,
        domain: str | None = None,
        decision_type: str | None = None,
        min_confidence: float = 0.0,
        limit: int = 50,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Decisions in one lifecycle state, filtered: `status` None or "active" (default), "superseded",
        "retracted" or "pending" (OUTREACH-MARIUS-HITL-SURFACE-1 p4). `as_of` lists the ones that held that
        state at that instant (SM-ASOF-DECISIONS-1)."""
        ...

    def decision_search(
        self,
        topic: str,
        limit: int = 20,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> list[dict[str, Any]]:
        """Active decisions related to a topic (active at `as_of` when set)."""
        ...

    def decision_supersede(
        self,
        decision_id: str,
        new_content: str | None,
        reason: str,
        new_decision_type: str = "inference",
        new_confidence: float = 0.8,
        rejected_alternatives: list[str] | None = None,
        rationale: str | None = None,
        constraints: list[str] | None = None,
        scope_go_lives: list[dict[str, Any]] | None = None,
        valid_from: str | None = None,
        recommended_by: str | None = None,
        decided_by: str | None = None,
        replacement_id: str | None = None,
        source_type: str | None = None,
    ) -> dict[str, Any] | None:
        """{old_decision_id, new_decision_id, status}, or None when absent. With ``replacement_id`` (a decision already
        saved, CORE-DECISION-CURRENT-BY-TIME-1) it is linked, never rewritten: ``new_content`` is None and no replacement
        field is given (else ``TypeError``, :func:`refuse_onto_extras`); a refusal raises
        :class:`DecisionReplacementRefused`. ``source_type`` "explicit" = the user stated the replacement; the answer
        carries the ``source_type`` that was recorded when the store says it."""
        ...

    def decision_retract(self, decision_id: str, reason: str) -> dict[str, Any] | None:
        """{decision_id, status}, or None when the decision does not exist."""
        ...

    def decision_restore(self, decision_id: str, reason: str) -> dict[str, Any] | None:
        """DECISION-RESTORE-ONE-ACTION-1: {decision_id, status, replacement_decision_id}, None when absent; a refusal
        raises DecisionRestoreRefused."""
        ...

    def decision_history(
        self,
        decision_id: str,
        limit: int | None = None,
        before: str | None = None,
        as_of: str | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any] | None:
        """STUDIO-DECISION-VIEW-1: {decision_id, entries, start, truncated, next_cursor} (newest first; pass next_cursor as cursor for the next page), None when the decision is
        absent or not readable by the caller."""
        ...

    def decision_sites(
        self,
        decision_id: str,
        at: str | None = None,
        scopes: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """STUDIO-DECISION-VIEW-1: {decision_id, at, all_sites, all_sites_from, rows} (one row per site), None when the
        decision is absent or not readable by the caller."""
        ...

    def decision_reinforce(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any] | None:
        """{decision_id, confidence, reinforcement_count}, or None when absent."""
        ...

    def decision_contradict(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any] | None:
        """{decision_id, confidence, contradiction_count}, or None when absent."""
        ...

    def decision_link_evidence(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any]:
        """SM-EVIDENCE-TYPE-1: link a stored evidence node (node id or ``ev:`` ref) to a live decision.

        {decision_id, evidence_id (the node id), evidence_ids, confidence}; confidence is unchanged. Raises
        EvidenceRefused naming the refusal: decision or evidence not found, a node of another type, an ended decision.
        """
        ...

    def decision_provenance(
        self,
        decision_id: str,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> dict[str, Any] | None:
        """{decision, reasoning_trace, evidence, superseded, superseded_by}, or None when absent (at `as_of`)."""
        ...

    def evidence_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """SM-EVIDENCE-TYPE-1: store one Compose ``ev:`` record as an `evidence` node (idempotent on its id).

        The contract's evidence_response: {evidence_id, evidence_ref, kind, subject, checker, observed_at,
        checked_at, checks, payload, record}. Raises EvidenceRefused for a malformed record or a different body
        under a stored id.
        """
        ...

    def decision_find_conflicts(self, decision_id: str) -> dict[str, Any] | None:
        """{decision_id, conflicts, count}, or None when the decision is absent."""
        ...

    def decision_create_pending(
        self,
        content: str,
        requirements: list[dict[str, Any]],
        domain: str | None = None,
        tags: list[str] | None = None,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        """Full `Decision.to_dict()` of the new pending decision."""
        ...

    def decision_resolve_requirement(
        self, decision_id: str, requirement_id: str, memory_id: str
    ) -> bool:
        """True when the requirement was found and marked resolved."""
        ...

    def decision_try_activate(self, decision_id: str) -> bool | None:
        """True when the pending decision became active; None when no decision of that id can be read."""
        ...

    # --- Patterns, plans, anchors, failure journal (SM-LOCAL-TOOLS-1) ------------
    # Plain dicts/lists/strings, as the decision block. Local runs the core managers on
    # the real store; remote raises NotImplementedError (no client for the routes yet).

    def pattern_query(
        self,
        scope: str | None = None,
        severity: str | None = None,
        free_text: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]: ...

    def pattern_get(self, pattern_id: str) -> dict[str, Any] | None: ...

    def pattern_list(self, limit: int = 200) -> list[dict[str, Any]]: ...

    # Pattern writes (SM-PATTERN-CRUD-1, OWNER D-0089): local runs core over the user's own
    # store, remote calls /memory/patterns and never imports core. Absence is None; a
    # protected field raises ValueError.

    def pattern_create(
        self,
        title: str,
        content: str,
        severity: str = "warn",
        scope: list[str] | None = None,
        examples: list[dict[str, Any]] | None = None,
        rationale: str = "",
    ) -> dict[str, Any]:
        """Create a pattern; ``source`` is this MCP process's provenance tag."""
        ...

    def pattern_update(
        self, pattern_id: str, /, **fields: Any
    ) -> dict[str, Any] | None:
        """Change fields (version bumps, ``updated_by`` recorded); None when absent."""
        ...

    def pattern_retire(
        self, pattern_id: str, reason: str = "retired via MCP"
    ) -> dict[str, Any] | None:
        """Soft retract: ``{pattern_id, status: 'retracted'}``, or None when absent."""
        ...

    def pattern_seed(self, directory: str) -> dict[str, Any]:
        """Seed from ``<directory>/MEMORY.md`` and its in-dir linked files: ``{created, skipped}``."""
        ...

    def plan_create(
        self,
        title: str,
        tasks: list[dict[str, Any]] | None = None,
        context: str = "",
        created_by: str = "",
    ) -> dict[str, Any]: ...

    def plan_get(self, plan_id: str) -> dict[str, Any] | None: ...

    def plan_active(self) -> list[dict[str, Any]]: ...

    def plan_update_task(self, plan_id: str, task_id: str, status: str) -> None: ...

    def checkpoint_save(
        self,
        progress: str,
        next_action: dict[str, Any],
        thread: str | None = None,
        plan_id: str | None = None,
        blocker: dict[str, Any] | None = None,
        sources: list[dict[str, Any]] | None = None,
        visibility: str | None = None,
        created_by: str = "",
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        """The contract's Checkpoint. Raises CheckpointRefused; nothing is stored then."""
        ...

    def checkpoint_latest(self, thread: str | None = None, plan_id: str | None = None) -> dict[str, Any]:
        """The contract's LatestResponse: ``{"state": found|derived|none, "checkpoint": ...}``."""
        ...

    def anchor_set(self, content: str, anchor_type: str, session_id: str) -> str: ...

    def anchor_list(
        self, session_id: str = "", anchor_type: str | None = None
    ) -> list[dict[str, Any]]: ...

    def anchor_clear(
        self, session_id: str = "", anchor_type: str | None = None
    ) -> int: ...

    def anchor_graduate(self, session_id: str = "") -> list[str]: ...

    def anchor_check_drift(
        self, session_id: str, recent_outputs: list[str]
    ) -> list[dict[str, Any]]: ...

    def log_failure(
        self, error_type: str, content: str, context: str, **kwargs: Any
    ) -> str: ...

    def check_failure(
        self, error_type: str, context: str, top_k: int = 3
    ) -> list[dict[str, Any]]: ...
