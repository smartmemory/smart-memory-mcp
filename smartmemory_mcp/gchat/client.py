"""A small Google Chat REST client that acts with ONE user's own OAuth token.

Maya's client (maya `gateways/gchat/gateway.py` `_chat_call`) is bound to the app's service account
and lives in another repo; this one keeps its conventions (base URL override, a WARNING naming what
was lost on every failed call) for user tokens. Every resource name and time a caller passes is
checked before it reaches a URL or a list filter, so no input can steer a call to another path or
widen a filter.
"""

from __future__ import annotations

# 1. Imports and constants ------------------------------------------------------------------
import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_ID = r"[A-Za-z0-9_-]+"
SPACE_RE = re.compile(rf"^spaces/{_ID}$")
THREAD_RE = re.compile(rf"^spaces/{_ID}/threads/{_ID}$")
MESSAGE_RE = re.compile(rf"^spaces/{_ID}/messages/[A-Za-z0-9_.-]+$")
MAX_PAGE_SIZE = 100
TIMEOUT_S = 20.0


class ChatApiError(Exception):
    """A Chat API call failed. `status` 0 = no answer (network); else Google's HTTP status."""

    def __init__(self, status: int, what: str, detail: str = "") -> None:
        self.status = status
        super().__init__(f"Google Chat {what} failed ({status or 'no response'}){': ' + detail if detail else ''}")


# 2. Input checks ---------------------------------------------------------------------------
def check_name(value: str, pattern: re.Pattern[str], kind: str) -> str:
    value = (value or "").strip()
    if not pattern.fullmatch(value) or any(part.strip(".") == "" for part in value.split("/")):
        raise ValueError(f"{kind} must look like {pattern.pattern[1:-1].replace(_ID, '<id>')}, got {value!r}")
    return value


def rfc3339(value: str | None, field: str) -> str | None:
    """Parse an ISO time and re-render it, so only a clean timestamp ever enters a filter."""
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO time like 2026-12-01T00:00:00Z, got {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def message_filter(start: str | None, end: str | None, thread: str | None) -> str:
    parts = []
    if (s := rfc3339(start, "start")) is not None:
        parts.append(f'createTime > "{s}"')
    if (e := rfc3339(end, "end")) is not None:
        parts.append(f'createTime < "{e}"')
    if thread:
        parts.append(f"thread.name = {check_name(thread, THREAD_RE, 'thread')}")
    return " AND ".join(parts)


def _page_size(value: int | None, default: int) -> int:
    return max(1, min(int(value or default), MAX_PAGE_SIZE))


# 3. Client ---------------------------------------------------------------------------------
class ChatClient:
    """Chat API calls made with `token` (the signed-in user's Google access token)."""

    def __init__(self, token: str, base_url: str, transport: Any = None) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def _call(self, method: str, path: str, what: str, *, params=None, body=None) -> dict:
        url = f"{self._base}/v1/{path}"
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=self._transport) as http:
                resp = await http.request(method, url, headers=self._headers, params=params, json=body)
        except httpx.HTTPError as exc:
            logger.warning("api_failed lost=%s reason=%s", what, type(exc).__name__)
            raise ChatApiError(0, what) from exc
        if resp.status_code >= 400:
            detail = _error_message(resp)
            logger.warning("api_failed lost=%s status=%s", what, resp.status_code)
            raise ChatApiError(resp.status_code, what, detail)
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            logger.warning("api_failed lost=%s reason=bad_response_body", what)
            raise ChatApiError(resp.status_code, what, "unreadable response")
        return data

    async def list_spaces(self, page_size: int | None = None, page_token: str | None = None) -> dict:
        params = {"pageSize": _page_size(page_size, 100)}
        if page_token:
            params["pageToken"] = page_token
        return await self._call("GET", "spaces", "spaces.list", params=params)

    async def list_messages(
        self,
        space: str,
        *,
        start: str | None = None,
        end: str | None = None,
        thread: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
        newest_first: bool = False,
    ) -> dict:
        space = check_name(space, SPACE_RE, "space")
        if thread and not thread.startswith(space + "/"):
            raise ValueError("thread must belong to the given space")
        params: dict[str, Any] = {"pageSize": _page_size(page_size, 50)}
        if flt := message_filter(start, end, thread):
            params["filter"] = flt
        if newest_first:
            params["orderBy"] = "createTime desc"
        if page_token:
            params["pageToken"] = page_token
        return await self._call("GET", f"{space}/messages", "spaces.messages.list", params=params)

    async def get_message(self, name: str) -> dict:
        name = check_name(name, MESSAGE_RE, "message")
        return await self._call("GET", name, "spaces.messages.get")

    async def list_members(self, space: str, page_size: int | None = None, page_token: str | None = None) -> dict:
        space = check_name(space, SPACE_RE, "space")
        params: dict[str, Any] = {"pageSize": _page_size(page_size, 100)}
        if page_token:
            params["pageToken"] = page_token
        return await self._call("GET", f"{space}/members", "spaces.members.list", params=params)

    async def create_message(self, space: str, text: str, thread: str | None = None) -> dict:
        space = check_name(space, SPACE_RE, "space")
        if not (text or "").strip():
            raise ValueError("text must not be empty")
        body: dict[str, Any] = {"text": text}
        params: dict[str, Any] = {}
        if thread:
            if not check_name(thread, THREAD_RE, "thread").startswith(space + "/"):
                raise ValueError("thread must belong to the given space")
            body["thread"] = {"name": thread}
            params["messageReplyOption"] = "REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD"
        return await self._call("POST", f"{space}/messages", "spaces.messages.create", params=params, body=body)

    async def add_reaction(self, message: str, emoji: str) -> dict:
        message = check_name(message, MESSAGE_RE, "message")
        emoji = (emoji or "").strip()
        if not emoji or len(emoji) > 16 or any(c.isspace() for c in emoji):
            raise ValueError("emoji must be a single unicode emoji, e.g. \U0001F44D")
        body = {"emoji": {"unicode": emoji}}
        return await self._call("POST", f"{message}/reactions", "spaces.messages.reactions.create", body=body)


def _error_message(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {})
        return str(err.get("message", ""))[:200]
    except (ValueError, AttributeError):
        return ""
