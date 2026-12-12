"""Plain-text rendering of Chat API results for the model (short, one line per item)."""

from __future__ import annotations

MAX_TEXT = 2000


def format_spaces(data: dict) -> str:
    spaces = data.get("spaces", [])
    lines = [f"{len(spaces)} spaces:"]
    for s in spaces:
        label = s.get("displayName") or "(direct message)"
        lines.append(f"- {s.get('name', '?')} | {s.get('spaceType', '?')} | {label}")
    return _with_next(lines, data.get("nextPageToken"))


def format_messages(messages: list[dict], next_token: str | None) -> str:
    lines = [f"{len(messages)} messages:"]
    for m in messages:
        sender = m.get("sender") or {}
        who = sender.get("displayName") or sender.get("name") or "?"
        thread = (m.get("thread") or {}).get("name", "")
        text = str(m.get("text", ""))
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT] + f" [... {len(text) - MAX_TEXT} more chars]"
        lines.append(f"- {m.get('createTime', '?')} | {who} | {m.get('name', '?')} | thread {thread}\n  {text}")
    return _with_next(lines, next_token)


def format_members(data: dict) -> str:
    members = data.get("memberships", [])
    lines = [f"{len(members)} members:"]
    for mem in members:
        member = mem.get("member") or mem.get("groupMember") or {}
        who = member.get("displayName") or member.get("name") or "?"
        lines.append(f"- {who} | {member.get('type', '?')} | {mem.get('role', '?')}")
    return _with_next(lines, data.get("nextPageToken"))


def _with_next(lines: list[str], token: str | None) -> str:
    if token:
        lines.append(f"More: pass page_token={token}")
    return "\n".join(lines)
