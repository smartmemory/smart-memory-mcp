"""Audit chain verification tool (PLAT-AUDIT-VERIFY-MCP-1).

`memory_audit_verify` answers "was anything rewritten?". Remote backend: `GET /memory/audit/verify` (Enterprise; the
gate stays in the service). The answer is words naming the service's own state and its coverage, never a recomputed or
reordered state. Contract: `audit-verify-surface-contract.json` of PLAT-AUDIT-VERIFY-MCP-1.

Rules this keeps: a refusal (402, 503, any error) is never turned into a verdict; a partial page is never presented as a
whole-workspace verdict; local mode without the checkpoint store says so and gives no verdict; scope is the backend's own
workspace, never widened.
"""

from __future__ import annotations

from typing import Any, Optional

from mcp.types import ToolAnnotations

from smartmemory_mcp.tools.common import get_backend, graceful

VERIFY_PATH = "/memory/audit/verify"

# Keep in sync with CHAIN_UNAVAILABLE_PREFIX in smart-memory-service/memory_service/services/audit_verify.py.
CHAIN_UNAVAILABLE_PREFIXES = ("chain verification unavailable",)

ENTERPRISE_REFUSAL = (
    "Workspace chain verification is an Enterprise feature, so no verdict was given. "
    "Per-item chain status is free: call memory_explain with the memory id and read chain_verified."
)
UNAVAILABLE = "Chain verification could not run. No verdict was computed. Try again later."
LOCAL_NO_STORE = (
    "Workspace chain verification is unavailable: checkpoint store unavailable in local mode. "
    "No verdict was computed. Per-item status works here: pass item_id, or call memory_explain."
)


# 1. Words for one item ------------------------------------------------------------------------------------------------
def _field(body: dict[str, Any], key: str) -> Any:
    """A field from the top level, else from the nested `status_flags` (local explain keeps it there)."""
    if body.get(key) is not None:
        return body[key]
    flags = body.get("status_flags")
    return flags.get(key) if isinstance(flags, dict) else None


def _count(value: Any) -> int:
    return value if type(value) is int else 0


def _item_words(body: dict[str, Any], item_id: str) -> str:
    state = _field(body, "chain_state")
    verified = body.get("chain_verified")
    errors = _field(body, "resolution_errors") or []
    chain_errors = []
    warnings = []
    if isinstance(errors, list):
        for error in errors:
            if isinstance(error, str) and error.startswith(CHAIN_UNAVAILABLE_PREFIXES):
                chain_errors.append(error)
            else:
                warnings.append(str(error))
    unavailable = bool(chain_errors) or not isinstance(errors, list)
    warning = f" Provenance warning: {'; '.join(warnings)}." if warnings else ""
    prefix = _count(_field(body, "legacy_prefix_count"))
    if state is None:
        if verified is True:
            state = "verified"
        elif verified is False:
            state = "broken"
    if state == "verified" and verified is True:
        words = f"Item {item_id}: chain VERIFIED. Its hashed history is intact."
        if prefix > 0:
            start = _field(body, "coverage_start_version")
            where = f" Coverage starts at version {start}." if start is not None else ""
            words += (
                f" {prefix} earlier version(s) predate hashing and are NOT verified.{where}"
            )
        return words + warning
    if state == "broken" or verified is False:
        where = _field(body, "chain_break_at")
        reason = _field(body, "chain_break_reason")
        detail = "".join(
            [
                f" at {where}" if where is not None else "",
                f" ({reason})" if reason else "",
            ]
        )
        return f"Item {item_id}: chain BROKEN{detail}. Its history does not match its hashes."
    # Both remote legacy labels and local explain results need the same evidence.
    if (
        state in (None, "legacy")
        and "chain_verified" in body
        and verified is None
        and not unavailable
        and prefix > 0
        and _field(body, "chain_break_at") is None
    ):
        return (
            f"Item {item_id}: chain LEGACY. Nothing was hashed, so there is nothing to verify. "
            f"This is not a failure and it is not verified.{warning}"
        )
    if verified is None and (unavailable or state in (None, "legacy", "unavailable")):
        why = f" ({'; '.join(chain_errors)})" if chain_errors else ""
        return (
            f"Item {item_id}: the chain check could not run{why}. "
            f"No verdict was given: this is not verified and not a legacy result.{warning}"
        )
    return f"Item {item_id}: chain state '{state}' (chain_verified={verified!r}). Not a verified result."


