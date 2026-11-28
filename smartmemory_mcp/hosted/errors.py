"""Hosted error policy: what an error may tell a hosted client (MCP-HOSTED-DECISION-TOOLS-REST-1 review r1 MEDIUM 2).

Two layers, both hosted-only (the local and remote servers keep their messages):

1. At the source. `HostedRemoteBackend` never puts the text of a svc-api 5xx response, or of a failed request
   (exception text, the internal API URL), into an error. The error dict (or `search`'s `HostedUpstreamError`)
   carries a fixed message with the status and a short reference; the full detail is logged here at WARNING under
   that reference.
2. At the boundary. The hosted server runs FastMCP with `mask_error_details=True`, so an unexpected exception reaches
   the client as `Error calling tool '<name>'` only. `HostedIdentityMiddleware` lets a message through only when our
   own package raised it as a `RuntimeError`, `ValueError` or `TypeError` (route-authored refusals, fixed wording
   or caller-input validation text).
   library exceptions, diagnostic ValueErrors and ``KeyError`` payloads stay masked. A deliberate `ToolError`
   was never masked.
"""

from __future__ import annotations

# --- 1. Imports ----------------------------------------------------------------------------------------------------

import logging
import uuid
from pathlib import Path
from typing import Any

from fastmcp.exceptions import ToolError

logger = logging.getLogger(__name__)

_PACKAGE_ROOT = str(Path(__file__).resolve().parent.parent)
_DETAIL_LOG_CHARS = 2000


# --- 2. Layer 1: the backend's upstream failures ---------------------------------------------------------------------


class HostedDiagnosticValueError(ValueError):
    """Upstream diagnostic text that must stay masked even when raised inside this package."""


class HostedUpstreamError(RuntimeError):
    """A svc-api failure whose detail is withheld from the hosted client (the message is fixed text plus a ref)."""


def withheld(
    status: int | None, method: str, path: str, detail: Any
) -> HostedUpstreamError:
    """Log the full upstream detail under a new reference; return the error the client may see."""
    ref = uuid.uuid4().hex[:12]
    logger.warning(
        "Hosted upstream failure withheld from the client (ref %s): %s %s status=%s detail=%s",
        ref,
        method.upper(),
        path,
        status,
        str(detail)[:_DETAIL_LOG_CHARS],
    )
    what = (
        f"SmartMemory API error {status}"
        if status
        else "SmartMemory API request failed"
    )
    return HostedUpstreamError(f"{what} (details withheld; ref {ref})")


# --- 3. Layer 2: the tool-call boundary ------------------------------------------------------------------------------


def _raised_in_package(exc: BaseException) -> bool:
    """True when the innermost frame of ``exc``'s traceback is in this package's own source."""
    tb = exc.__traceback__
    if tb is None:
        return False
    while tb.tb_next is not None:
        tb = tb.tb_next
    return str(Path(tb.tb_frame.f_code.co_filename).resolve()).startswith(_PACKAGE_ROOT)


def unmasked(exc: BaseException, tool_name: str | None) -> ToolError | None:
    """The error to send in place of FastMCP's masked one, or None to keep the mask (or ``exc``) as it is.

    Step 1: only FastMCP's masked wrapper (`Error calling tool '<name>'`) is considered; every other ToolError was
    raised on purpose and passes unchanged. Step 2: its cause passes only when our code raised a runtime or
    caller-input validation error.
    """
    if (
        not isinstance(exc, ToolError)
        or str(exc) != f"Error calling tool {tool_name!r}"
    ):
        return None
    cause = exc.__cause__
    if (
        isinstance(cause, (RuntimeError, ValueError, TypeError))
        and not isinstance(cause, HostedDiagnosticValueError)
        and _raised_in_package(cause)
    ):
        return ToolError(f"Error calling tool {tool_name!r}: {cause}")
    if cause is not None:
        logger.warning(
            "Hosted tool %s failed with %s; details masked for the client.",
            tool_name,
            type(cause).__name__,
        )
    return None
