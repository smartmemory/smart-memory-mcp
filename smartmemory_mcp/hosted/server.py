"""The hosted MCP server (S5, design.md §4).

`build_hosted_server` assembles the whole thing: the auth chain, the identity
middleware, the allowlisted tool surface, and the hosted-only session tools.
There is exactly ONE served ASGI object, `hosted_asgi_app`, so the rate-limit
tests drive the same app uvicorn does (round 2 finding 2 / round 3 must-fix 2).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from key_value.aio.protocols.key_value import AsyncKeyValue
from mcp.types import ToolAnnotations

from ..backends.remote import MISSING_TEAMS_SCOPE, routed_by_lines
from ..health import register_health
from ..instructions import HOSTED_INSTRUCTIONS
from ..tools.common import get_backend, graceful
from ..tool_trace import ToolTraceMiddleware
from ..tools.lexical_contract import validate_channel_weights
from .auth import build_auth
from .config import HostedConfig
from .exchange import DEFAULT_EXCHANGE_CACHE, ExchangeCache
from .identity import current_identity, set_hosted_mode
from .middleware import HostedIdentityMiddleware, HostedSessionSelectionError
from .ratelimit import hosted_asgi_middleware
from ..workspace_select import (
    ALIAS_NOTICE,
    format_created_workspace,
    format_workspace_rows,
    refuse,
    resolve_workspace,
    warn_alias_once,
)
from .tools import CapturedTool, apply_allowlist, register_module_tools

logger = logging.getLogger(__name__)

# The hosted caller's key is the one in its MCP client config, not a `login` call.
HOSTED_MISSING_TEAMS_SCOPE = (
    "your API key lacks the read:teams scope, which listing your workspaces needs. "
    "Create a key with Read teams enabled and use it in your MCP client config."
)


SERVER_NAME = "smartmemory"
# The MCP `serverInfo.title` is the human display name; `name` stays the stable id.
SERVER_TITLE = "SmartMemory"

HOSTED_REFUSAL = "{what} is not available on the hosted server."

_SWITCH_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def build_hosted_server(
    cfg: HostedConfig,
    *,
    redis_store: AsyncKeyValue | None = None,
    exchange_cache: ExchangeCache | None = None,
    api_transport: Any = None,
) -> FastMCP:
    """Build the hosted FastMCP server. Injection points exist for tests only."""
    cache = DEFAULT_EXCHANGE_CACHE if exchange_cache is None else exchange_cache
    auth = build_auth(cfg, redis_store=redis_store)
    if api_transport is not None:
        auth.verifiers[0]._transport = api_transport

    identity_middleware = HostedIdentityMiddleware(
        cfg, cache=cache, transport=api_transport
    )
    mcp = FastMCP(
        SERVER_NAME,
        instructions=HOSTED_INSTRUCTIONS,
        auth=auth,
        middleware=[identity_middleware, ToolTraceMiddleware()],
        # The hosted variants of memory_search and memory_recall deliberately
        # supersede the ones their module registers. "replace" is fastmcp's
        # supported route for that (`local_provider.py:186-200`); there is no
        # per-decorator override.
        on_duplicate="replace",
        # Review r1 MEDIUM 2: an unexpected exception reaches the client as "Error calling tool '<name>'" only;
        # `HostedIdentityMiddleware` lets through what our own code raised (`hosted/errors.py`).
        mask_error_details=True,
    )
    # fastmcp 4.0.x has no `title` constructor argument, but its low-level server
    # reads `.title` when it builds `serverInfo` (mcp `lowlevel/server.py:629-638`).
    mcp._mcp_server.title = SERVER_TITLE

    # From here on, an unidentified tool call is a hard failure rather than a
    # fall-through to the process singleton or to environment credentials.
    set_hosted_mode(True)

    originals = register_module_tools(mcp)
    _register_hosted_tools(mcp, originals, identity_middleware)
    register_health(mcp, mode="hosted")
    apply_allowlist(mcp)
    return mcp


def _register_hosted_tools(
    mcp: FastMCP,
    originals: dict[str, CapturedTool],
    identity_middleware: HostedIdentityMiddleware,
) -> None:
    """Session tools and the two guarded overrides."""

    @mcp.tool(
        name="whoami",
        title="Who am I",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    async def hosted_whoami(ctx: Context) -> str:
        """Show the current hosted session: user, workspace, and auth kind."""
        identity = current_identity.get()
        if identity is None:
            raise ToolError("Unauthorized: no identity bound to this call")
        verified = identity.verified
        # The middleware already read the saved pick (SM20-WS-ROUTING-PARITY-1) before building this call's backend.
        team_id = identity.team_id
        return "\n".join(
            [
                f"User: {verified.email or verified.user_id}",
                f"User ID: {verified.user_id}",
                f"Tenant: {verified.tenant_id}",
                f"Workspace: {team_id}",
                f"Auth: {verified.kind}",
                "Backend: hosted (mcp.smartmemory.ai)",
                routed_by_lines(identity.backend.routed_by),
            ]
        )

    @mcp.tool(
        name="list_workspaces",
        title="List workspaces",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    async def hosted_list_workspaces(ctx: Context) -> str:
        """List the workspaces you can switch to; the current one is marked."""
        identity = current_identity.get()
        rows, why = _list_workspace_rows()
        if rows is None:
            raise ToolError(f"Could not list your workspaces: {why}")
        return format_workspace_rows(rows, identity.team_id if identity else "")

    @mcp.tool(
        name="create_workspace",
        title="Create private workspace",
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    async def hosted_create_workspace(
        name: str, ctx: Context, description: Optional[str] = None
    ) -> str:
        """Create a private workspace that only you can see, and return its id.

        Does not switch this session: call switch_workspace with the returned id
        to write there. Agent keys and workspace-bound keys are refused by the server.
        """
        if not name or not name.strip():
            raise ToolError("Could not create the workspace: name is required.")
        backend = get_backend()
        row, why = backend.create_workspace(name.strip(), description)
        if row is None:
            # The hosted api_url is the internal svc-api address: never shown to a hosted caller.
            why = why.replace(f" at {backend._api_url}", "")
            raise ToolError(f"Could not create the workspace: {why}")
        return format_created_workspace(row)

    async def switch_session_workspace(ref: str, ctx: Context) -> str:
        """The one hosted switch: membership-checked, saved server-side (WS-ROUTING-4).

        The selection is a `routing_sessions` record keyed by the caller and this MCP client
        (`mcp:<clientInfo.name>`), written through `PUT /memory/routing/session`, so it survives a
        reconnect and an MCP process restart. svc-api re-checks membership and refuses a
        workspace-bound key; on any refusal the previous workspace stays active.
        """
        identity = current_identity.get()
        previous = identity.team_id if identity is not None else ""
        if not ref or not ref.strip():
            raise ToolError(
                refuse(
                    "workspace is required (a workspace id or name).", previous
                ).message
            )
        rows, why = _list_workspace_rows()
        if rows is None:
            raise ToolError(refuse(why, previous).message)
        workspace_id, detail = resolve_workspace(rows, ref, id_key="workspace_id")
        if workspace_id is None:
            raise ToolError(refuse(detail, previous).message)
        try:
            await identity_middleware.set_session_team(ctx, workspace_id)
        except HostedSessionSelectionError as exc:
            raise ToolError(refuse(str(exc), previous).message) from exc
        return f"Switched to workspace: {detail}. The next request uses it."

    @mcp.tool(
        name="switch_workspace",
        title="Switch workspace",
        annotations=_SWITCH_ANNOTATIONS,
    )
    async def hosted_switch_workspace(workspace: str, ctx: Context) -> str:
        """Switch to another workspace you belong to, by id or name.

        The selection is saved server-side for you and this MCP client: it
        survives a reconnect and a server restart, and never leaks into another
        user's calls. On failure the previous workspace stays active.
        """
        return await switch_session_workspace(workspace, ctx)

    @mcp.tool(
        name="switch_team",
        title="Switch team (deprecated)",
        annotations=_SWITCH_ANNOTATIONS,
    )
    async def hosted_switch_team(team_id: str, ctx: Context) -> str:
        """Deprecated alias of switch_workspace; removed next release. team_id is a workspace id or name."""
        warn_alias_once()
        return f"{ALIAS_NOTICE}\n{await switch_session_workspace(team_id, ctx)}"

    original_search = originals["memory_search"]

    @mcp.tool(
        name="memory_search",
        title=original_search.title,
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def hosted_memory_search(
        query: str,
        top_k: int = 5,
        memory_type: Optional[str] = None,
        enable_hybrid: bool = True,
        catalog_mode: bool = True,
        decompose: bool = False,
        channel_weights: Optional[dict] = None,
        multi_hop: bool = False,
        max_hops: int = 3,
        budget_ms: int = 1500,
        cite: bool = False,
        as_of_date: Optional[str] = None,
        as_of_strict: bool = False,
        fail_if_conflicted: bool = False,
        include_superseded: bool = False,
        include_retracted: bool = False,
        include_archived: bool = False,
        business_scope: Optional[dict[str, Any]] = None,
        valid_at: Optional[str] = None,
    ):
        """Search memories using semantic similarity with optional hybrid mode.

        valid_at (ISO datetime) asks what was in force on that date.
        as_of_date asks what had been recorded by then. Both together are an AND.
        business_scope selects an exact site with sponsor fallback.

        Hosted note: `cite=True` is not available — citation formatting runs in
        the `smartmemory` core package, which the hosted server does not ship.
        """
        validate_channel_weights(channel_weights)
        if cite:
            # Refused explicitly rather than silently ignored: the caller asked
            # for citations and must know it did not get them (round 3, M5).
            raise ToolError(HOSTED_REFUSAL.format(what="cite=True"))
        return original_search.function(
            query=query,
            top_k=top_k,
            memory_type=memory_type,
            enable_hybrid=enable_hybrid,
            catalog_mode=catalog_mode,
            decompose=decompose,
            channel_weights=channel_weights,
            multi_hop=multi_hop,
            max_hops=max_hops,
            budget_ms=budget_ms,
            cite=False,
            as_of_date=as_of_date,
            as_of_strict=as_of_strict,
            fail_if_conflicted=fail_if_conflicted,
            include_superseded=include_superseded,
            include_retracted=include_retracted,
            include_archived=include_archived,
            business_scope=business_scope,
            valid_at=valid_at,
        )

    original_recall = originals["memory_recall"]

    @mcp.tool(
        name="memory_recall",
        title=original_recall.title,
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def hosted_memory_recall(
        query: str,
        session_id: Optional[str] = None,
        top_k: int = 10,
        cite: bool = False,
    ):
        """Recall recent and relevant memories for the current context.

        Hosted note: this always takes the remote recall path. The alternative
        branch builds a working context through the `smartmemory` core
        activation scorer (round 4, note 2), which the hosted server does not
        ship — so `session_id` and `cite=True` are refused rather than silently
        downgraded.
        """
        if session_id:
            raise ToolError(HOSTED_REFUSAL.format(what="session_id"))
        if cite:
            raise ToolError(HOSTED_REFUSAL.format(what="cite=True"))
        if top_k < 1:
            return "top_k must be at least 1."
        return get_backend().recall(cwd=query, top_k=top_k)


def _list_workspace_rows() -> tuple[list[dict[str, Any]] | None, str]:
    """Workspaces the caller may switch to, or (None, why the listing failed).

    `GET /memory/workspaces`, the same listing stdio uses (`RemoteBackend._fetch_workspaces`), sent with no
    `X-Workspace-Id`. Before WS-ROUTING-5 hosted read the caller's Teams (`GET /memory/teams`) and treated each
    `team_id` as a workspace id (MCP-TOOL-SURFACE-1 section 2): an independent workspace shared to a Team was missing,
    and a Team id that is not a workspace id could be offered. svc-api still re-checks membership on the switch
    (`PUT /memory/routing/session`) and on every request.
    """
    backend = get_backend()
    rows, why = backend._fetch_workspaces()
    if rows is None and why == MISSING_TEAMS_SCOPE:
        # The hosted caller's key lives in its MCP client config, not a `login` call.
        return None, HOSTED_MISSING_TEAMS_SCOPE
    # The hosted api_url is the internal svc-api address: never shown to a hosted caller.
    return rows, why.replace(f" at {backend._api_url}", "")


def hosted_asgi_app(cfg: HostedConfig, **injection: Any):
    """THE served app. `run_hosted` and every test drive this same object."""
    mcp = build_hosted_server(cfg, **injection)
    return mcp.http_app(
        middleware=hosted_asgi_middleware(cfg),
        stateless_http=False,
    )


def run_hosted(cfg: HostedConfig) -> None:  # pragma: no cover - process entry point
    """Serve the hosted app with uvicorn directly (not `mcp.run()`).

    `mcp.run()` would build its own app and the ASGI rate-limit middleware would
    never be attached to what is actually served.
    """
    import uvicorn

    logger.info(
        "Starting hosted SmartMemory MCP on port %s (public base %s).",
        cfg.hosted_port,
        cfg.public_base_url,
    )
    uvicorn.run(hosted_asgi_app(cfg), host="0.0.0.0", port=cfg.hosted_port)
