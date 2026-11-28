"""HostedRemoteBackend — RemoteBackend with 401 re-exchange semantics (S1).

`RemoteBackend._request` turns a svc-api 401 into an error dict and `search`
turns it into a RuntimeError, so neither could implement the contract's
"one re-exchange on 401". Both now call `_on_unauthorized`; this subclass
overrides that single hook (round 2 #10, round 3 M6).
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..backends.remote import RemoteBackend
from .errors import HostedUpstreamError, withheld
from .exchange import ExchangeCache
from .identity import HostedAuthError

logger = logging.getLogger(__name__)

# The base backend's error texts for a request that never got an HTTP answer (`remote.py` `_request` and `search`).
_TRANSPORT_PREFIXES = ("Request failed:", "SmartMemory API unreachable")


# Default deny: only these reviewed service outcomes may cross the hosted boundary.
SAFE_5XX_OUTCOMES = {
    "restore_rolled_back": "Restore failed. Rollback completed.",
    "restore_incomplete": "Restore failed. Rollback did not complete.",
    "restore_record_erased": "Restore failed. The decision record was erased.",
    "decision_view_failed": "Decision view could not be read.",
    "settings_store_unavailable": "Workspace settings are unavailable.",
    "store_unavailable": "The memory store is unavailable.",
}


class HostedNdaRequiredError(RuntimeError):
    """svc-api has gated this hosted call on accepting the beta agreement."""


def _withhold_failure(result: Any, method: str, path: str) -> Any:
    """Withhold diagnostics, preserving only reviewed 5xx codes and boolean rollback outcomes.

    The error dict keeps its status so callers branch as before. 4xx refusals keep their route-worded text."""
    if not (isinstance(result, dict) and "error" in result):
        return result
    status = result.get("status_code")
    if status is not None and status < 500:
        return result
    shown = str(withheld(status, method, path, result.get("body") or result["error"]))
    out = {"error": shown}
    if status is not None:
        out.update(status_code=status, body={"detail": shown})
        body = result.get("body")
        detail = body.get("detail") if isinstance(body, dict) else None
        code = detail.get("code") if isinstance(detail, dict) else None
        if isinstance(code, str) and code in SAFE_5XX_OUTCOMES:
            safe: dict[str, Any] = {"code": code}
            if type(detail.get("rolled_back")) is bool:
                safe["rolled_back"] = detail["rolled_back"]
            fields = " ".join(
                f"{key}={str(value).lower() if type(value) is bool else value}"
                for key, value in safe.items()
            )
            out["error"] = f"{SAFE_5XX_OUTCOMES[code]} {fields} ({shown})"
            out["body"] = {"detail": safe}
    return out


class HostedRemoteBackend(RemoteBackend):
    """Per-call backend for one hosted user in one workspace."""

    _upstream_status: int | None = None

    def __init__(
        self,
        api_url: str,
        api_key: str,
        team_id: str,
        *,
        fingerprint: str,
        cache: ExchangeCache,
    ) -> None:
        super().__init__(api_url=api_url, api_key=api_key, team_id=team_id)
        self._fingerprint = fingerprint
        self._cache = cache

    def _on_unauthorized(self, response: httpx.Response) -> None:
        """Drop the cached exchange for this token, then fail loudly.

        The client's NEXT call performs a fresh exchange — the one retry the
        contract promises, executed by the client, not by a hidden loop here.
        """
        logger.warning(
            "svc-api rejected the hosted session (401); invalidating the cached "
            "exchange for fingerprint %s.",
            self._fingerprint[:12],
        )
        self._cache.invalidate(self._fingerprint)
        raise HostedAuthError("session expired, retry")

    def _search_request_body(self, body: dict[str, Any]) -> dict[str, Any]:
        """Require the service to drop speculative-derived search results."""
        body["exclude_speculative"] = True
        return body

    def _request(
        self,
        method: str,
        path: str,
        workspace_id: str | None = None,
        timeout: int = 30,
        **kwargs: Any,
    ) -> Any:
        """Add the hosted origin policy to direct search-route calls too."""
        if path == "/memory/search":
            if method.upper() == "GET":
                params = dict(kwargs.get("params") or {})
                params["exclude_speculative"] = "true"
                kwargs["params"] = params
            elif method.upper() == "POST":
                kwargs["json"] = self._search_request_body(
                    dict(kwargs.get("json") or {})
                )
        result = super()._request(method, path, workspace_id, timeout, **kwargs)
        return _withhold_failure(result, method, path)

    def search(self, query: str, top_k: int = 5, **kwargs: Any) -> Any:
        """The base search raises a 5xx body or a failed request's text as its RuntimeError; withhold that text."""
        self._upstream_status = None
        try:
            return super().search(query, top_k, **kwargs)
        except HostedUpstreamError:
            raise
        except RuntimeError as exc:
            status = self._upstream_status
            if status is not None or str(exc).startswith(_TRANSPORT_PREFIXES):
                raise withheld(status, "POST", "/memory/search", exc) from None
            raise

    def _on_http_error(self, response: httpx.Response) -> None:
        """Promote the beta gate to one shared hosted tool-error path; note a 5xx for `search` (review r1 MEDIUM 2)."""
        if response.status_code >= 500:
            self._upstream_status = response.status_code
            return
        if response.status_code != 403:
            return
        try:
            detail = response.json().get("detail")
        except (TypeError, ValueError):
            return
        if isinstance(detail, dict) and detail.get("code") == "nda_required":
            raise HostedNdaRequiredError
