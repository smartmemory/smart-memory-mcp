"""The Google Chat MCP server: Google sign-in per user, read tools, send tools (on by default).

Every tool builds its Chat client from the CALLER's own Google token (`_user_client`), after
checking the token's verified email is in an allowed domain. There is no other credential in this
process, so a user can only ever see what Google shows that user.
"""

from __future__ import annotations

# 1. Imports and constants ------------------------------------------------------------------
import logging
import re
from typing import Any
from urllib.parse import urlparse

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from mcp.types import ToolAnnotations
from starlette.middleware import Middleware
from starlette.routing import Route

from ..hosted.auth import build_client_storage
from ..hosted.ratelimit import HostedRateLimit
from .client import ChatApiError, ChatClient
from .config import GChatConfig
from .format import format_members, format_messages, format_spaces

logger = logging.getLogger(__name__)

SERVER_NAME = "google-chat"
REDIRECT_PATH = "/auth/callback"
MCP_PATH = "/mcp"
CHAT = "https://www.googleapis.com/auth/"
READ_SCOPES = [
    "openid",
    "email",
    CHAT + "chat.spaces.readonly",
    CHAT + "chat.messages.readonly",
    CHAT + "chat.memberships.readonly",
]
SEND_SCOPES = [CHAT + "chat.messages.create", CHAT + "chat.messages.reactions.create"]
SEARCH_MAX_SPACES = 20
SEARCH_MAX_PER_SPACE = 300
SEARCH_MAX_HITS = 50

INSTRUCTIONS = (
    "Google Chat for the signed-in user. Every call uses that user's own Google account, so only "
    "spaces they belong to are visible. Space names look like spaces/<id>; list spaces first."
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
SEND = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)


# 2. Auth -----------------------------------------------------------------------------------
def scopes_for(cfg: GChatConfig) -> list[str]:
    return [*READ_SCOPES, *SEND_SCOPES] if cfg.allow_send else list(READ_SCOPES)


def build_auth(cfg: GChatConfig, *, redis_store=None) -> GoogleProvider:
    """FastMCP's Google OAuth proxy: each user signs in with their own Google account."""
    return GoogleProvider(
        client_id=cfg.google_client_id,
        client_secret=cfg.google_client_secret,
        base_url=cfg.public_base_url,
        redirect_path=REDIRECT_PATH,
        required_scopes=scopes_for(cfg),
        allowed_client_redirect_uris=list(cfg.allowed_client_redirects),
        client_storage=build_client_storage(cfg, redis_store=redis_store),  # type: ignore[arg-type]
        jwt_signing_key=cfg.jwt_signing_key,
        require_authorization_consent=True,
    )


def check_identity(claims: dict[str, Any] | None, allowed_domains: tuple[str, ...]) -> str:
    """The caller's verified email, or a ToolError when it is missing, unverified or off-domain."""
    claims = claims or {}
    email = str(claims.get("email") or "").strip().lower()
    verified = claims.get("email_verified")
    if not email or "@" not in email or not (verified is True or str(verified).lower() == "true"):
        raise ToolError("Unauthorized: this Google account has no verified email.")
    if email.rsplit("@", 1)[1] not in allowed_domains:
        logger.warning("refused lost=tool_call reason=domain_not_allowed")
        raise ToolError("Unauthorized: this Google account's domain is not allowed on this server.")
    return email


def _user_client(cfg: GChatConfig, transport: Any = None) -> ChatClient:
    token = get_access_token()
    if token is None or not getattr(token, "token", None):
        raise ToolError("Unauthorized: sign in with Google first.")
    check_identity(getattr(token, "claims", None), cfg.allowed_domains)
    return ChatClient(token.token, cfg.chat_api_base, transport=transport)


async def _run(coro):
    try:
        return await coro
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except ChatApiError as exc:
        raise ToolError(str(exc)) from exc


