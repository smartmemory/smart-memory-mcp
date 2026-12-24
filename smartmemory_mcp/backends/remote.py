"""RemoteBackend — httpx client to the SmartMemory hosted API.

Extracted from server.py. Session state is instance-level (not module globals).
_request() returns error dicts except hosted auth failures and unconfirmed add outcomes.
"""

from __future__ import annotations

from smartmemory_mcp.tools.lexical_contract import validate_channel_weights
from smartmemory_mcp.result_labels import supersession_label

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import httpx

from smartmemory_mcp.tool_trace import tool_headers
from smartmemory_mcp.tools.common import scoped_options

from .interface import (
    BackendCapabilities,
    CheckpointRefused,
    DecisionRows,
    DecisionAlreadyDecided,
    DecisionReplacementRefused,
    REPLACEMENT_REFUSAL_CODES,
    refuse_onto_extras,
    DecisionConflict,
    DecisionConflictCheckUnavailable,
    DecisionReplaceHeld,
    DecisionRestoreRefused,
    EvidenceRefused,
)
from .local import SaveReturn
from .models import CodeIngestResult, MemoryResult, normalize_item, normalize_items
from .path_guard import path_id
from .receipts import read_wire_save
from smartmemory_mcp.workspace_select import SwitchResult, refuse, resolve_workspace

logger = logging.getLogger(__name__)


_STRICT_READ_ERRORS = ("recall_conflict", "conflict_check_undecided")


def _raise_recall_conflict(response: httpx.Response) -> None:
    """Preserve strict read refusals as MCP tool errors, never successful error dicts.

    Both 409s of a strict read: ``recall_conflict`` (a proven disagreement) and ``conflict_check_undecided`` (the check
    could not decide, BUG-FAIL-IF-CONFLICTED-SOURCE-DATE-1). The rest of the body (``pairs``, ``reason``, ``method``,
    ``hint``, the not-checked count) follows the message as one JSON line, unchanged.
    """
    if response.status_code != 409:
        return
    try:
        body = response.json()
    except ValueError:
        return
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict) and detail.get("error") in _STRICT_READ_ERRORS:
        from fastmcp.exceptions import ToolError

        from smartmemory_mcp.tools.common import strict_read_error_text

        raise ToolError(
            strict_read_error_text(
                detail["error"],
                str(detail.get("message", "Strict recall refused")),
                {k: v for k, v in detail.items() if k not in ("error", "message")},
            )
        )


@dataclass(frozen=True)
class LoginResult:
    """Outcome of ``RemoteBackend.login``: ``ok`` only when the service confirmed the key."""

    ok: bool
    message: str


DEFAULT_API_URL = "https://api.smartmemory.ai"

# `GET /memory/workspaces` is scoped `read:teams`; the web onboarding key and the
# service default mint `read:memories` only (MCP-SWITCH-READ-TEAMS-REFUSAL-1).
MISSING_TEAMS_SCOPE = (
    "your API key lacks the read:teams scope, which listing your workspaces needs. "
    "Create a key with Read teams enabled and run login(api_key) with it."
)


WORKSPACE_ENV = "SMARTMEMORY_WORKSPACE_ID"
LEGACY_TEAM_ENV = "SMARTMEMORY_TEAM_ID"
_warned_env_conflict = False


def env_workspace() -> tuple[str, str]:
    """(workspace id, env var name) from the environment, or ("", "") when neither is set.

    One rule on every install shape (MCP-WORKSPACE-ENV-PRECEDENCE-1): a live
    `switch_workspace` > `SMARTMEMORY_WORKSPACE_ID` > the legacy `SMARTMEMORY_TEAM_ID`
    > the workspace saved in the smartmemory config > the account default
    (`/auth/me`). When both variables are set and differ, one WARNING per process
    names both. Before MCP-SWITCH-FALLBACK-ENV-HINT-1 the legacy name won, so a user
    told to set the new one stayed on the old workspace silently.
    """
    global _warned_env_conflict
    workspace = os.environ.get(WORKSPACE_ENV, "")
    legacy = os.environ.get(LEGACY_TEAM_ENV, "")
    if workspace and legacy and workspace != legacy and not _warned_env_conflict:
        _warned_env_conflict = True
        logger.warning(
            "%s=%r and %s=%r differ; using %s (the legacy %s is ignored while it is set).",
            WORKSPACE_ENV,
            workspace,
            LEGACY_TEAM_ENV,
            legacy,
            WORKSPACE_ENV,
            LEGACY_TEAM_ENV,
        )
    if workspace:
        return workspace, WORKSPACE_ENV
    if legacy:
        return legacy, LEGACY_TEAM_ENV
    return "", ""


def env_workspace_id() -> str:
    """The workspace id from the environment (`env_workspace` without the name)."""
    return env_workspace()[0]


# WS-ROUTING-5 on 2.0 (shape B, s1-chat 2026-11-09): every remote and hosted call names its client in `X-SM-Client`
# (contract `client_key.grammar`, `mcp:<clientInfo.name>`). It is a hint the 2.0 service ignores and grants nothing; it
# lets main's `routing_probable_echo_total` and a later resolver tell MCP traffic apart. `X-Workspace-Id` sourcing is
# unchanged on 2.0: a tool argument, then the saved pick, then the session team. A stdio process has one client and no
# handshake name at backend build time, so it sends `mcp:stdio`; hosted sets `mcp:<clientInfo.name>` per call.
CLIENT_KEY_FALLBACK = "mcp:stdio"

# Where this session's `X-Workspace-Id` came from, as whoami shows it. A tool argument wins for one call only.
ROUTED_BY_ARGUMENT = "tool argument"
ROUTED_BY_PICK = "saved pick (switch_workspace)"
ROUTED_BY_CONFIG = "config/env"
ROUTED_BY_DEFAULT = "default"
ROUTED_BY_HOW = {
    ROUTED_BY_ARGUMENT: "This call only; the next call without one uses the session workspace.",
    ROUTED_BY_PICK: "Change it with switch_workspace(workspace).",
    ROUTED_BY_CONFIG: (
        f"Set by {WORKSPACE_ENV} or the saved smartmemory config; "
        "switch_workspace(workspace) overrides it for this session."
    ),
    ROUTED_BY_DEFAULT: "Your account default; switch_workspace(workspace) picks another.",
}


def routed_by_lines(routed_by: str) -> str:
    """The whoami `Routed by:` line plus how to change it."""
    how = ROUTED_BY_HOW.get(routed_by, ROUTED_BY_HOW[ROUTED_BY_PICK])
    return f"Routed by: {routed_by}\n{how}"


# export_okf(workspace_id=LIVE_PICK): send whatever pick is live when the headers are built.
LIVE_PICK: Any = object()


def is_missing_scope(result: Any) -> bool:
    """True for the service's 403 `insufficient_api_key_scope` answer."""
    return (
        isinstance(result, dict)
        and result.get("status_code") == 403
        and "scope" in str(result.get("error", "")).lower()
    )


class WriteOutcomeUnknown(RuntimeError):
    """A write may have committed before its reply was lost."""

    def __init__(self):
        super().__init__(
            "SmartMemory write outcome is unconfirmed: no readable receipt arrived. "
            "The memory may have been saved, or the change applied. Check memory_search or memory_list "
            "(or the matching read tool) before retrying, to avoid a duplicate."
        )


#: POST routes that change nothing, so a lost reply there is an ordinary failure. `/memory/code/index` is a write, but
#: it replaces the repo's index (a retry cannot duplicate) and `ingest_code` words its own unconfirmed outcome.
_POSTS_WITHOUT_UNKNOWN_OUTCOME = frozenset(
    {
        "/memory/search",
        "/memory/ask",
        "/memory/recall/pack",
        "/memory/read-around",
        "/memory/decisions/effects/preview",
        "/memory/code/index",
    }
)


def _is_write(method: str, path: str, params: Any) -> bool:
    """True when a request that reached the service may have changed stored data."""
    method = method.upper()
    if method in ("PUT", "PATCH", "DELETE"):
        return True
    if method != "POST" or path in _POSTS_WITHOUT_UNKNOWN_OUTCOME:
        return False
    if path.startswith("/memory/decisions/") and path.endswith("/conflicts"):
        return False
    return not (params or {}).get("dry_run")


def _outcome_unknown(method: str, path: str, reason: str) -> WriteOutcomeUnknown:
    logger.warning(
        "Write receipt lost (%s %s, outcome=unconfirmed, error=%s)",
        method,
        path,
        reason,
    )
    return WriteOutcomeUnknown()


#: INGEST-BG-MCP-1 (G11): what a hosted save may wait for. ``stored``: the call answers once the note is stored and
#: searchable (the service default). ``extracted``: it holds until the model reader is done.
SAVE_WAITS = ("stored", "extracted")


def save_wait(kwargs: dict[str, Any]) -> str | None:
    """The ``wait`` a caller sent, checked; ``None`` when none was sent (the service then uses its own default).

    Never defaulted here: a client that always sent ``wait`` would pin a caller, which G6/G10 rule out.
    """
    wait = kwargs.get("wait")
    if wait is None:
        return None
    if wait not in SAVE_WAITS:
        raise ValueError(f"wait must be one of {SAVE_WAITS}, got {wait!r}")
    return str(wait)


