"""Shared utilities for unified MCP tool modules."""

import json
import functools
import logging
from typing import Any, Callable, Optional

from smartmemory_mcp.backends.dispatch import rebuild_lock, resolve_backend
from smartmemory_mcp.hosted.identity import resolve_hosted_backend

logger = logging.getLogger(__name__)

# BUG-MCP-WITHHELD-STATE-1 fix r1: the ONE withheld boundary. Every renderer that shows a stored record (search,
# recall, get, explain, decision reads) passes its output through ``withheld_view``.
WITHHELD_FLAG = "content_withheld"
WITHHELD_TEXT = "[unavailable: the text of this earlier version is withheld]"
# The only fields a withheld record keeps besides its status: ids and numbers, never text.
_WITHHELD_KEEP = (
    "item_id",
    "decision_id",
    "memory_type",
    "score",
    "matched_by",
    "version",
)


def is_withheld(item: Any) -> bool:
    """Core's "text withheld" marker, at the item root or in its metadata."""
    if not isinstance(item, dict):
        return False
    metadata = item.get("metadata")
    return bool(item.get(WITHHELD_FLAG)) or (
        isinstance(metadata, dict) and bool(metadata.get(WITHHELD_FLAG))
    )


def withheld_view(value: Any) -> Any:
    """``value`` as the model may see it: every withheld record, at any depth, is replaced by a status-only
    projection (allowlisted ids, ``content_withheld``, ``as_of_resolution="unavailable"``, the unavailable text);
    its reason, metadata, conflict, dates, hashes and every other field are dropped. Anything else is unchanged."""
    if is_withheld(value):
        out = {k: value[k] for k in _WITHHELD_KEEP if k in value}
        out.update(
            content=WITHHELD_TEXT,
            content_withheld=True,
            as_of_resolution="unavailable",
            metadata={},
        )
        if "content_preview" in value:
            out["content_preview"] = WITHHELD_TEXT
        return out
    if isinstance(value, dict):
        return {k: withheld_view(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [withheld_view(v) for v in value]
    return value


def read_metadata(item: Any, tool: str = "") -> Optional[dict]:
    """``item["metadata"]`` validated ONCE per item: a dict (``{}`` when absent or
    falsy) or ``None`` when it is truthy non-dict (str, list, int), with one
    WARNING. Callers keep the result and reuse it (a second call would warn
    again); on ``None`` they omit the metadata-dependent lines and keep the item's
    content, never inventing values (MCP-MEMGET-META-1 design, 8de1eee/60f70fb)."""
    md = item.get("metadata") if isinstance(item, dict) else None
    if not md:
        return {}
    if isinstance(md, dict):
        return md
    logger.warning(
        "%s item %s has %s metadata, not a dict; its metadata was not read",
        tool or "read tool",
        item.get("item_id"),
        type(md).__name__,
    )
    return None


def metadata_dict(item: Any, tool: str = "") -> dict:
    """``read_metadata`` for a read that only needs a dict (malformed reads as
    empty). Still one WARNING per call; do not call it twice on one item."""
    return read_metadata(item, tool) or {}


_UNSET = object()


_backend = None


def get_backend() -> Any:
    """Return the backend for this call.

    Hosted mode short-circuits the module singleton: the middleware bound a
    per-call, per-tenant backend to the contextvar and that instance is what
    every tool must use. Local/stdio behaviour below is unchanged.
    """
    hosted = resolve_hosted_backend()
    if hosted is not None:
        return hosted

    global _backend
    with rebuild_lock:
        if _backend is None:
            _backend = resolve_backend()
        return _backend


def commit_if_current(backend: Any, apply: Callable[[], None]) -> bool:
    """Run ``apply()`` under ``rebuild_lock`` only while ``backend`` is still the one
    every tool gets; return whether it ran.

    A tool that took ``get_backend()`` and then waited on the network can come back
    after ``memory_migrate`` rebuilt the process backend; writing onto the old
    object then changes nothing anyone uses (MCP-SWITCH-INFLIGHT-REBUILD-1). The
    rebuild clears this cache under the same lock, so the check and the write are
    atomic against it.
    """
    with rebuild_lock:
        if _backend is not backend:
            return False
        apply()
        return True


def target_workspace(backend: Any) -> str:
    """The workspace a write through ``backend`` lands in: name when known, else id (WS-ROUTING-5).

    Read before the write is sent, so the label is the one that call's ``X-Workspace-Id`` carries.
    """
    label = getattr(backend, "workspace_label", None)
    if callable(label):
        return str(label())
    from smartmemory_mcp.backends.local import LOCAL_WORKSPACE

    return f"{LOCAL_WORKSPACE} (local mode)"


def name_workspace(result: Any, workspace: str) -> Any:
    """Add the target workspace to a write tool's result: a text line, and a ``workspace`` field when structured."""
    from fastmcp.tools import ToolResult
    from mcp.types import TextContent

    line = f"Workspace: {workspace}"
    if isinstance(result, ToolResult):
        result.content = [*result.content, TextContent(type="text", text=line)]
        if isinstance(result.structured_content, dict):
            result.structured_content = {
                **result.structured_content,
                "workspace": workspace,
            }
        return result
    if isinstance(result, dict):
        return {**result, "workspace": workspace}
    return f"{result}\n{line}"


def reset_backend() -> None:
    """Clear cached backend (for testing)."""
    global _backend
    _backend = None


def _is_connection_error(exc: Exception) -> bool:
    """Detect infrastructure-related connection failures."""
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    msg = str(exc).lower()
    return any(
        s in msg
        for s in (
            "connection refused",
            "no route to host",
            "timed out",
            "connect error",
        )
    )


def checked_as_of(as_of):
    """The ``as_of`` argument of a dated read (SM-ASOF-DECISIONS-1), checked before any backend call.

    None stays None (now). Anything else must be an ISO 8601 instant; the original string is passed on unchanged
    (core and the service own the as-of semantics). An unparseable value is a ``ToolError`` naming it, never a
    silent "now".
    """
    if as_of is None:
        return None
    from datetime import datetime

    from fastmcp.exceptions import ToolError

    try:
        datetime.fromisoformat(str(as_of).strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ToolError(f"as_of is not an ISO 8601 timestamp: {as_of!r}") from exc
    return as_of


def dated(as_of) -> dict:
    """``{"as_of": as_of}`` when set, else ``{}``: a call without it stays byte-identical."""
    return {} if as_of is None else {"as_of": as_of}


def strict_read_error_text(code: str, message: str, extra: dict) -> str:
    """The tool error for a strict read refusal: ``<code>: <message>``, then the other fields as one JSON line.

    ``extra`` is passed through unchanged (``pairs``, ``reason``, ``method``, ``hint``, the not-checked count), so the
    local and the hosted path word the same refusal the same way.
    """
    text = f"{code}: {message}"
    return (
        text + "\n" + json.dumps(extra, sort_keys=True, default=str) if extra else text
    )


_STRICT_FIELDS = ("pairs", "reason", "method", "hint", "pairs_not_checked")


def graceful(func):
    """Wrap an MCP tool so an infrastructure failure is a ``ToolError`` with a helpful message.

    Never returned as text: a client reads text as success, so an agent believed a refused write was saved
    (BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1).
    """
    from fastmcp.exceptions import ToolError

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except NotImplementedError as e:
            raise ToolError(
                str(e) or "This tool is not available on the active backend."
            ) from e
        except ImportError as e:
            raise ToolError(
                "This tool requires the smartmemory package (not installed).\n"
                "Install with: pip install smartmemory\n"
                f"Detail: {e}"
            ) from e
        except Exception as e:
            if type(e).__name__ in (
                "RecallConflictError",
                "ConflictCheckUndecidedError",
            ):
                code = getattr(e, "error_code", None) or (
                    "recall_conflict"
                    if type(e).__name__ == "RecallConflictError"
                    else "conflict_check_undecided"
                )
                extra = {
                    n: getattr(e, n)
                    for n in _STRICT_FIELDS
                    if getattr(e, n, None) is not None
                }
                raise ToolError(strict_read_error_text(code, str(e), extra)) from e
            code = getattr(e, "code", None)
            if code in {
                "invalid_scoped_validity",
                "scoped_validity_conflict",
                "scoped_history_unavailable",
            }:
                raise ToolError(f"{code}: {e}") from e
            if _is_connection_error(e):
                raise ToolError(
                    "SmartMemory backend not reachable. Check that:\n"
                    "  - Local mode: smartmemory daemon is running (smartmemory start)\n"
                    "  - Remote mode: API is reachable and API key is valid"
                ) from e
            raise

    return wrapper


def scoped_options(
    *, business_scope=None, valid_at=None, scope_go_lives=None, valid_from=None
):
    """Validate U01 inputs without core installed, copy them and omit absent options.

    History conflicts and request-start defaults belong to core/service. This shared
    boundary validates only the portable wire values, never ownership or history.
    """
    from copy import deepcopy
    from datetime import datetime, timezone

    from fastmcp.exceptions import ToolError

    def refuse(message):
        raise ToolError(f"invalid_scoped_validity: {message}")

    def scope(value):
        if not isinstance(value, dict) or set(value) != {"site"}:
            refuse("business_scope requires only site")
        site = value["site"]
        if (
            not isinstance(site, str)
            or not site.strip()
            or len(site) > 128
            or "*" in site
            or "?" in site
        ):
            refuse("invalid exact site")
        return dict(value)

    def instant(value):
        try:
            if isinstance(value, datetime):
                parsed = value
            else:
                if not isinstance(value, str) or not any(
                    c in value for c in ("T", " ")
                ):
                    refuse("validity date needs a datetime")
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if isinstance(value, str):
                return value  # validated, backend owns UTC normalization
            return (
                parsed.replace(tzinfo=timezone.utc).isoformat()
                if parsed.tzinfo is None
                else parsed.astimezone(timezone.utc).isoformat()
            )
        except (ValueError, TypeError) as exc:
            raise ToolError(
                "invalid_scoped_validity: invalid validity datetime"
            ) from exc

    options = {}
    if business_scope is not None:
        options["business_scope"] = scope(business_scope)
    if valid_at is not None:
        options["valid_at"] = instant(valid_at)
    if valid_from is not None:
        options["valid_from"] = instant(valid_from)
    if scope_go_lives is not None:
        if valid_from is not None:
            refuse("valid_from and scope_go_lives are incompatible")
        if not isinstance(scope_go_lives, list) or not 1 <= len(scope_go_lives) <= 256:
            refuse("scope_go_lives requires 1 to 256 entries")
        entries, seen = [], set()
        for entry in scope_go_lives:
            if not isinstance(entry, dict) or set(entry) != {"scope", "valid_from"}:
                refuse("schedule entries require scope and valid_from only")
            qualifier = None if entry["scope"] is None else scope(entry["scope"])
            key = None if qualifier is None else qualifier["site"]
            if key in seen:
                refuse("duplicate schedule scope")
            seen.add(key)
            entries.append(
                {"scope": qualifier, "valid_from": instant(entry["valid_from"])}
            )
        options["scope_go_lives"] = entries
    return deepcopy(options)


def refuse_scoped_options(business_scope, valid_at):
    """Unsupported read surfaces must reject supplied qualifiers before backend work."""
    if business_scope is not None or valid_at is not None:
        from fastmcp.exceptions import ToolError

        raise ToolError(
            "invalid_scoped_validity: business_scope and valid_at are unsupported on this tool"
        )


def conflict_check_text(marker) -> str:
    """The ``mark`` setting's "could not decide" marker as one line, unchanged, or "" when there is none."""
    return "conflict_check: " + json.dumps(marker, sort_keys=True) if marker else ""


_HIDDEN_RULE = "a rule you cannot see"
_LINKING_ACTIONS = ("supersede", "replaced_by", "restore")
#: The answer to a review (BUG-DECISION-HISTORY-GAPS-1 r1 M1): ``asked_by`` is the proposer, ``answered_by`` who answered.
_ANSWER_ACTIONS = (
    "review_approved",
    "review_rejected",
    "review_kept_both",
    "review_out_of_date",
)
_NOT_RECORDED = "not recorded"


def who_text(decision):
    """STUDIO-DECISION-VIEW-1: who recorded a decision, what replaced it, who, when and why, in plain words.

    One renderer for every backend and tool (the one-call answer of ``decision_get`` and ``decision_provenance``).
    A field the answer does not carry prints nothing, so an older service reads exactly as before. A replacement or
    replaced rule the caller cannot read prints the frozen wording, with no id, text or link."""
    from .decision_attribution import attribution_text
    from .decision_statement import source_line

    get = (
        decision.get
        if isinstance(decision, dict)
        else (lambda k, d=None: getattr(decision, k, d))
    )
    lines = []
    if get("recorded_by"):
        who = f"Recorded by: {get('recorded_by')}"
        if get("recorded_for"):
            who += f" for {get('recorded_for')}"
        lines.append(who)
    if "created_at" in (decision if isinstance(decision, dict) else {}):
        created = get("created_at")
        lines.append(
            f"Recorded on: {created}"
            if created
            else "Recorded on: date unknown (before history was kept)"
        )
    if source := source_line(decision):
        lines.append(source)
    if names := attribution_text(decision):
        lines.append(names)
    replaced = get("replaced")
    status = get("status")
    label = get("display_status")
    if label is None and (
        status == "superseded" or (status == "active" and isinstance(replaced, dict))
    ):
        label = "replaced"
    if label == "replaced":
        lines.append("Status: replaced")
        if status == "active":
            lines.append(
                "The site schedule determines where this rule is still in force."
            )
    if isinstance(replaced, dict):
        when = f" on {replaced['at']}" if replaced.get("at") else ""
        if replaced.get("visible") is False:
            lines.append(f"This rule was replaced by {_HIDDEN_RULE}{when}.")
        else:
            text = f"Replaced by: {replaced.get('decision_id')}{when}"
            if replaced.get("by"):
                text += f" by {replaced['by']}"
            if replaced.get("reason"):
                text += f", reason: {replaced['reason']}"
            if replaced.get("how") == "review":
                text += " (a held proposal"
                if replaced.get("proposed_by"):
                    text += f" from {replaced['proposed_by']}"
                if replaced.get("approved_by"):
                    text += f", approved by {replaced['approved_by']}"
                text += ")"
            lines.append(text + ".")
    for link in get("replaces") or []:
        if not isinstance(link, dict):
            continue
        if link.get("visible") is False:
            lines.append(f"Replaces: {_HIDDEN_RULE}.")
            continue
        text = f"Replaces: {link.get('decision_id')}"
        if link.get("at"):
            text += f" on {link['at']}"
        if link.get("by"):
            text += f" by {link['by']}"
        if link.get("reason"):
            text += f", reason: {link['reason']}"
        lines.append(text + ".")
    return "\n".join(lines)


def history_text(decision_id, history):
    """STUDIO-DECISION-VIEW-1: a decision's history in plain words, newest first (one wording for every backend)."""
    lines = [f"History of {decision_id} (newest first):"]
    for entry in history.get("entries") or []:
        text = f"- {entry.get('at')} {entry.get('action')}"
        if entry.get("action") in _ANSWER_ACTIONS:
            # Never "by <proposer>": the proposer asked, someone else may have answered.
            if entry.get("asked_by"):
                text += f", asked by {entry['asked_by']}"
            if entry.get(
                "review_id"
            ):  # a review this reader may see; who answered, or that it was not recorded
                text += f", answered by {entry.get('answered_by') or _NOT_RECORDED}"
        else:
            if entry.get("asked_by"):
                text += f" by {entry['asked_by']}"
            if entry.get("approved_by"):
                text += f", approved by {entry['approved_by']}"
        if entry.get("reason"):
            text += f", reason: {entry['reason']}"
        if entry.get("related_decision_id"):
            text += f" (other decision: {entry['related_decision_id']})"
        elif (
            entry.get("action") in _LINKING_ACTIONS
            and entry.get("related_visible") is False
        ):
            # ``related_visible`` is false both for "no other decision" and for "one you cannot read": only an action
            # that always names another rule can mean the second.
            text += f" (other decision: {_HIDDEN_RULE})"
        old_text = entry.get("old_content")
        if (
            old_text is None
            and entry.get("action") in ("supersede", "replaced_by")
            and entry.get("related_visible")
        ):
            # The text the rule had at that change was not kept (a link older than its history); never today's text.
            entry = {**entry, "old_content": f"text at the time {_NOT_RECORDED}"}
        if (
            entry.get("old_content") is not None
            and entry.get("new_content") is not None
        ):
            text += (
                f"\n    was: {entry['old_content']}\n    now: {entry['new_content']}"
            )
        elif entry.get("old_content") is not None:
            text += f"\n    was: {entry['old_content']}"
        elif entry.get("new_content") is not None:
            text += f"\n    text: {entry['new_content']}"
        lines.append(text)
    if not history.get("entries"):
        lines.append("- no entries")
    start = history.get("start") or {}
    if start.get("note"):
        lines.append(start["note"])
    if history.get("truncated"):
        if history.get("next_cursor"):
            lines.append(
                f"More entries exist after the last one shown: ask again with cursor set to {history['next_cursor']}."
            )
        else:
            lines.append(
                "More entries exist before the last one shown: ask again with before set to its date."
            )
    return "\n".join(lines)


def _site_rule_text(rule):
    if not isinstance(rule, dict):
        return None
    name = rule.get("decision_id") if rule.get("visible") is not False else _HIDDEN_RULE
    return f"{name} (from {rule.get('from')})"


def sites_text(decision_id, sites):
    """STUDIO-DECISION-VIEW-1: which rule is in force at each site, in plain words (one wording for every backend)."""
    at = sites.get("at")
    if sites.get("all_sites"):
        return (
            f"All sites, from {sites.get('all_sites_from')}: decision {decision_id} has no site schedule, so one rule "
            f"applies everywhere (as of {at})."
        )
    lines = [f"Rule in force at each site on {at} (chain of {decision_id}):"]
    for row in sites.get("rows") or []:
        scope = row.get("scope") or {}
        label = f"site {scope['site']}" if scope.get("site") is not None else str(scope)
        in_force = _site_rule_text(row.get("in_force"))
        if in_force is None:
            lines.append(f"- {label}: no rule in force at {label} on {at}")
        else:
            text = f"- {label}: {in_force}"
            upcoming = _site_rule_text(row.get("next"))
            if upcoming:
                text += f"; next: {upcoming}"
            lines.append(text)
    if not sites.get("rows"):
        lines.append("- no sites listed")
    return "\n".join(lines)


def resolution_text(value, metadata=_UNSET):
    """Render only response diagnostics, identically for all backends.

    ``metadata``: the caller's already-validated ``read_metadata`` result (``None``
    = malformed, already warned), so one item never warns twice in one call."""
    if not isinstance(value, dict):
        return ""
    if metadata is _UNSET:
        metadata = read_metadata(value, "resolution_text")
    resolution = value.get("scoped_validity_resolution") or (metadata or {}).get(
        "scoped_validity_resolution"
    )
    if resolution is not None:
        lines = [f"scoped_validity_resolution: {resolution}"]
    else:
        label = value.get("as_of_resolution")
        lines = [] if label is None else [f"as_of_resolution: {label}"]
    # RECALL-CONFLICT-FLAG-1 D-0039 r1 (M2): conflict evidence renders with every other diagnostic.
    if conflict := value.get("conflict"):
        lines.append("conflict: " + json.dumps(conflict, sort_keys=True))
    return "\n".join(lines)