# 2. Words for the workspace -------------------------------------------------------------------------------------------
def _coverage_lines(body: dict[str, Any]) -> list[str]:
    checked, total = body.get("items_checked"), body.get("items_total")
    cp = body.get("checkpoint")
    leaf = cp.get("leaf_count") if isinstance(cp, dict) else None
    missing = body.get("missing_since_checkpoint")
    n_missing = len(missing) if isinstance(missing, list) else 0
    lines: list[str] = []
    if checked is not None and total is not None:
        part = "PARTIAL: " if checked < total else ""
        lines.append(
            f"{part}{checked} of {total} surviving items checked (offset {body.get('item_offset', 0)})."
        )
        if checked < total:
            lines.append("This page is not a whole-workspace verdict; page with item_offset to cover the rest.")
    if (isinstance(leaf, int) and isinstance(total, int) and leaf != total) or n_missing:
        original = f"The checkpoint originally covered {leaf} items. " if leaf is not None else ""
        lines.append(
            f"{original}{n_missing} of them are missing now and cannot be checked by paging, "
            "so this is not full coverage of the checkpoint."
        )
    return lines


def _workspace_words(body: dict[str, Any]) -> str:
    state = body.get("state")
    if state == "no_digest":
        return f"Workspace chain: NO CHECKPOINT yet, nothing to verify against. {body.get('note') or ''}".strip()
    lines = [f"Workspace chain state: {str(state).upper()}"]
    cp = body.get("checkpoint")
    stamp = (cp or {}).get("started_at") if isinstance(cp, dict) else None
    window = body.get("unverified_window") or {}
    since = stamp or window.get("since")
    if since:
        lines[0] += f" against the checkpoint of {since}"
    lines.extend(_coverage_lines(body))
    if body.get("trust"):
        lines.append(f"Trust: {body['trust']}.")
    if window.get("post_sweep_write_count") is not None:
        lines.append(
            f"{window['post_sweep_write_count']} item(s) changed after the sweep (new items, or items whose latest "
            "version advanced; an item written several times counts once) and are outside this attestation."
        )
    for key, label in (
        ("diverging_items", "diverging"),
        ("legacy_items", "legacy"),
        ("unverifiable_items", "unverifiable"),
        ("missing_since_checkpoint", "missing since checkpoint"),
    ):
        if body.get(key):
            lines.append(f"{len(body[key])} {label} item(s): {', '.join(map(str, body[key][:10]))}")
    return " ".join(lines)


# 3. Refusals and errors -----------------------------------------------------------------------------------------------
def _refusal(result: dict[str, Any]) -> str:
    status = result.get("status_code")
    if status == 402:
        return ENTERPRISE_REFUSAL
    if status == 503:
        return UNAVAILABLE
    if status == 404:
        return "Not found: no memory with that id in this workspace. No verdict was given."
    return f"Audit verification failed: {result.get('error')}. No verdict was given."


def _is_remote(backend: Any) -> bool:
    from smartmemory_mcp.backends.remote import RemoteBackend

    return isinstance(backend, RemoteBackend)


# 4. Tool ----------------------------------------------------------------------------------------------------------------
def verify_text(
    backend: Any, item_id: Optional[str], item_limit: int, item_offset: int
) -> str:
    if _is_remote(backend):
        params: dict[str, Any] = {"item_limit": item_limit, "item_offset": item_offset}
        if item_id:
            params["item_id"] = item_id
        result = backend._request("GET", VERIFY_PATH, params=params)
        if not isinstance(result, dict) or "error" in result:
            return _refusal(result if isinstance(result, dict) else {"error": "empty reply"})
        if result.get("mode") == "item":
            return _item_words(result, item_id or result.get("item_id", "?"))
        return _workspace_words(result)
    if not item_id:
        return LOCAL_NO_STORE
    explained = backend.explain(item_id)
    if explained is None:
        return f"Memory item not found: {item_id}. No verdict was given."
    return _item_words(explained, item_id)


def register(mcp) -> None:
    @mcp.tool(
        title="Verify the audit chain",
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @graceful
    def memory_audit_verify(
        item_id: Optional[str] = None, item_limit: int = 100, item_offset: int = 0
    ) -> str:
        """Was anything rewritten? Verify the audit chain and say what was and was not checked.

        With item_id: that one memory's hashed history. Without it: the workspace, against the latest signed
        checkpoint (Enterprise). item_limit (1-500) and item_offset page the workspace check; a page that covers
        only part of the manifest says PARTIAL and is not a whole-workspace verdict. On a non-Enterprise plan the
        workspace check is refused and no verdict is given: use memory_explain (free) for one memory's chain status.
        """
        return verify_text(get_backend(), item_id, item_limit, item_offset)