# 3. Tools ----------------------------------------------------------------------------------
def register_tools(mcp: FastMCP, cfg: GChatConfig, transport: Any = None) -> None:
    """Read tools always; send, reply and react when `cfg.allow_send` (default on)."""

    @mcp.tool(name="gchat_list_spaces", annotations=READ_ONLY)
    async def gchat_list_spaces(page_size: int = 100, page_token: str | None = None) -> str:
        """List the Google Chat spaces, group chats and DMs you are a member of."""
        data = await _run(_user_client(cfg, transport).list_spaces(page_size, page_token))
        return format_spaces(data)

    @mcp.tool(name="gchat_list_messages", annotations=READ_ONLY)
    async def gchat_list_messages(
        space: str,
        start: str | None = None,
        end: str | None = None,
        thread: str | None = None,
        newest_first: bool = False,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> str:
        """Read messages in a space (spaces/<id>), optionally one thread and a time range (ISO times)."""
        client = _user_client(cfg, transport)
        data = await _run(client.list_messages(
            space, start=start, end=end, thread=thread, page_size=page_size,
            page_token=page_token, newest_first=newest_first,
        ))
        return format_messages(data.get("messages", []), data.get("nextPageToken"))

    @mcp.tool(name="gchat_get_message", annotations=READ_ONLY)
    async def gchat_get_message(name: str) -> str:
        """Read one message by its name (spaces/<id>/messages/<id>)."""
        data = await _run(_user_client(cfg, transport).get_message(name))
        return format_messages([data], None)

    @mcp.tool(name="gchat_list_members", annotations=READ_ONLY)
    async def gchat_list_members(space: str, page_size: int = 100, page_token: str | None = None) -> str:
        """List the members of a space (spaces/<id>)."""
        data = await _run(_user_client(cfg, transport).list_members(space, page_size, page_token))
        return format_members(data)

    @mcp.tool(name="gchat_search_messages", annotations=READ_ONLY)
    async def gchat_search_messages(
        text: str, spaces: list[str] | None = None, start: str | None = None, end: str | None = None,
    ) -> str:
        """Find messages containing `text` (case-insensitive) in your spaces, newest first.

        Google Chat has no full-text search for users, so this reads recent messages and matches
        them here: at most 20 spaces and 300 messages per space; the answer says what was scanned."""
        client = _user_client(cfg, transport)
        return await _run(_search(client, text, spaces, start, end))

    if cfg.allow_send:
        @mcp.tool(name="gchat_send_message", annotations=SEND)
        async def gchat_send_message(space: str, text: str) -> str:
            """Post a new message AS YOU in a space (spaces/<id>). Visible to everyone in it."""
            data = await _run(_user_client(cfg, transport).create_message(space, text))
            return f"Sent: {data.get('name', '?')}"

        @mcp.tool(name="gchat_reply_in_thread", annotations=SEND)
        async def gchat_reply_in_thread(thread: str, text: str) -> str:
            """Reply AS YOU in a thread (spaces/<id>/threads/<id>). Visible to everyone in the space."""
            space = "/".join((thread or "").strip().split("/")[:2])
            data = await _run(_user_client(cfg, transport).create_message(space, text, thread))
            return f"Sent: {data.get('name', '?')}"

        @mcp.tool(name="gchat_add_reaction", annotations=SEND)
        async def gchat_add_reaction(message: str, emoji: str) -> str:
            """React AS YOU to a message (spaces/<id>/messages/<id>) with one unicode emoji."""
            data = await _run(_user_client(cfg, transport).add_reaction(message, emoji))
            return f"Reacted: {data.get('name', '?')}"


async def _search(client: ChatClient, text: str, spaces, start, end) -> str:
    needle = (text or "").strip().lower()
    if not needle:
        raise ValueError("text must not be empty")
    if spaces:
        names = list(spaces)[:SEARCH_MAX_SPACES]
        total_spaces = len(spaces)
    else:
        listed = await client.list_spaces(100)
        all_names = [s.get("name", "") for s in listed.get("spaces", []) if s.get("name")]
        total_spaces = len(all_names)
        names = all_names[:SEARCH_MAX_SPACES]
    hits: list[dict] = []
    scanned = 0
    for space in names:
        token = None
        seen = 0
        while seen < SEARCH_MAX_PER_SPACE and len(hits) < SEARCH_MAX_HITS:
            page = await client.list_messages(
                space, start=start, end=end, page_size=100, page_token=token, newest_first=True,
            )
            msgs = page.get("messages", [])
            seen += len(msgs)
            hits.extend(m for m in msgs if needle in str(m.get("text", "")).lower())
            token = page.get("nextPageToken")
            if not token or not msgs:
                break
        scanned += seen
    head = (
        f"Scanned {scanned} messages in {len(names)} of {total_spaces} spaces "
        f"(limits: {SEARCH_MAX_SPACES} spaces, {SEARCH_MAX_PER_SPACE} per space, {SEARCH_MAX_HITS} hits)."
    )
    if len(names) < total_spaces:
        logger.warning("search_capped lost=spaces_not_scanned count=%s", total_spaces - len(names))
    return head + "\n" + format_messages(hits[:SEARCH_MAX_HITS], None)


# 4. App ------------------------------------------------------------------------------------
def build_server(cfg: GChatConfig, *, redis_store=None, transport: Any = None) -> FastMCP:
    mcp = FastMCP(
        SERVER_NAME,
        instructions=INSTRUCTIONS,
        auth=build_auth(cfg, redis_store=redis_store),
        mask_error_details=True,
    )
    register_tools(mcp, cfg, transport=transport)
    return mcp


def gchat_asgi_app(cfg: GChatConfig, **injection: Any):
    """THE served app: the MCP endpoint, the OAuth routes, and the flood brake."""
    mcp = build_server(cfg, **injection)
    app = mcp.http_app(path=MCP_PATH, middleware=[Middleware(HostedRateLimit, config=cfg)], stateless_http=False)
    _add_discovery_alias(app, cfg.public_base_url)
    return app


def _add_discovery_alias(app, public_base_url: str) -> None:
    """Serve the authorization-server metadata at the RFC 8414 path insertion too.

    Same as the /crm connector (smart-memory-ops sm_crm/public_http.py): the issuer is
    https://mcp.smartmemory.ai/gchat, a client looks for /.well-known/oauth-authorization-server/gchat
    at the host root, Caddy sends it here unstripped, and FastMCP mounts only the bare path."""
    base_path = urlparse(public_base_url).path.rstrip("/")
    if not base_path:
        return
    plain = "/.well-known/oauth-authorization-server"
    for route in list(app.router.routes):
        if getattr(route, "path", None) == plain:
            app.router.routes.append(Route(plain + base_path, endpoint=route.endpoint, methods=route.methods))
            return
    raise RuntimeError("FastMCP did not mount the authorization-server metadata route")


class _RedactTokens(logging.Filter):
    """Masks `access_token=...` in any record (FastMCP's Google check puts the token in a URL)."""

    _RE = re.compile(r"((?:access|refresh|id)_token=)[^&\s'\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "_token=" in msg:
            record.msg, record.args = self._RE.sub(r"\1[redacted]", msg), None
        return True


def configure_logging() -> None:
    """INFO for our code; HTTP client loggers (they log full URLs) at WARNING; tokens redacted."""
    logging.basicConfig(level=logging.INFO)
    for name in ("httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, _RedactTokens) for f in handler.filters):
            handler.addFilter(_RedactTokens())


def main() -> None:  # pragma: no cover - process entry point
    import uvicorn

    configure_logging()
    cfg = GChatConfig.from_env()
    logger.info("Starting Google Chat MCP on port %s (public base %s, send=%s).",
                cfg.port, cfg.public_base_url, cfg.allow_send)
    uvicorn.run(gchat_asgi_app(cfg), host="0.0.0.0", port=cfg.port)
