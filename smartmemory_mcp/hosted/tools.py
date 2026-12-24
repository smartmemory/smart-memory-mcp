"""The hosted tool allowlist (S5, design.md §4).

Hosted mode is an explicit TOOL-level allowlist, not a module list and not a
tier gate (round 2, findings 3 and 8). A new tool added to a shared module is
therefore hidden on the hosted server by default, which is the safe direction.

Every name below survived an audit of what each tool actually calls: it must
work through `RemoteBackend` alone, touch no local filesystem path, and need no
`smartmemory` core import. The exclusions and their reasons are in design.md §4.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from mcp.types import ToolAnnotations

# --- the allowlist ---------------------------------------------------------------

MEMORY_TOOLS = (
    "memory_save",
    "memory_search",
    "memory_recall",
    "memory_ask",
    "read_around",
    "memory_get",
    "memory_explain",
    "memory_recall_pack",
    "memory_policy_bundle",
    "memory_update",
    "memory_supersede",
    "memory_delete",
    "memory_list",
    "memory_stats",
    "memory_save_conversation",
    "memory_search_by_metadata",
    "memory_feedback",
    # REL-MCP-2-0-12 M2 (PLAT-AUDIT-VERIFY-MCP-1): read-only, one GET on the per-call backend (the session's
    # workspace); the service keeps the Enterprise gate (402 -> refusal, never a verdict). Takes no path.
    "memory_audit_verify",
)
CODE_TOOLS = (
    "code_search",
    "code_dead_code",
    "code_dependencies",
    "code_upload",
    "code_effects",
)
AGENT_TOOLS = ("agent_set_recall_profile", "agent_get_recall_profile")
REASONING_TOOLS = ("reasoning_query_traces",)
# These decision tools dispatch exclusively through the authenticated backend.
DECISION_TOOLS = (
    "decision_create",
    "decision_supersede",
    "decision_list",
    "decision_search",
    "decision_get",
    "decision_effects",
    "decision_provenance",
    "decision_history",  # STUDIO-DECISION-VIEW-1
    "decision_sites",  # STUDIO-DECISION-VIEW-1
    # MCP-HOSTED-DECISION-TOOLS-REST-1: the decision actions. Each is one `RemoteBackend` call on its own service route
    # through the per-call backend (the workspace is the signed-in session's); none takes a path or reads local state,
    # and the service answers another workspace's id as not found. Writes are recorded as the connector acting for the
    # person; restore stays owner-only (the route's 403). `decision_reinforce` and `decision_contradict` are held OFF
    # this list until core checks their evidence id (`manager.py` "OPEN GAP"; review r1 MEDIUM 1).
    "decision_retract",
    "decision_restore",
    "decision_find_conflicts",
    "decision_link_evidence",
    "evidence_record",
    "decision_create_pending",
    "decision_resolve_requirement",
    "decision_try_activate",
)
# OUTREACH-MARIUS-HITL-SURFACE-1 p4: the review queue, so a replacement held for a person can be shown and settled
# from the hosted connector. Both go through `backend.request` on the per-call backend: the workspace is the
# session's and the settle body names no actor (the service records the caller: on this connector the session is a
# `connector`, not a person, part 7). The policy and approval tools in the same module stay local/remote-only
# (hidden here by the allowlist).
REVIEW_TOOLS = ("review_queue_list", "review_queue_settle")
# Registered by the hosted server itself; session-scoped, no backend route of
# their own beyond the workspace listing lookup. `switch_team` is the
# deprecated alias of `switch_workspace` (MCP-SWITCH-WORKSPACE-1, one release).
# `create_workspace` (WS-POLICY-10 B) creates the caller's private workspace and never writes the session record.
HOSTED_ONLY_TOOLS = (
    "whoami",
    "list_workspaces",
    "switch_workspace",
    "switch_team",
    "create_workspace",
)

HOSTED_TOOLS: frozenset[str] = frozenset(
    MEMORY_TOOLS
    + CODE_TOOLS
    + AGENT_TOOLS
    + REASONING_TOOLS
    + DECISION_TOOLS
    + REVIEW_TOOLS
    + HOSTED_ONLY_TOOLS
)

# Any parameter whose name reads like a filesystem location. The hosted
# container's disk is shared by every tenant, so a tool taking one of these is a
# cross-tenant read/write primitive. Asserted by a test over the LIVE schemas, so
# a newly added path-taking tool cannot reach hosted mode unnoticed.
PATH_PARAMETER_NAMES: frozenset[str] = frozenset(
    {
        "path",
        "file",
        "file_path",
        "directory",
        "memory_dir",
        "source_path",
        "archive_path",
        "files_modified",
    }
)


# Exact stored-field selectors, not filesystem capabilities. code_dependencies forwards
# file_path as a bound service query value and never opens it. Keep the name blacklist
# intact for every other tool/parameter pair. The wire and real-route tests prove this distinction.
STORED_SELECTOR_PARAMETERS: frozenset[tuple[str, str]] = frozenset(
    {("code_dependencies", "file_path")}
)


@dataclass(frozen=True)
class CapturedTool:
    """A registered callable and the metadata its hosted replacement must retain."""

    function: Callable[..., Any]
    title: str | None
    annotations: ToolAnnotations | None


class _CapturingRegistrar:
    """Registers on the real server AND keeps a handle on each tool function.

    The tool modules take the server as a parameter and only ever call
    `mcp.tool(...)`, so passing this proxy registers exactly as normal through
    the public API while giving the hosted builder the original callables to
    delegate to. Nothing is patched, and nothing is registered twice.
    """

    def __init__(self, mcp: Any) -> None:
        self._mcp = mcp
        self.captured: dict[str, CapturedTool] = {}

    def tool(self, *args: Any, **kwargs: Any) -> Any:
        # Bare `@mcp.tool` (no parentheses).
        if args and callable(args[0]) and not kwargs:
            fn = args[0]
            self.captured[fn.__name__] = CapturedTool(
                function=fn,
                title=None,
                annotations=None,
            )
            return self._mcp.tool(fn)

        def decorator(fn: Callable[..., Any]) -> Any:
            annotations = kwargs.get("annotations")
            if isinstance(annotations, dict):
                annotations = ToolAnnotations(**annotations)
            self.captured[kwargs.get("name") or fn.__name__] = CapturedTool(
                function=fn,
                title=kwargs.get("title"),
                annotations=annotations,
            )
            return self._mcp.tool(*args, **kwargs)(fn)

        return decorator

    def __getattr__(self, name: str) -> Any:
        return getattr(self._mcp, name)


# Every top-level key of a code bundle: what core's CodeIndexer.prepare_bundle can emit, plus the
# repo_identity the uploading client adds. Written out because this module imports no core.
# tests/test_hosted_tools_allowlist.py fails when core's indexer emits a key that is not here.
CODE_BUNDLE_KEYS = frozenset(
    {
        "repo",
        "entities",
        "relations",
        "commit_hash",
        "parse_summary",
        "repo_identity",
        "skipped_paths",
        "fingerprint_scheme",
        "older_fingerprints",
        "renames",
        "renames_base",
    }
)


def register_upload_tool(mcp: Any) -> None:
    """Register the bounded parsed-bundle tool, with no core or filesystem access."""
    from smartmemory_mcp.tools.common import get_backend, graceful

    @mcp.tool(
        title="Upload a parsed code index",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @graceful
    def code_upload(bundle: dict[str, Any]) -> dict[str, Any]:
        """Publish a client-parsed/resolved CODE-INGEST-SURFACES-1 bundle.

        Supply repo, entities, relations and, optionally, any other field the indexer or client
        adds: commit_hash, parse_summary, repo_identity, skipped_paths, fingerprint_scheme,
        older_fingerprints, renames, renames_base.
        No server checkout is read. Workspace is selected by the authenticated session. A repo
        name already claimed by a checkout identity requires the matching repo_identity
        (CODE-INDEXER-HARDEN-1).
        """
        unknown = sorted(str(key) for key in set(bundle) - CODE_BUNDLE_KEYS)
        if unknown:
            # Names only, bounded: the values may be source or paths.
            named = ", ".join(key[:64] for key in unknown[:10])
            raise ValueError(
                f"Code upload accepts only the parsed bundle envelope. Unknown key(s): {named}"
            )
        if (
            not isinstance(bundle.get("repo"), str)
            or not bundle["repo"].strip()
            or not bundle.get("entities")
        ):
            raise ValueError("Code upload requires repo and non-empty entities")
        if (
            len(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode())
            > 64 * 1024 * 1024
        ):
            raise ValueError("Code upload exceeds MAX_REQUEST_BODY_BYTES=67108864")
        if len({e["file_path"] for e in bundle["entities"]}) > 10000:
            raise ValueError("Code upload exceeds max_files=10000")
        backend = get_backend()
        if not backend.supports("request"):
            raise ValueError("Hosted upload requires the authenticated remote backend")
        return backend.request(
            "POST",
            "/memory/code/index",
            json=bundle,
            timeout=max(60, len(bundle["entities"]) // 50),
        )


def register_module_tools(mcp: Any) -> dict[str, CapturedTool]:
    """Register every module that CONTAINS an allowlisted tool.

    Modules bring siblings with them; the allowlist below removes those. Only
    modules with no local-only import at module scope are listed here.
    """
    from smartmemory_mcp.tools import (
        agent_tools,
        audit_tools,
        code_tools,
        decision_tools,
        memory_tools,
        reasoning_tools,
        review_tools,
        save_tools,
    )

    registrar = _CapturingRegistrar(mcp)
    register_upload_tool(registrar)
    memory_tools.register_free(registrar)
    memory_tools.register_pro(registrar)
    memory_tools.register_feedback(registrar)
    audit_tools.register(registrar)  # REL-MCP-2-0-12 M2
    save_tools.register_free(registrar)
    save_tools.register_pro(registrar)
    code_tools.register(registrar)
    from . import effects

    effects.register(registrar)
    agent_tools.register(registrar)
    reasoning_tools.register(registrar)
    decision_tools.register(registrar)
    review_tools.register(registrar)
    return registrar.captured


def apply_allowlist(mcp: Any) -> None:
    """Hide everything that is not on the allowlist.

    `enable(..., only=True)` is the synchronous visibility transform
    (`providers/base.py:573-620`); the earlier `await mcp.list_tools()` diff
    could not run inside a sync builder (round 3, must-fix 4).
    """
    mcp.enable(names=set(HOSTED_TOOLS), components={"tool"}, only=True)