class RemoteBackend(BackendCapabilities):
    """HTTP client implementing MemoryBackend protocol for the hosted SmartMemory API."""

    #: The save tools send ``wait`` only to a backend that says it honours it (the local backend does not).
    supports_save_wait = True

    #: DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the service runs the create conflict check.
    create_conflict_check = True
    #: Every method below that only raises is declared here, so the capability middleware hides its tool
    #: (BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1; tests/test_backend_conformance.py holds the two together).
    unsupported_capabilities = frozenset(
        {
            "blame_code",
            "peer_chat",
            "read_transcript_centered",
            # Plans, anchors, failure journal
            "plan_create",
            "plan_active",
            "plan_update_task",
            "anchor_set",
            "anchor_list",
            "anchor_clear",
            "anchor_graduate",
            "anchor_check_drift",
            "log_failure",
            # Runs, but nothing can be logged remotely, so its "no prior failures" would mislead.
            "check_failure",
            # Evolution, clustering, insight
            "run_evolution_cycle",
            "run_evolver",
            "run_clustering",
            "reflect",
            "summary",
            "orphaned_notes",
            "find_old_notes",
            "personalize",
            "update_from_feedback",
            "ground",
            # Structured ingest, debug listing, links
            "ingest_structured",
            "ingest_structured_with_receipt",
            "get_all_items_debug",
            "link",
            "add_edge",
            "get_links",
            "get_neighbors",
            "find_shortest_path",
        }
    )

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        team_id: str | None = None,
    ) -> None:
        self._api_url = (
            api_url or os.environ.get("SMARTMEMORY_API_URL", DEFAULT_API_URL)
        ).rstrip("/")
        team = team_id or env_workspace_id()
        self._session: dict[str, str | bool] = {
            "access_token": api_key or os.environ.get("SMARTMEMORY_API_KEY", ""),
            "refresh_token": "",
            "team_id": team,
            "user_email": "",
            "tenant_id": "",
            "_bootstrapped": False,
            "client_key": CLIENT_KEY_FALLBACK,
            # A constructor team is the env or saved config (dispatch.build_backend); none means /auth/me's default.
            "routed_by": ROUTED_BY_CONFIG if team else ROUTED_BY_DEFAULT,
            "workspace_name": "",
        }

    # --- Session bootstrap -------------------------------------------------------

    def _bootstrap_from_api_key(self) -> None:
        """On first use, call /auth/me to discover user identity and default workspace."""
        if self._session["_bootstrapped"] or not self._session["access_token"]:
            return
        self._session["_bootstrapped"] = True
        self._read_account()

    def _read_account(self) -> None:
        """One /auth/me read into the session. Best-effort: a failure leaves the session as it is."""
        try:
            r = httpx.get(
                f"{self._api_url}/auth/me",
                headers={
                    "Authorization": f"Bearer {self._session['access_token']}",
                    "Content-Type": "application/json",
                },
                timeout=10,
            )
            if r.status_code == 200:
                user = r.json()
                self._session["user_email"] = user.get("email") or ""
                self._session["tenant_id"] = user.get("tenant_id") or ""
                if not self._session["team_id"]:
                    discovered = user.get("default_team_id") or ""
                    if discovered:
                        self._session["team_id"] = discovered
        except Exception:
            pass  # bootstrap is best-effort

    def _headers(self, workspace_id: str | None = None) -> dict[str, str]:
        """Build request headers with auth and workspace context."""
        self._bootstrap_from_api_key()
        return {
            "Authorization": f"Bearer {self._session['access_token']}",
            "Content-Type": "application/json",
            "X-Workspace-Id": workspace_id or str(self._session.get("team_id", "")),
            "X-SM-Client": self.client_key,
            # INSIGHTS-MCP-TRACES-1: svc-api emits the mcp.<tool> span from these.
            **tool_headers(),
        }

    @property
    def client_key(self) -> str:
        """The `X-SM-Client` this backend sends."""
        return str(self._session.get("client_key") or CLIENT_KEY_FALLBACK)

    def set_client_key(self, client_key: str) -> None:
        """Name the MCP client (`mcp:<clientInfo.name>`); hosted sets it per call."""
        self._session["client_key"] = client_key or CLIENT_KEY_FALLBACK

    @property
    def routed_by(self) -> str:
        """Where the session's `X-Workspace-Id` came from (a `ROUTED_BY_*` value)."""
        return str(self._session.get("routed_by") or ROUTED_BY_DEFAULT)

    def set_routed_by(self, routed_by: str) -> None:
        self._session["routed_by"] = routed_by

    def workspace_label(self, workspace_id: str | None = None) -> str:
        """The workspace a write lands in: its name when this session knows it, else its id."""
        active = self.active_workspace_id
        target = workspace_id or active
        if not target:
            return "(none: the service default)"
        name = str(self._session.get("workspace_name") or "")
        return f"{name} ({target})" if name and target == active else target

    def _request(
        self,
        method: str,
        path: str,
        workspace_id: str | None = None,
        timeout: int = 30,
        **kwargs: Any,
    ) -> Any:
        """Execute a request. Unconfirmed writes and hosted auth failures raise explicitly."""
        is_write = _is_write(method, path, kwargs.get("params"))
        accepted = False
        try:
            headers = kwargs.pop("headers", None) or self._headers(workspace_id)
            r = httpx.request(
                method,
                f"{self._api_url}{path}",
                headers=headers,
                timeout=timeout,
                **kwargs,
            )
            r.raise_for_status()
            accepted = True
            return r.json() if r.status_code != 204 else None
        except (
            httpx.ReadTimeout,
            httpx.WriteTimeout,
            httpx.ReadError,
            httpx.WriteError,
            httpx.CloseError,
            httpx.RemoteProtocolError,
            httpx.DecodingError,  # httpx decodes the body inside the call: the service had already answered
        ) as exc:
            if is_write:
                raise _outcome_unknown(method, path, type(exc).__name__) from None
            return {"error": f"Request failed: {exc}"}
        except httpx.ConnectError:
            return {
                "error": f"SmartMemory API unreachable at {self._api_url}. Check SMARTMEMORY_API_URL."
            }
        except httpx.HTTPStatusError as e:
            _raise_recall_conflict(e.response)
            self._on_http_error(e.response)
            if e.response.status_code == 401:
                self._on_unauthorized(e.response)
            # A gateway answered for a service that had already been handed the request.
            if is_write and e.response.status_code in (502, 504):
                raise _outcome_unknown(
                    method, path, f"HTTP {e.response.status_code}"
                ) from None
            try:
                body = e.response.json()
            except ValueError:
                body = {"detail": e.response.text}
            return {
                "error": f"API error {e.response.status_code}: {e.response.text}",
                "status_code": e.response.status_code,
                "body": body,
            }
        except Exception as e:
            # A 2xx whose body could not be read: the service accepted the write.
            if is_write and accepted:
                raise _outcome_unknown(method, path, type(e).__name__) from None
            return {"error": f"Request failed: {e}"}

    def _on_unauthorized(self, response: httpx.Response) -> None:
        """Hook fired on a svc-api 401, from BOTH _request and search.

        Base behaviour is deliberately nothing: `_request` goes on to return its
        error dict and `search` goes on to raise RuntimeError, exactly as before.
        The hosted subclass overrides this to invalidate its cached identity
        exchange and raise, which is the only way either path can be intercepted
        (design.md §4, round 3 must-fix 6).
        """
        return None

    def _on_http_error(self, response: httpx.Response) -> None:
        """Hook fired on every non-successful HTTP response.

        The base remote backend keeps its established error-dict behaviour.
        Hosted mode overrides this for service errors that require an MCP-level
        response rather than a per-tool interpretation of that error dict.
        """
        return None

    def _search_request_body(self, body: dict[str, Any]) -> dict[str, Any]:
        """Apply backend-specific policy to a POST /memory/search body.

        The base remote backend preserves the established request contract.
        HostedRemoteBackend overrides this hook for its server-enforced origin
        filtering policy.
        """
        return body

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Public request method for tools that need REST calls not in the protocol."""
        return self._request(method, path, **kwargs)

    def code_dead_code(
        self,
        repo: str,
        exclude_decorators: str | None = None,
        limit: int = 50,
        include_exported: bool = False,
        production_only: bool = False,
    ) -> dict[str, Any]:
        """Delegate framework-aware dead-code analysis to the hosted service."""
        params: dict[str, Any] = {"repo": repo, "limit": limit}
        if exclude_decorators:
            params["exclude_decorators"] = exclude_decorators
        # CODE-INDEXER-HARDEN-1 U6 opt-in options: sent only when set, so a default request is unchanged.
        if include_exported:
            params["include_exported"] = "true"
        if production_only:
            params["production_only"] = "true"
        return self.request("GET", "/memory/code/dead-code", params=params)

    def code_dependencies(
        self,
        entity_name: str,
        direction: str = "both",
        repo: str | None = None,
        file_path: str | None = None,
        item_id: str | None = None,
    ) -> dict[str, Any]:
        """Delegate call/import/inheritance tracing to the hosted service.

        file_path and item_id are stored-index selectors sent as query values; they are
        never read from the MCP server filesystem. Optional selectors go out only when set.
        """
        params: dict[str, Any] = {"entity_name": entity_name, "direction": direction}
        for key, value in (
            ("repo", repo),
            ("file_path", file_path),
            ("item_id", item_id),
        ):
            if value:
                params[key] = value
        return self.request("GET", "/memory/code/dependencies", params=params)

    def ingest_code(
        self,
        directory: str,
        repo: str,
        exclude_dirs: list[str] | None = None,
        languages: list[str] | None = None,
    ) -> CodeIngestResult:
        """Prepare a complete client-side code bundle and publish it through REST."""
        notice = ""
        summary = {}
        try:
            from smartmemory.code.indexer import CodeIndexer
        except ModuleNotFoundError as exc:
            if exc.name != "smartmemory":
                raise
            from smartmemory_mcp.code_parser import CodeParser, collect_python_files

            notice = (
                "WARNING: Python-only indexing. TS/JS/TSX/JSX indexing and shared cross-file "
                "resolution require smartmemory-core. Grammar coverage diagnostics and persistent file checkpoints "
                "are unavailable in the bundled parser. Install with: pip install smartmemory-core"
            )
            logger.warning("%s", notice)
            parser = CodeParser(repo, directory)
            entities, relations, errors = [], [], []
            files = collect_python_files(directory, exclude_dirs, errors=errors)
            parsed_files = []
            for path in files:
                parsed_file = parser.parse_file(path)
                parsed_files.append(parsed_file)
                entities.extend(parsed_file.entities)
                relations.extend(parsed_file.relations)
                errors.extend(parsed_file.errors)
            if errors:
                return CodeIngestResult(
                    errors=errors,
                    files_clean=sum(not item.errors for item in parsed_files),
                    files_failed=len(errors),
                    publication="refused",
                    files_parsed=len(files),
                    notice=notice,
                    error_message=(
                        f"{notice}\nError indexing: replacement refused. Prior index was not changed. "
                        f"Failed files: {'; '.join(errors)}"
                    ),
                )
            if not entities:
                return CodeIngestResult(
                    files_parsed=len(files),
                    notice=notice,
                    error_message=f"{notice}\nError indexing: 0 entities. Prior index was not changed.",
                )
            ids = {entity.item_id for entity in entities}
            payload = {
                "repo": repo,
                "entities": [entity.to_dict() for entity in entities],
                "relations": [
                    relation.to_dict()
                    for relation in relations
                    if relation.source_id in ids and relation.target_id in ids
                ],
            }
            if (
                len(files) > 10000
                or len(json.dumps(payload, ensure_ascii=False).encode())
                > 64 * 1024 * 1024
            ):
                return CodeIngestResult(
                    files_parsed=len(files),
                    notice=notice,
                    error_message=f"{notice}\nError indexing: code bundle exceeds 10,000 files or 64 MiB",
                )
            files_parsed = len(files)
            summary = dict(
                files_clean=files_parsed,
                files_partial=0,
                files_failed=0,
                diagnostics=[],
                acceptance="accepted",
                staging="prepared",
                publication="not_attempted",
                g16_complete=False,
                call_sites="unknown",
                resolved_call_edges="unknown",
            )
        else:
            # CODE-INDEXER-HARDEN-1 fix round 1 (finding 8): the same dirty-aware provenance
            # and checkout identity the hosted CLI sends (smartmemory_app.hosted_code).
            from smartmemory.code.repo_key import derive_repo_identity
            from smartmemory.code.source_revision import detect_source_revision

            revision = detect_source_revision(directory)
            if revision.dirty:
                logger.warning(
                    "Hosted code index of %s includes uncommitted changes; stamped %s",
                    directory,
                    revision.commit_hash,
                )
            indexer = CodeIndexer(
                None,
                repo,
                directory,
                set(exclude_dirs) if exclude_dirs is not None else None,
                commit_hash=revision.commit_hash,
            )
            try:
                payload, parsed = indexer.prepare_bundle(languages)
            except ValueError as exc:
                if not hasattr(exc, "result"):
                    raise
                parsed = exc.result
                return CodeIngestResult(
                    files_parsed=parsed.files_parsed,
                    errors=parsed.errors,
                    error_message=str(exc),
                    **parsed.parse_summary(),
                )
            payload["repo_identity"] = derive_repo_identity(directory).identity
            files_parsed, errors = parsed.files_parsed, parsed.errors
            summary = parsed.parse_summary()
        response = self.request(
            "POST",
            "/memory/code/index",
            timeout=max(60, len(payload["entities"]) // 50),
            json=payload,
        )
        if not isinstance(response, dict) or not response.get("replaced"):
            message = f"{notice}\nError indexing via API: {response}".lstrip()
            body = response.get("body", response) if isinstance(response, dict) else {}
            body = body if isinstance(body, dict) else {}
            server_summary = {
                key: body.get(
                    key,
                    []
                    if key == "diagnostics"
                    else False
                    if key == "g16_complete"
                    else "unknown",
                )
                for key in summary
            }
            if server_summary.get("publication", "unknown") == "unknown":
                message += (
                    "\nServer publication outcome unconfirmed. No retry was attempted."
                )
            logger.warning("%s", message)
            return CodeIngestResult(
                errors=[str(response)],
                files_parsed=files_parsed,
                notice=notice,
                error_message=message,
                **{**summary, **server_summary, "g16_complete": False},
            )
        if any(key not in response for key in summary):
            logger.warning(
                "Server omitted code diagnostic evidence; missing counts/outcomes reported as unknown"
            )
        return CodeIngestResult(
            replaced=True,
            entities_created=response["entities_created"],
            edges_created=response["edges_created"],
            errors=errors,
            files_parsed=files_parsed,
            notice=notice,
            **{
                **{
                    key: response.get(key, [] if key == "diagnostics" else "unknown")
                    for key in summary
                },
                "g16_complete": False,
            },
        )

    @property
    def active_workspace_id(self) -> str:
        """Return the workspace carried by the active remote session."""
        self._bootstrap_from_api_key()
        return str(self._session.get("team_id", ""))

    def export_okf(self, archive_path: str, workspace_id: Any = LIVE_PICK) -> None:
        """Stream a workspace's OKF archive to a new file.

        Never writes over an existing file: only the caller can tell whether the archive is usable, so it downloads
        beside the old one, checks, then replaces (``portability_tools._export_okf``). A failed download is removed.

        By default the live pick. A caller that parked a workspace pins the export to it: a str sends that id, None
        sends no `X-Workspace-Id` (the service decides), so a `switch_workspace` that commits mid-export cannot
        change what is read.
        """
        destination = Path(archive_path)
        if destination.exists():
            raise FileExistsError(
                f"Refused to download over an existing file: {destination}"
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        if workspace_id is LIVE_PICK:
            headers = self._headers(workspace_id=self.active_workspace_id)
        else:
            headers = self._headers(workspace_id or None)
            if not workspace_id:
                headers.pop("X-Workspace-Id", None)
        with httpx.stream(
            "GET",
            f"{self._api_url}/memory/okf/export",
            headers=headers,
            timeout=120,
        ) as response:
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                response.read()  # a streamed error body is unreadable until read
                raise RuntimeError(
                    f"API error {exc.response.status_code}: {exc.response.text}"
                ) from exc
            with destination.open("xb") as handle:
                try:
                    for chunk in response.iter_bytes():
                        handle.write(chunk)
                except BaseException:
                    handle.close()
                    destination.unlink(missing_ok=True)
                    raise

    def import_okf(self, archive_path: str) -> dict[str, Any]:
        """Upload an OKF archive into the active workspace."""
        workspace_id = self.active_workspace_id
        headers = self._headers(workspace_id=workspace_id)
        headers.pop("Content-Type", None)
        path = Path(archive_path)
        with path.open("rb") as handle:
            result = self._request(
                "POST",
                "/memory/okf/import",
                workspace_id=workspace_id,
                timeout=300,
                headers=headers,
                files={"file": (path.name, handle, "application/gzip")},
            )
        if err := self._fmt_error(result):
            raise RuntimeError(err)
        return result or {}

    @staticmethod
    def _conflict_detail(result: Any, code: str) -> dict[str, Any] | None:
        """The 409 ``detail`` of an error result when its ``error_code`` is ``code``, else None."""
        if not isinstance(result, dict) or result.get("status_code") != 409:
            return None
        body = result.get("body")
        detail = body.get("detail") if isinstance(body, dict) else None
        if isinstance(detail, dict) and detail.get("error_code") == code:
            return detail
        return None

    @staticmethod
    def _conflict_detail_code(result: Any, codes: tuple[str, ...]) -> dict[str, Any] | None:
        """The 409 ``detail`` of an error result whose ``code`` (CORE-DECISION-CURRENT-BY-TIME-1 refusals) is in
        ``codes``, else None."""
        if not isinstance(result, dict) or result.get("status_code") != 409:
            return None
        body = result.get("body")
        detail = body.get("detail") if isinstance(body, dict) else None
        if isinstance(detail, dict) and detail.get("code") in codes:
            return detail
        return None

    @staticmethod
    def _error_detail(result: Any, code: str) -> dict[str, Any] | None:
        """The ``detail`` of an error result of any status when its ``error_code`` is ``code``, else None."""
        if not isinstance(result, dict) or "error" not in result:
            return None
        body = result.get("body")
        detail = body.get("detail") if isinstance(body, dict) else None
        if isinstance(detail, dict) and detail.get("error_code") == code:
            return detail
        return None

    @staticmethod
    def _fmt_error(result: Any) -> str | None:
        """If result is an error dict, return the message. Otherwise None."""
        if isinstance(result, dict) and "error" in result:
            return result["error"]
        return None

    @staticmethod
    def _save_error(result: dict[str, Any]) -> dict[str, Any]:
        """A save's error dict, keeping the HTTP status so a tool can tell a refusal from an unclear answer."""
        return {k: result[k] for k in ("error", "status_code") if k in result}

    # --- Auth --------------------------------------------------------------------

    def login(
        self, api_key: str | None = None, team_id: str | None = None
    ) -> LoginResult:
        """Set API key and discover user identity from /auth/me.

        ``ok`` is True only after /auth/me answered 2xx; callers persist the key on that alone.
        """
        key = api_key or os.environ.get("SMARTMEMORY_API_KEY", "")
        if not key:
            return LoginResult(
                False, "No API key. Pass api_key or set SMARTMEMORY_API_KEY env var."
            )
        self._session["access_token"] = key
        self._session["refresh_token"] = ""
        self._session["user_email"] = ""
        self._session["_bootstrapped"] = False
        try:
            r = httpx.get(
                f"{self._api_url}/auth/me",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                timeout=15,
            )
            r.raise_for_status()
            user = r.json()
            self._session["user_email"] = user.get("email", "")
            self._session["tenant_id"] = user.get("tenant_id") or ""
            previous_team = str(self._session["team_id"])
            self._session["team_id"] = (
                team_id or user.get("default_team_id") or previous_team
            )
            if self._session["team_id"] != previous_team:
                self._session["workspace_name"] = ""
                self._session["routed_by"] = (
                    ROUTED_BY_CONFIG if team_id else ROUTED_BY_DEFAULT
                )
            self._session["_bootstrapped"] = True
        except httpx.HTTPStatusError as e:
            return LoginResult(
                False,
                f"API key validation failed ({e.response.status_code}): {e.response.text}",
            )
        except Exception as e:
            return LoginResult(False, f"Login failed: {e}")
        return LoginResult(
            True,
            f"Logged in as {self._session['user_email']}, "
            f"workspace: {self._session['team_id']}",
        )

    def whoami(self) -> str:
        """Return current session info: user, tenant, workspace, API, backend."""
        if not self._session["access_token"]:
            return (
                f"Not authenticated. API: {self._api_url}. Call login to authenticate."
            )
        self._bootstrap_from_api_key()
        tenant = self._session.get("tenant_id") or "(unknown: /auth/me did not answer)"
        workspace = self._session.get("team_id") or "(none: the service default)"
        return (
            f"User: {self._session['user_email'] or '(API key auth)'}\n"
            f"Tenant: {tenant}\n"
            f"Workspace: {self.workspace_label() if self._session.get('team_id') else workspace}\n"
            f"API: {self._api_url}\n"
            f"Backend: remote\n"
            f"{routed_by_lines(self.routed_by)}"
        )

    def list_workspaces(self) -> list[dict[str, Any]] | None:
        """`GET /memory/workspaces`: the caller's workspaces, or None on any failure."""
        return self._fetch_workspaces()[0]

    def _fetch_workspaces(self) -> tuple[list[dict[str, Any]] | None, str]:
        """The listing, or (None, why it failed) in words a user can act on.

        Sent without `X-Workspace-Id`: the listing is tenant-level, and a stale
        selected workspace must not stop the caller from switching away from it.
        """
        headers = self._headers()
        headers.pop("X-Workspace-Id", None)
        result = self._request("GET", "/memory/workspaces", headers=headers)
        if err := self._fmt_error(result):
            logger.warning("Workspace lookup failed: %s", err)
            if is_missing_scope(result):
                return None, MISSING_TEAMS_SCOPE
            return (
                None,
                f"could not list your workspaces at {self._api_url} ({err[:200]}).",
            )
        rows = result.get("workspaces") if isinstance(result, dict) else None
        if not isinstance(rows, list):
            logger.warning(
                "Workspace lookup returned an unexpected shape: %r", type(result)
            )
            return None, (
                f"could not list your workspaces at {self._api_url} "
                "(unexpected response shape)."
            )
        return [r for r in rows if isinstance(r, dict) and r.get("workspace_id")], ""

    def create_workspace(
        self, name: str, description: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """`POST /memory/workspaces` with no `team_id`: the caller's own private workspace (WS-POLICY-10 B).

        Returns (the created row, "") or (None, why it failed). Sent without `X-Workspace-Id` (creation is tenant-level)
        and never changes the session's workspace: the caller switches with `switch_workspace` when it wants to.
        """
        headers = self._headers()
        headers.pop("X-Workspace-Id", None)
        body: dict[str, Any] = {"name": name}
        if description is not None:
            body["description"] = description
        result = self._request("POST", "/memory/workspaces", headers=headers, json=body)
        if err := self._fmt_error(result):
            logger.warning("Workspace create failed: %s", err[:200])
            return (
                None,
                f"could not create the workspace at {self._api_url} ({err[:200]}).",
            )
        if not isinstance(result, dict) or not result.get("workspace_id"):
            logger.warning(
                "Workspace create returned an unexpected shape: %r", type(result)
            )
            return None, (
                f"could not create the workspace at {self._api_url} (unexpected response shape)."
            )
        return result, ""

    def resolve_switch(self, workspace: str) -> SwitchResult:
        """Resolve `workspace` against the caller's listing without changing anything.

        `ok=True` carries the resolved id and the success message; the caller commits
        it with `set_active_workspace`. Split from the write so the stdio tool can
        commit under `dispatch.rebuild_lock`, only onto the backend that is still the
        process backend (MCP-SWITCH-INFLIGHT-REBUILD-1).
        """
        previous = self.active_workspace_id  # bootstraps the discovered default
        if not workspace or not workspace.strip():
            return refuse("workspace is required (a workspace id or name).", previous)
        if not self._session["access_token"]:
            return refuse("not logged in; run login(api_key) first.", previous)
        rows, why = self._fetch_workspaces()
        if rows is None:
            return refuse(why, previous)
        workspace_id, detail = resolve_workspace(rows, workspace, id_key="workspace_id")
        if workspace_id is None:
            return refuse(detail, previous)
        name = next(
            (
                str(r.get("name") or "")
                for r in rows
                if str(r.get("workspace_id")) == workspace_id
            ),
            "",
        )
        return SwitchResult(
            ok=True,
            message=f"Switched to workspace: {detail}. The next request uses it.",
            workspace_id=workspace_id,
            workspace_name=name,
        )

    def set_active_workspace(self, workspace_id: str, name: str = "") -> None:
        """Make `workspace_id` the `X-Workspace-Id` of this session's next request (a saved pick)."""
        self._session["team_id"] = workspace_id
        self._session["workspace_name"] = name
        self._session["routed_by"] = ROUTED_BY_PICK

    def switch_workspace(self, workspace: str) -> SwitchResult:
        """Point this live session at another of the caller's workspaces.

        Takes effect on the next request from this process (the dispatch-held
        backend is this object). The service still refuses a workspace the caller
        is not a member of on every request; the listing here only resolves a name
        and refuses early. On any failure the previous workspace stays active.
        """
        result = self.resolve_switch(workspace)
        if result.ok:
            self.set_active_workspace(result.workspace_id, result.workspace_name)
        return result

    # --- MemoryBackend protocol: implemented (have REST routes) ------------------

    def add(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> str | dict:
        """POST /memory/add. Return an item_id or a terminal held receipt (a save receipt reads as its subject id)."""
        return self.add_with_receipt(content, memory_type, **kwargs).value

    def add_with_receipt(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> SaveReturn:
        """POST /memory/add and keep the save receipt when the service returns one (see ``SaveReturn``)."""
        body: dict[str, Any] = {"content": content, "memory_type": memory_type}
        if metadata := kwargs.get("metadata"):
            body["metadata"] = (
                metadata if isinstance(metadata, dict) else json.loads(metadata)
            )
        # A raw (pending) save is stored as written: say so, never lean on the service default (True).
        if memory_type == "pending" or kwargs.get("use_pipeline") is False:
            body["use_pipeline"] = False
        elif kwargs.get("use_pipeline"):
            body["use_pipeline"] = True
        if (wait := save_wait(kwargs)) is not None:
            body["wait"] = wait
        result = self._request("POST", "/memory/add", json=body, timeout=120) or {}
        if isinstance(result, dict):
            if "schema_version" in result:
                return read_wire_save(result, op="add")
            if result.get("status") == "held":
                return SaveReturn(result)
            # Surface the failure. The `str(result)` fallback below used to swallow
            # an {"error": ...} response and hand back "{'error': 'API error 500:
            # ...'}" AS THE NEW ITEM ID — reporting a failed write as a successful
            # one, with a fake id the caller could then store or look up.
            if err := self._fmt_error(result):
                raise RuntimeError(err)
            item_id = result.get("item_id") or result.get("id")
            if not item_id:
                raise RuntimeError(f"/memory/add returned no item id: {result!r}")
            return SaveReturn(str(item_id))
        return SaveReturn(str(result))

    def get(
        self, item_id: str, *, workspace_id: str | None = None, **kwargs: Any
    ) -> MemoryResult | None:
        """GET /memory/{item_id}. Returns None only when the item genuinely is absent."""
        result = self._request(
            "GET",
            f"/memory/{path_id(item_id, under='/memory/')}",
            **({"workspace_id": workspace_id} if workspace_id is not None else {}),
        )
        if result is None:
            return None
        # A 404 IS genuine absence — keep returning None for it. But an API 403/500
        # must NOT be reported as "Memory item not found." Collapsing an outage into
        # absence is the silent degradation this repo's rules forbid: the caller
        # concludes the memory does not exist and may re-create it.
        if err := self._fmt_error(result):
            if "404" in err:
                return None
            raise RuntimeError(err)
        return normalize_item(result)

    def explain(self, memory_id: str, **kwargs: Any) -> dict[str, Any] | None:
        """GET /memory/{memory_id}/explain (PLAT-AUDITABLE-MEMORY-1).

        Same absence semantics as get(): 404 is genuine absence (None); any
        other API error raises rather than masquerading as absence.
        """
        result = self._request(
            "GET", f"/memory/{path_id(memory_id, under='/memory/')}/explain"
        )
        if result is None:
            return None
        if err := self._fmt_error(result):
            if "404" in err:
                return None
            raise RuntimeError(err)
        return result

    def update(
        self, item_id: str, *, workspace_id: str | None = None, **kwargs: Any
    ) -> dict[str, Any]:
        """PATCH /memory/{item_id}.

        Supports the CORE-CRUD-UPDATE-1 contract: content/metadata/properties/write_mode
        are forwarded verbatim. memory_type is forwarded for legacy compatibility.
        """
        body: dict[str, Any] = {}
        for key in ("content", "metadata", "properties", "write_mode", "memory_type"):
            if key in kwargs:
                body[key] = kwargs[key]
        # WS-NOTE-EDIT-REVIEW-1: a held edit (202) is the body as is (``status: held_for_review``), and a 503
        # review_setting_unavailable arrives as {"error": "API error 503: ..."}; neither wrote anything.
        return (
            self._request(
                "PATCH",
                f"/memory/{path_id(item_id, under='/memory/')}",
                json=body,
                **({"workspace_id": workspace_id} if workspace_id is not None else {}),
            )
            or {}
        )

    def supersede(
        self, item_id: str, content: str, reason: str, **kwargs: Any
    ) -> dict[str, Any]:
        """POST /memory/{item_id}/supersede: a new version, the old one retained.

        ``valid_from`` (ISO datetime) is when the new version takes effect; it is
        sent only when given, so the service keeps its default otherwise.
        """
        body: dict[str, Any] = {
            "content": content,
            "memory_type": kwargs.get("memory_type") or "semantic",
            "reason": reason,
        }
        if metadata := kwargs.get("metadata"):
            body["metadata"] = metadata
        body.update(
            scoped_options(
                scope_go_lives=kwargs.get("scope_go_lives"),
                valid_from=kwargs.get("valid_from"),
            )
        )
        result = (
            self._request(
                "POST",
                f"/memory/{path_id(item_id, under='/memory/')}/supersede",
                json=body,
            )
            or {}
        )
        if held := self._conflict_detail(result, "decision_replace_held"):
            raise DecisionReplaceHeld(str(held.get("message") or held["error_code"]))
        if err := self._fmt_error(result):
            raise RuntimeError(err)
        return result

    def delete(self, item_id: str, **kwargs: Any) -> bool:
        """DELETE /memory/{item_id}. Returns True on success."""
        result = self._request(
            "DELETE", f"/memory/{path_id(item_id, under='/memory/')}"
        )
        if result is None:
            return True  # 204 No Content = success
        if isinstance(result, dict) and self._fmt_error(result):
            return False
        return True

    def ask(
        self, question: str, limit: int = 5, *, reasoning: bool = True
    ) -> dict[str, Any]:
        """POST /memory/ask through the existing authenticated workspace path."""
        body: dict[str, Any] = {"question": question, "limit": limit}
        if reasoning is not True:
            body["reasoning"] = reasoning
        result = self._request("POST", "/memory/ask", json=body, timeout=120)
        if err := self._fmt_error(result):
            raise RuntimeError(err)
        return result

    def recall_pack(self, budget_tokens: int, **kwargs: Any) -> dict[str, Any]:
        """POST /memory/recall/pack (CORE-RECALL-BUDGET-1).

        Optional params are added only when set — the service treats an explicit null
        `sections` as "use the defaults", but omitting keys keeps the wire body identical
        to what the SDKs send, so one route body shape serves every caller.
        """
        body: dict[str, Any] = {"budget_tokens": budget_tokens}
        for key in ("query", "sections", "preset", "as_of", "fail_if_conflicted"):
            if kwargs.get(key) is not None:
                body[key] = kwargs[key]
        return self._request("POST", "/memory/recall/pack", json=body)

    def policy_bundle(
        self,
        workflow: str | None = None,
        domain: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """GET /memory/policy/bundle (GOV-STRATUM-SEAM-1 P1)."""
        params = {
            key: value
            for key, value in {
                "workflow": workflow,
                "domain": domain,
                "as_of": kwargs.get("as_of"),
            }.items()
            if value is not None
        }
        return self._request("GET", "/memory/policy/bundle", params=params)

    def search(self, query: str, top_k: int = 5, **kwargs: Any) -> list[MemoryResult]:
        """POST /memory/search."""
        validate_channel_weights(kwargs.get("channel_weights"))
        body: dict[str, Any] = {"query": query, "top_k": top_k}
        if kwargs.get("enable_hybrid", True):
            body["enable_hybrid"] = True
        # Accept both decompose and decompose_query
        decompose = kwargs.get("decompose") or kwargs.get("decompose_query")
        if decompose:
            body["decompose"] = True
        for key in ("memory_type", "include_reference"):
            if key in kwargs and kwargs[key]:
                body[key] = kwargs[key]
        # RLM-1c: forward multi-hop params
        if kwargs.get("multi_hop"):
            body["multi_hop"] = True
            if "max_hops" in kwargs:
                body["max_hops"] = kwargs["max_hops"]
            if "budget_ms" in kwargs:
                body["budget_ms"] = kwargs["budget_ms"]
        # PLAT-AUDITABLE-MEMORY-1: as-of recall params (3rd forwarding point —
        # blueprint C3: a missed allowlist entry is a silent param drop).
        if kwargs.get("as_of_date"):
            body["as_of_date"] = kwargs["as_of_date"]
        if "fail_if_conflicted" in kwargs:
            body["fail_if_conflicted"] = kwargs["fail_if_conflicted"]
        if kwargs.get("as_of_strict"):
            body["as_of_strict"] = True
        if kwargs.get("include_superseded"):
            body["include_superseded"] = True
        if kwargs.get("include_retracted"):
            body["include_retracted"] = True  # CORE-RETRACTED-RECALL-1
        if kwargs.get("include_archived"):
            body["include_archived"] = True  # CORE-ARCHIVED-RECALL-1
        # CORE-SEARCH-2a: per-query channel weighting (SearchRequest.channel_weights,
        # request_models.py:70). Dropping it silently reverted every hosted search to
        # the profile default.
        if kwargs.get("channel_weights") is not None:
            body["channel_weights"] = kwargs["channel_weights"]
        body.update(
            {
                k: kwargs[k]
                for k in ("since", "until", "hop_strategy")
                if kwargs.get(k) is not None
            }
        )
        body.update(
            scoped_options(
                business_scope=kwargs.get("business_scope"),
                valid_at=kwargs.get("valid_at"),
            )
        )
        body = self._search_request_body(body)
        # SELF-IMPROVE-6: capture X-Search-Session-Id header from response
        self._last_search_session_id: str | None = None
        self._last_conflict_check = None
        try:
            r = httpx.request(
                "POST",
                f"{self._api_url}/memory/search",
                headers=self._headers(),
                json=body,
                timeout=30,
            )
            r.raise_for_status()
            self._last_search_session_id = r.headers.get(
                "x-search-session-id"
            ) or r.headers.get("X-Search-Session-Id")
            result = r.json() if r.status_code != 204 else None
        except httpx.ConnectError:
            result = {
                "error": f"SmartMemory API unreachable at {self._api_url}. Check SMARTMEMORY_API_URL."
            }
        except httpx.HTTPStatusError as e:
            _raise_recall_conflict(e.response)
            self._on_http_error(e.response)
            if e.response.status_code == 401:
                self._on_unauthorized(e.response)
            if e.response.status_code in (400, 503):
                try:
                    body = e.response.json()
                except ValueError:
                    body = None
                if isinstance(body, dict) and isinstance(body.get("detail"), str):
                    raise RuntimeError(body["detail"]) from e
            result = {"error": f"API error {e.response.status_code}: {e.response.text}"}
        except Exception as e:
            result = {"error": f"Request failed: {e}"}
        # Surface backend errors instead of returning the error dict as if it were
        # a memory item (which mis-renders / KeyErrors downstream). @graceful turns
        # this into a clean tool error.
        if isinstance(result, dict):
            if err := self._fmt_error(result):
                raise RuntimeError(err)
            # CORE-RECALL-LINEAGE-1 SearchResponse envelope: {"results": [...], ...}.
            # Pre-LINEAGE-1 callers expecting a bare array must read .results —
            # treating the envelope as "not a list" silently emptied every search.
            rows = result.get("results")
            raw = rows if isinstance(rows, list) else []
            # gap #2: keep the temporal verdict. Unwrapping the envelope and
            # dropping this discards the only query-level signal that an as-of
            # answer contains present-day content.
            self._last_as_of_diagnostics = result.get("as_of_diagnostics")
            # BUG-FAIL-IF-CONFLICTED-SOURCE-DATE-1: the "could not decide" marker, unchanged. Reset on every search.
            self._last_conflict_check = result.get("conflict_check")
        else:
            # Pre-LINEAGE-1 services returned a bare top-level array.
            raw = result if isinstance(result, list) else []
        return normalize_items(raw)

    def search_by_metadata(
        self, metadata_key: str, metadata_value: str, top_k: int = 10, **kwargs: Any
    ) -> list[MemoryResult]:
        """GET /memory/by-metadata — exact metadata match."""
        # Service caps limit at 200 (crud.py get_memory_by_metadata); top_k was
        # previously dropped entirely, silently pinning every call to the default 25.
        params = {
            "metadata_key": metadata_key,
            "metadata_value": metadata_value,
            "limit": str(max(1, min(top_k, 200))),
        }
        params.update(
            {k: kwargs[k] for k in ("since", "until") if kwargs.get(k) is not None}
        )
        result = self._request("GET", "/memory/by-metadata", params=params)
        if isinstance(result, dict):
            # Surface the error rather than returning [error_dict] as a fake item.
            if err := self._fmt_error(result):
                raise RuntimeError(err)
            # The service returns the {"items": [...], "count": N} envelope, never a
            # bare item. Wrapping the envelope as one item made normalize_item's
            # all-.get()-with-defaults path emit a single BLANK memory and discard
            # every real hit — silent, unraisable, and indistinguishable from a
            # genuine one-result match. Same class as the LINEAGE-1 bug in search().
            rows = result.get("items")
            raw = rows if isinstance(rows, list) else []
        else:
            # Pre-GRAPH-API-1l services returned a bare top-level array.
            raw = result if isinstance(result, list) else []
        return normalize_items(raw)

    def recall(self, cwd: str | None = None, top_k: int = 10, **kwargs: Any) -> str:
        """Client-side recall — no /memory/recall endpoint in the hosted API."""
        requested = max(1, top_k)
        # Preserve service ranking and the entire evidence budget in one query.
        # BUG-CONFLICT-BACKEND-RECALL-FLAG-1: the flag goes to the search call that checks it (same body key as
        # recall_pack); search() keeps core's "could not decide" marker in _last_conflict_check, printed below.
        search_kwargs = {}
        if "fail_if_conflicted" in kwargs:
            search_kwargs["fail_if_conflicted"] = kwargs["fail_if_conflicted"]
        results = self.search(cwd or "", top_k=requested, **search_kwargs)
        from smartmemory_mcp.tools.common import conflict_check_text

        marker = conflict_check_text(self._last_conflict_check)
        seen: set[str] = set()
        items: list[MemoryResult] = []
        for r in results:
            iid = r["item_id"]
            if iid and iid not in seen:
                seen.add(iid)
                items.append(r)
        recall_floor = float(os.environ.get("SMARTMEMORY_RECALL_FLOOR", "0.3"))
        items = [
            r
            for r in items
            if (r.get("confidence") if r.get("confidence") is not None else 1.0)
            >= recall_floor
        ]
        items = [r for r in items if not r.get("reference")]
        if not items:
            # An empty answer is not "no memories" when the check could not decide.
            return marker
        lines = ["## SmartMemory Context"]
        for item in items[:top_k]:
            conf = item.get("confidence", 1.0)
            conf_marker = "~" if isinstance(conf, (int, float)) and conf < 0.5 else ""
            stale_marker = "" if not item.get("stale") else "!"
            lines.append(
                f"- {stale_marker}{conf_marker}[{item['memory_type']}]{supersession_label(item)} {item['content']}"
            )
        if marker:
            lines.append(marker)
        return "\n".join(lines)

    def ingest(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> dict[str, Any] | str:
        """POST /memory/ingest (full pipeline). Returns the service response, unread."""
        return self._ingest_raw(content, memory_type, **kwargs)

    def ingest_with_receipt(
        self, content: str, memory_type: str = "semantic", **kwargs: Any
    ) -> SaveReturn:
        """POST /memory/ingest and keep the save receipt when the service returns one (see ``SaveReturn``)."""
        return read_wire_save(
            self._ingest_raw(content, memory_type, **kwargs), op="ingest"
        )

    def _ingest_raw(
        self, content: str, memory_type: str, **kwargs: Any
    ) -> dict[str, Any]:
        context: dict[str, Any] = {"memory_type": memory_type}
        # Merge metadata as top-level context keys (service merges context into pipeline state)
        metadata = kwargs.get("metadata")
        if metadata and isinstance(metadata, dict):
            context.update(metadata)
        context.update(kwargs.get("context") or {})
        if kwargs.get("origin") and not context.get("origin"):
            context["origin"] = kwargs["origin"]
        body: dict[str, Any] = {"content": content, "context": context}
        if (wait := save_wait(kwargs)) is not None:
            body["wait"] = wait
        result = self._request("POST", "/memory/ingest", timeout=120, json=body)
        if self._fmt_error(result):
            return self._save_error(result)
        return result or {}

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
        """POST /memory/ingest/conversation (RLM-1g)."""
        body: dict[str, Any] = {"turns": turns}
        if session_boundaries is not None:
            body["session_boundaries"] = session_boundaries
        if conversation_id is not None:
            body["conversation_id"] = conversation_id
        if session_dates is not None:
            body["session_dates"] = session_dates
        if turns_per_chunk != 15:
            body["turns_per_chunk"] = turns_per_chunk
        if max_chunk_chars != 12000:
            body["max_chunk_chars"] = max_chunk_chars
        if max_concurrent != 4:
            body["max_concurrent"] = max_concurrent
        if kwargs.get("context") is not None:
            body["context"] = kwargs["context"]
        result = self._request(
            "POST", "/memory/ingest/conversation", timeout=300, json=body
        )
        if self._fmt_error(result):
            return self._save_error(result)
        return result or {}

    def clear_user_memories(self, **kwargs: Any) -> dict[str, Any]:
        """DELETE /memory/clear-all."""
        params: dict[str, str] = {}
        if kwargs.get("nuclear"):
            params["nuclear"] = "true"
        return self._request("DELETE", "/memory/clear-all", params=params) or {}

    def stats(self, **kwargs: Any) -> dict[str, Any]:
        """GET /memory/health."""
        result = self._request("GET", "/memory/health")
        if err := self._fmt_error(result):
            logger.warning(
                "Memory statistics unavailable; total and per-type counts were lost because "
                "GET /memory/health failed: %s",
                err,
            )
            raise RuntimeError(err)
        if not isinstance(result, dict):
            logger.warning(
                "Memory statistics unavailable; total and per-type counts were lost because "
                "GET /memory/health returned %s instead of an object.",
                type(result).__name__,
            )
            raise RuntimeError("GET /memory/health returned an invalid response.")
        return result

    def health(self) -> dict[str, Any]:
        """GET /health — API-level health check."""
        try:
            r = httpx.get(f"{self._api_url}/health", timeout=10)
            r.raise_for_status()
            return {"healthy": True, "api_url": self._api_url}
        except Exception as e:
            return {"healthy": False, "error": str(e), "api_url": self._api_url}

    def list_memories(self, **kwargs: Any) -> dict[str, Any] | list[MemoryResult]:
        """GET /memory/list — list memories, optionally filtered by metadata.

        GRAPH-API-1l added `metadata_key`/`metadata_value` to this route (the
        supported replacement for the deprecated `/memory/by-metadata`). This
        method previously forwarded ONLY limit/offset while accepting arbitrary
        kwargs, so a caller passing filters got a silently UNFILTERED list —
        wrong results, no error. Forward them explicitly.
        """
        params: dict[str, str] = {}
        if "limit" in kwargs:
            params["limit"] = str(kwargs["limit"])
        if "offset" in kwargs:
            params["offset"] = str(kwargs["offset"])
        if kwargs.get("order") is not None:
            params["order"] = str(kwargs["order"])

        # The service 422s unless both are supplied together (crud.py list_memories).
        # Catch it here so the caller gets a clear message instead of an HTTP error
        # surfaced through _fmt_error.
        mkey, mval = kwargs.get("metadata_key"), kwargs.get("metadata_value")
        if (mkey is None) != (mval is None):
            missing = "metadata_value" if mkey is not None else "metadata_key"
            raise ValueError(
                f"metadata_key and metadata_value must be supplied together; {missing} is missing."
            )
        if mkey is not None:
            params["metadata_key"] = str(mkey)
            params["metadata_value"] = str(mval)

        result = self._request("GET", "/memory/list", params=params or None)
        if isinstance(result, dict):
            # Surface the error instead of masking a backend 500 as "no memories".
            if err := self._fmt_error(result):
                logger.warning(
                    "Memory list unavailable; page items and corpus total were lost because "
                    "GET /memory/list failed: %s",
                    err,
                )
                raise RuntimeError(err)
            # Service returns paginated dict with "items" and "total".
            # isinstance-guarded like search_by_metadata: a regressed
            # {"items": {...}} would otherwise become one blank memory per dict
            # key instead of surfacing a contract error.
            rows = result.get("items")
            if not isinstance(rows, list):
                logger.warning(
                    "Memory list unavailable; page items and corpus total were lost because "
                    "GET /memory/list returned an 'items' value that was not a list."
                )
                raise RuntimeError(
                    "GET /memory/list returned an invalid response: 'items' must be a list."
                )

            page = {**result, "items": normalize_items(rows)}
            if "total" not in result:
                logger.warning(
                    "Memory list response omitted 'total'; corpus size was lost because the "
                    "service returned only page items."
                )
            return page

        if isinstance(result, list):
            logger.warning(
                "Memory list response used the legacy bare-list shape; corpus total is unavailable "
                "because the service returned only page items."
            )
            return normalize_items(result)

        logger.warning(
            "Memory list unavailable; page items and corpus total were lost because "
            "GET /memory/list returned %s instead of an object or list.",
            type(result).__name__,
        )
        raise RuntimeError("GET /memory/list returned an invalid response.")

    def ingest_document(
        self,
        source: str,
        *,
        source_type: str = "auto",
        chunk_size: int = 2000,
        chunk_strategy: str = "paragraph",
        reference: bool = False,
    ) -> dict[str, Any]:
        """POST /memory/ingest/document (public URLs only on the service)."""
        result = self._request(
            "POST",
            "/memory/ingest/document",
            timeout=300,
            json={
                "source": source,
                "source_type": source_type,
                "chunk_size": chunk_size,
                "chunk_strategy": chunk_strategy,
                "reference": reference,
            },
        )
        if err := self._fmt_error(result):
            raise RuntimeError(err)
        return result

    def ingest_document_with_receipt(self, source: str, **kwargs: Any) -> SaveReturn:
        """POST /memory/ingest/document and keep the save receipt when the service returns one."""
        return read_wire_save(
            self.ingest_document(source, **kwargs), op="ingest_document"
        )

    def ingest_conversation_with_receipt(
        self, turns: list, **kwargs: Any
    ) -> SaveReturn:
        """POST /memory/ingest/conversation and keep the save receipt when the service returns one."""
        return read_wire_save(
            self.ingest_conversation_sync(turns, **kwargs), op="ingest_conversation"
        )

    # --- MemoryBackend protocol: NOT available in remote mode --------------------

    def ingest_structured(
        self, items: list[dict[str, Any]], **kwargs: Any
    ) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def ingest_structured_with_receipt(
        self, data: dict[str, Any], schema: str | None = None, **kwargs: Any
    ) -> SaveReturn:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def get_all_items_debug(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def run_evolution_cycle(self, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    # CORE-MEMORY-DYNAMICS-1 M1b: commit_working_to_* removed — ConsolidationRouter
    # now routes at ingest.

    def run_evolver(self, evolver_name: str, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def run_clustering(self, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def reflect(self, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def summary(self, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def orphaned_notes(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def find_old_notes(self, **kwargs: Any) -> list[dict[str, Any]]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def personalize(self, query: str, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def update_from_feedback(
        self, item_id: str, feedback: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def ground(self, item_id: str, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def link(self, source_id: str, target_id: str, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def add_edge(
        self, source_id: str, target_id: str, relation: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def get_links(self, item_id: str, **kwargs: Any) -> list[dict[str, Any]]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def get_neighbors(self, item_id: str, **kwargs: Any) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    def read_around(
        self,
        item_id: str,
        char_budget: int = 20000,
        before_ratio: float = 0.3,
        after_ratio: float = 0.7,
        cursor: dict | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """POST /memory/read-around — auto-centered conversation read (CORE-RECALL-CENTERED-1 P2)."""
        body: dict[str, Any] = {
            "item_id": item_id,
            "char_budget": char_budget,
            "before_ratio": before_ratio,
            "after_ratio": after_ratio,
        }
        if cursor is not None:
            body["cursor"] = cursor
        return self._request("POST", "/memory/read-around", json=body)

    def find_shortest_path(
        self, source_id: str, target_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Not available in remote mode."""
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    # --- Retrieval feedback (SELF-IMPROVE-6) -------------------------------------

    def submit_feedback(
        self, search_session_id: str, result_used: list[str], **kwargs: Any
    ) -> dict[str, Any]:
        """POST /memory/result-feedback — submit result-selection feedback."""
        return self._request(
            "POST",
            "/memory/result-feedback",
            json={"search_session_id": search_session_id, "result_used": result_used},
        )

    # --- Decision lifecycle (MCP-REMOTE-DECISIONS-1) ------------------------------
    #
    # Contract read-only against
    # smart-memory-service/memory_service/api/routes/decisions.py. The service
    # returns `Decision.to_dict()` verbatim for reads, so these methods hand the
    # tool exactly the shape LocalBackend produces and rendering stays identical.
    #
    # Error policy (no-silent-degradation): 404 on an addressed decision is genuine
    # absence and returns None; EVERY other failure raises a RuntimeError naming the
    # status and the route. A decision write must never report success, and a
    # decision read must never look like "no decisions", because the API was down.

    _DECISION_CTX_KEYS = frozenset(
        {"user_id", "tenant_id", "workspace_id", "team_id", "isolation_level"}
    )

    def _decision_request(
        self,
        method: str,
        path: str,
        *,
        none_on_404: bool = False,
        **kwargs: Any,
    ) -> Any:
        """Call a decision route, raising loudly on anything but genuine absence."""
        return self._decision_result(method, path, self._request(method, path, **kwargs), none_on_404=none_on_404)

    def _decision_result(self, method: str, path: str, result: Any, *, none_on_404: bool = False) -> Any:
        """Read a decision route's answer (:meth:`_decision_request`): typed refusals raise, absence is None."""
        refused = self._conflict_detail_code(result, REPLACEMENT_REFUSAL_CODES)
        if refused is not None:
            raise DecisionReplacementRefused(str(refused["code"]), str(refused.get("message") or ""))
        if decided := self._conflict_detail(result, "already_decided"):
            raise DecisionAlreadyDecided(
                str(decided.get("review_id")),
                decided.get("action"),
                str(decided.get("outcome") or decided.get("action") or "settled"),
            )
        # DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the create door's refusals, each with nothing stored.
        if conflict := self._conflict_detail(result, "decision_conflict"):
            raise DecisionConflict(
                str(conflict.get("message") or ""),
                list(conflict.get("conflicts") or []),
                list(conflict.get("choices") or []),
            )
        if down := self._error_detail(result, "decision_conflict_check_unavailable"):
            raise DecisionConflictCheckUnavailable(str(down.get("message") or ""), down.get("check_error"))
        if bad := self._error_detail(result, "invalid_conflict_choice"):
            raise ValueError(str(bad.get("message") or "invalid conflict choice; nothing was saved"))
        if err := self._fmt_error(result):
            status = result.get("status_code")
            if none_on_404 and (
                status == 404 or (status is None and err.startswith("API error 404:"))
            ):
                return None
            raise RuntimeError(f"{method} {path} failed: {err}")
        if result is None:
            raise RuntimeError(f"{method} {path} failed: empty response from the API")
        return result

    @classmethod
    def _strip_scope(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Drop the server-only identity the write routes echo back.

        `models.py` is explicit that workspace/tenant/user ids must never reach an
        MCP client; the create/supersede/retract routes splat `scope.get_context_dict()`
        into their response, so strip it here rather than at every render site.
        """
        return {k: v for k, v in payload.items() if k not in cls._DECISION_CTX_KEYS}

    def signed_in_email(self) -> str:
        """The signed-in account's email (MCP-DECISION-CAPTURE-GAPS-1: never a stated name). Empty = could not be read,
        also after a second lookup, which is not the same as having no account."""
        self._bootstrap_from_api_key()
        if not self._session.get("user_email") and self._session["access_token"]:
            self._read_account()
        return str(self._session.get("user_email") or "")

    def decision_create(self, content: str, **kwargs: Any) -> dict[str, Any]:
        """POST /memory/decisions/create."""
        body: dict[str, Any] = {
            "content": content,
            "decision_type": kwargs.get("decision_type", "inference"),
            "confidence": kwargs.get("confidence", 0.8),
        }
        for key in (
            "recommended_by",
            "decided_by",
            "source_trace_id",
            "evidence_ids",
            "domain",
            "tags",
            "rejected_alternatives",
            "rationale",
            "constraints",
            "valid_start_time",
            "source_type",
        ):
            value = kwargs.get(key)
            if value is not None:
                body[key] = value
        body.update(scoped_options(scope_go_lives=kwargs.get("scope_go_lives")))
        # DECISION-CREATE-CONFLICT-CHECK-ALL-PATHS-1: the caller's answer to an earlier DecisionConflict.
        if kwargs.get("conflict_choices") is not None:
            body["conflict_choices"] = kwargs["conflict_choices"]
        return self._strip_scope(
            self._decision_request("POST", "/memory/decisions/create", json=body)
        )

    def decision_effects(self, decision_id: str) -> dict[str, Any]:
        path = f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/effects"
        return self._decision_request("GET", path)

    def decision_effects_preview(self, text: str) -> dict[str, Any]:
        return self._decision_request("POST", "/memory/decisions/effects/preview", json={"text": text})

    def decision_get(
        self,
        decision_id: str,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> dict[str, Any] | None:
        """GET /memory/decisions/{decision_id} (``?as_of=`` when set)."""
        return self._decision_request(
            "GET",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}",
            none_on_404=True,
            **self._validity_params(as_of, business_scope, valid_at),
        )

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
        """GET /memory/decisions (``status`` is the route's lifecycle filter; omitted means active)."""
        params: dict[str, Any] = {"min_confidence": min_confidence, "limit": limit}
        if status is not None:
            params["status"] = status
        if domain is not None:
            params["domain"] = domain
        if decision_type is not None:
            params["decision_type"] = decision_type
        if as_of is not None:
            params["as_of"] = as_of
        params.update(
            self._validity_params(as_of, business_scope, valid_at).get("params", {})
        )
        result = self._decision_request("GET", "/memory/decisions", params=params)
        return list(result.get("decisions") or [])

    def decision_search(
        self,
        topic: str,
        limit: int = 20,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> list[dict[str, Any]]:
        """GET /memory/decisions/search."""
        params: dict[str, Any] = {"topic": topic, "limit": limit}
        if as_of is not None:
            params["as_of"] = as_of
        params.update(
            self._validity_params(as_of, business_scope, valid_at).get("params", {})
        )
        result = self._decision_request(
            "GET", "/memory/decisions/search", params=params
        )
        return DecisionRows(result.get("decisions") or [], result.get("matched_ids"))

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
        """POST /memory/decisions/{decision_id}/supersede."""
        if replacement_id is not None:
            refuse_onto_extras(
                new_content,
                new_decision_type,
                new_confidence,
                rejected_alternatives=rejected_alternatives,
                rationale=rationale,
                constraints=constraints,
                scope_go_lives=scope_go_lives,
                valid_from=valid_from,
                recommended_by=recommended_by,
                decided_by=decided_by,
                source_type=source_type,
            )
            path = f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/supersede"
            result = self._decision_request(
                "POST", path, none_on_404=True, json={"reason": reason, "replacement_id": replacement_id}
            )
            return self._strip_scope(result) if result is not None else None
        if new_content is None:
            raise TypeError("decision_supersede needs new_content or replacement_id")
        body: dict[str, Any] = {
            "new_content": new_content,
            "new_decision_type": new_decision_type,
            "new_confidence": new_confidence,
            "reason": reason,
        }
        if recommended_by is not None:
            body["recommended_by"] = recommended_by
        if decided_by is not None:
            body["decided_by"] = decided_by
        if source_type is not None:
            body["source_type"] = source_type
        if rejected_alternatives is not None:
            body["rejected_alternatives"] = rejected_alternatives
        if rationale is not None:
            body["rationale"] = rationale
        if constraints is not None:
            body["constraints"] = constraints
        body.update(
            scoped_options(scope_go_lives=scope_go_lives, valid_from=valid_from)
        )
        result = self._decision_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/supersede",
            none_on_404=True,
            json=body,
        )
        return self._strip_scope(result) if result is not None else None

    def decision_retract(self, decision_id: str, reason: str) -> dict[str, Any] | None:
        """POST /memory/decisions/{decision_id}/retract."""
        result = self._decision_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/retract",
            none_on_404=True,
            json={"reason": reason},
        )
        return self._strip_scope(result) if result is not None else None

    def decision_restore(self, decision_id: str, reason: str) -> dict[str, Any] | None:
        """POST /memory/decisions/{decision_id}/restore (DECISION-RESTORE-ONE-ACTION-1). 404 is None; the route's
        403/409 refusals raise DecisionRestoreRefused with the detail code; anything else raises RuntimeError."""
        path = f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/restore"
        result = self._request("POST", path, json={"reason": reason})
        if err := self._fmt_error(result):
            status = result.get("status_code")
            if status == 404:
                return None
            body = result.get("body")
            detail = body.get("detail") if isinstance(body, dict) else None
            if status in (403, 409) and isinstance(detail, dict) and detail.get("code"):
                raise DecisionRestoreRefused(
                    str(detail["code"]),
                    str(detail.get("message") or err),
                    detail.get("newer_decision_id"),
                )
            raise RuntimeError(f"POST {path} failed: {err}")
        if result is None:
            raise RuntimeError(f"POST {path} failed: empty response from the API")
        return self._strip_scope(result)

    def decision_history(
        self,
        decision_id: str,
        limit: int | None = None,
        before: str | None = None,
        as_of: str | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any] | None:
        """GET /memory/decisions/{decision_id}/history (STUDIO-DECISION-VIEW-1). 404 (unknown or not readable) is None."""
        params = {
            key: value
            for key, value in (
                ("limit", limit),
                ("before", before),
                ("cursor", cursor),
                ("as_of", as_of),
            )
            if value is not None
        }
        return self._decision_request(
            "GET",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/history",
            none_on_404=True,
            **({"params": params} if params else {}),
        )

    def decision_sites(
        self,
        decision_id: str,
        at: str | None = None,
        scopes: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """GET /memory/decisions/{decision_id}/sites (STUDIO-DECISION-VIEW-1), one call for the whole table. Each extra
        site is sent as one repeated ``scope`` query value (JSON object). 404 is None."""
        params: dict[str, Any] = {}
        if at is not None:
            params["at"] = at
        if scopes:
            params["scope"] = [json.dumps(s, separators=(",", ":")) for s in scopes]
        return self._decision_request(
            "GET",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/sites",
            none_on_404=True,
            **({"params": params} if params else {}),
        )

    def decision_reinforce(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any] | None:
        """POST /memory/decisions/{decision_id}/reinforce."""
        return self._decision_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/reinforce",
            none_on_404=True,
            json={"evidence_id": evidence_id},
        )

    def decision_contradict(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any] | None:
        """POST /memory/decisions/{decision_id}/contradict."""
        return self._decision_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/contradict",
            none_on_404=True,
            json={"evidence_id": evidence_id},
        )

    def _evidence_request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call an evidence route (SM-EVIDENCE-TYPE-1). The route's refusals (404 not found, 409 ended decision or a
        different body, 422 wrong type or a malformed record) raise EvidenceRefused with the route's detail, as local
        mode does; anything else raises RuntimeError."""
        result = self._request(method, path, **kwargs)
        if err := self._fmt_error(result):
            if result.get("status_code") in (404, 409, 422):
                body = result.get("body")
                detail = body.get("detail") if isinstance(body, dict) else None
                raise EvidenceRefused(detail if isinstance(detail, str) else err)
            raise RuntimeError(f"{method} {path} failed: {err}")
        if result is None:
            raise RuntimeError(f"{method} {path} failed: empty response from the API")
        return result

    def decision_link_evidence(
        self, decision_id: str, evidence_id: str
    ) -> dict[str, Any]:
        """POST /memory/decisions/{decision_id}/evidence."""
        return self._evidence_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/evidence",
            json={"evidence_id": evidence_id},
        )

    def evidence_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """POST /memory/evidence."""
        return self._evidence_request(
            "POST", "/memory/evidence", json={"record": record}
        )

    def decision_provenance(
        self,
        decision_id: str,
        as_of: str | None = None,
        business_scope: dict[str, Any] | None = None,
        valid_at: str | None = None,
    ) -> dict[str, Any] | None:
        """GET /memory/decisions/{decision_id}/provenance (``?as_of=`` when set)."""
        return self._decision_request(
            "GET",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/provenance",
            none_on_404=True,
            **self._validity_params(as_of, business_scope, valid_at),
        )

    @staticmethod
    def _validity_params(as_of, business_scope, valid_at):
        params = scoped_options(business_scope=business_scope, valid_at=valid_at)
        if "business_scope" in params:
            params["business_scope"] = json.dumps(
                params["business_scope"], separators=(",", ":")
            )
        if as_of is not None:
            params["as_of"] = as_of
        return {"params": params} if params else {}

    @staticmethod
    def _as_of_params(as_of: str | None) -> dict[str, Any]:
        """``{"params": {"as_of": ...}}`` for a dated GET, ``{}`` otherwise (the request stays as before)."""
        return {} if as_of is None else {"params": {"as_of": as_of}}

    def decision_find_conflicts(self, decision_id: str) -> dict[str, Any] | None:
        """POST /memory/decisions/{decision_id}/conflicts."""
        return self._decision_request(
            "POST",
            f"/memory/decisions/{path_id(decision_id, under='/memory/decisions/')}/conflicts",
            none_on_404=True,
            json={},
        )

    def decision_create_pending(
        self,
        content: str,
        requirements: list[dict[str, Any]],
        domain: str | None = None,
        tags: list[str] | None = None,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        """POST /memory/decisions/pending/create."""
        body: dict[str, Any] = {"content": content, "requirements": requirements}
        if domain is not None:
            body["domain"] = domain
        if tags:
            body["tags"] = tags
        if source_type is not None:
            body["source_type"] = source_type
        return self._decision_request(
            "POST", "/memory/decisions/pending/create", json=body
        )

    def decision_resolve_requirement(
        self, decision_id: str, requirement_id: str, memory_id: str
    ) -> bool:
        """POST /memory/decisions/pending/{decision_id}/resolve.

        The route 404s when the requirement is not on the decision, which is the
        same "not found" the local path reports as False — not an API failure.
        """
        result = self._decision_request(
            "POST",
            f"/memory/decisions/pending/{path_id(decision_id, under='/memory/decisions/pending/')}/resolve",
            none_on_404=True,
            json={"requirement_id": requirement_id, "memory_id": memory_id},
        )
        return bool(result and result.get("resolved"))

    def decision_try_activate(self, decision_id: str) -> bool | None:
        """POST /memory/decisions/pending/{decision_id}/activate. None when the route reads no decision back (unknown,
        or another workspace's: the route answers ``decision: null``), so the tool says "not found", never "pending"."""
        result = self._decision_request(
            "POST",
            f"/memory/decisions/pending/{path_id(decision_id, under='/memory/decisions/pending/')}/activate",
            json={},
        )
        if not result.get("activated") and result.get("decision") is None:
            return None
        return bool(result.get("activated"))

    # -- Plans, anchors, failure journal (SM-LOCAL-TOOLS-1) --
    #
    # Patterns moved to the REST client at the end of this class (SM-PATTERN-CRUD-1).
    # Remote mode still does not run most of these. Before, the tools built a core manager over
    # this wrapper: the writes stopped at ``ingest_structured`` (this same message) and the list
    # reads raised AttributeError on ``_graph``; those now give this one message. The two reads
    # that reached the service through ``get``/``search`` keep that path unchanged. The service
    # has the routes (memory_service/api/routes/{patterns,plans,anchors,failures}.py); a client
    # for them here is its own unit.

    def _not_in_remote_mode(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise NotImplementedError("Not available in remote mode. Use local backend.")

    plan_create = plan_active = plan_update_task = _not_in_remote_mode
    anchor_set = anchor_list = anchor_clear = anchor_graduate = _not_in_remote_mode
    anchor_check_drift = log_failure = _not_in_remote_mode

    def plan_get(self, plan_id: str) -> dict[str, Any] | None:
        """PlanManager over this wrapper, as the tool ran it before (a ``get`` by id)."""
        from smartmemory.plans.manager import PlanManager

        return PlanManager(self).get(plan_id)

    def check_failure(
        self, error_type: str, context: str, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """FailureJournal over this wrapper, as the tool ran it before (a ``search``)."""
        from smartmemory.plans.failure_journal import FailureJournal

        return FailureJournal(self).check_before_retry(error_type, context, top_k)

    # -- Checkpoints over /memory/checkpoints (CONTINUITY-MCP-1) --

    def _checkpoint_request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """A contract error detail raises CheckpointRefused; any other failure raises RuntimeError, never ``none``."""
        result = self._request(method, path, **kwargs)
        if err := self._fmt_error(result):
            body = result.get("body")
            detail = body.get("detail") if isinstance(body, dict) else None
            if isinstance(detail, dict) and detail.get("code"):
                raise CheckpointRefused(detail)
            raise RuntimeError(f"{method} {path} failed: {err}")
        if not isinstance(result, dict):
            if method == "POST":
                return {}  # no receipt: the save tool reports it as not confirmed, never as saved or failed
            raise RuntimeError(f"{method} {path} failed: empty or unreadable response from the API")
        return result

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
        """POST /memory/checkpoints; a field left out is not sent."""
        optional = {
            "thread": thread,
            "plan_id": plan_id,
            "blocker": blocker,
            "sources": sources,
            "visibility": visibility,
            "created_by": created_by or None,
            "agent_id": agent_id,
        }
        body = {"progress": progress, "next_action": next_action}
        body.update({name: value for name, value in optional.items() if value is not None})
        return self._checkpoint_request("POST", "/memory/checkpoints", json=body)

    def checkpoint_latest(self, thread: str | None = None, plan_id: str | None = None) -> dict[str, Any]:
        """GET /memory/checkpoints/latest."""
        params = {name: value for name, value in (("thread", thread), ("plan_id", plan_id)) if value is not None}
        result = self._checkpoint_request("GET", "/memory/checkpoints/latest", params=params or None)
        if result.get("state") not in ("found", "derived", "none"):
            raise RuntimeError("GET /memory/checkpoints/latest answered without a state")
        return result

    # -- Adherence patterns over /memory/patterns (SM-PATTERN-CRUD-1, OWNER D-0089) --
    #
    # The REST routes, never core: same loud-failure rule as the decision block
    # (absence is None, anything else raises), server-only identity stripped from the
    # responses. ``pattern_seed`` reads the client's MEMORY.md dir HERE (links confined
    # to the dir, pattern_seed_reader.py) and sends text only; the server never sees a path.

    _PATTERN_EDITOR = "mcp:remote"

    def pattern_query(
        self,
        scope: str | None = None,
        severity: str | None = None,
        free_text: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """GET /memory/patterns (filters conjunctive; the route caps limit at 500)."""
        params: dict[str, Any] = {"limit": max(1, min(int(limit), 500))}
        if scope is not None:
            params["scope"] = scope
        if severity is not None:
            params["severity"] = severity
        if free_text is not None:
            params["q"] = free_text
        result = self._decision_request("GET", "/memory/patterns", params=params)
        return list(result.get("patterns") or [])

    def pattern_get(self, pattern_id: str) -> dict[str, Any] | None:
        """GET /memory/patterns/{id}; None on 404."""
        result = self._decision_request(
            "GET",
            f"/memory/patterns/{path_id(pattern_id, under='/memory/patterns/')}",
            none_on_404=True,
        )
        return None if result is None else result.get("pattern")

    def pattern_list(self, limit: int = 200) -> list[dict[str, Any]]:
        """GET /memory/patterns with no filters."""
        return self.pattern_query(limit=limit)

    def pattern_create(
        self,
        title: str,
        content: str,
        severity: str = "warn",
        scope: list[str] | None = None,
        examples: list[dict[str, Any]] | None = None,
        rationale: str = "",
    ) -> dict[str, Any]:
        """POST /memory/patterns; the server stamps ``updated_by = rest:<user>``."""
        body = {
            "title": title,
            "content": content,
            "severity": severity,
            "scope": list(scope or []),
            "examples": list(examples or []),
            "rationale": rationale,
            "source": self._PATTERN_EDITOR,
        }
        result = self._decision_request("POST", "/memory/patterns", json=body)
        return result["pattern"]

    def pattern_update(
        self, pattern_id: str, /, **fields: Any
    ) -> dict[str, Any] | None:
        """PUT /memory/patterns/{id}; None on 404. A protected field is the route's 422 (raises)."""
        body = dict(fields, updated_by=self._PATTERN_EDITOR)
        result = self._decision_request(
            "PUT",
            f"/memory/patterns/{path_id(pattern_id, under='/memory/patterns/')}",
            none_on_404=True,
            json=body,
        )
        return None if result is None else result.get("pattern")

    def pattern_retire(
        self, pattern_id: str, reason: str = "retired via MCP"
    ) -> dict[str, Any] | None:
        """DELETE /memory/patterns/{id} (soft retract); None on 404."""
        result = self._decision_request(
            "DELETE",
            f"/memory/patterns/{path_id(pattern_id, under='/memory/patterns/')}",
            none_on_404=True,
            params={"reason": reason},
        )
        return None if result is None else self._strip_scope(result)

    def pattern_seed(self, directory: str) -> dict[str, Any]:
        """Read <directory>/MEMORY.md here, POST /memory/patterns/seed with the text only."""
        from .pattern_seed_reader import read_memory_dir

        index_text, files, refused = read_memory_dir(Path(directory) / "MEMORY.md")
        body = {
            "index_text": index_text,
            "files": files,
            "refused": refused,
            "source_prefix": f"{self._PATTERN_EDITOR}:memory_md",
        }
        result = self._decision_request("POST", "/memory/patterns/seed", json=body)
        return {
            "created": list(result.get("created") or []),
            "skipped": list(result.get("skipped") or []),
        }
