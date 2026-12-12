"""Google Chat MCP configuration, read once from the environment (fails loud on a missing value)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from ..hosted.config import DEFAULT_ALLOWED_CLIENT_REDIRECTS

DEFAULT_GCHAT_PORT = 8017
DEFAULT_ALLOWED_DOMAINS: tuple[str, ...] = ("smartmemory.ai",)
DEFAULT_CHAT_API_BASE = "https://chat.googleapis.com"

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}

_REQUIRED_VARS: tuple[tuple[str, str], ...] = (
    ("public_base_url", "MCP_PUBLIC_BASE_URL"),
    ("google_client_id", "GCHAT_MCP_GOOGLE_CLIENT_ID"),
    ("google_client_secret", "GCHAT_MCP_GOOGLE_CLIENT_SECRET"),
    ("jwt_signing_key", "MCP_JWT_SIGNING_KEY"),
    ("state_encryption_key", "MCP_STATE_ENCRYPTION_KEY"),
    ("redis_url", "MCP_REDIS_URL"),
)


@dataclass(frozen=True)
class GChatConfig:
    """Resolved settings. `allow_send` is ON unless GCHAT_MCP_ALLOW_SEND is a false value (owner 2026-12-12)."""

    public_base_url: str
    google_client_id: str
    google_client_secret: str
    jwt_signing_key: str
    state_encryption_key: str
    redis_url: str
    allowed_domains: tuple[str, ...] = DEFAULT_ALLOWED_DOMAINS
    allowed_client_redirects: list[str] = field(
        default_factory=lambda: list(DEFAULT_ALLOWED_CLIENT_REDIRECTS)
    )
    allow_send: bool = True
    chat_api_base: str = DEFAULT_CHAT_API_BASE
    port: int = DEFAULT_GCHAT_PORT
    trust_proxy: bool = False

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> GChatConfig:
        source = os.environ if env is None else env
        values: dict[str, object] = {}
        for attribute, name in _REQUIRED_VARS:
            raw = (source.get(name) or "").strip()
            if not raw:
                raise RuntimeError(
                    f"The Google Chat MCP requires the {name} environment variable to be set."
                )
            values[attribute] = raw.rstrip("/") if attribute.endswith("url") else raw

        domains = _csv(source.get("GCHAT_MCP_ALLOWED_DOMAINS"))
        values["allowed_domains"] = tuple(d.lower() for d in domains) or DEFAULT_ALLOWED_DOMAINS
        redirects = _csv(source.get("MCP_ALLOWED_CLIENT_REDIRECTS"))
        values["allowed_client_redirects"] = redirects or list(DEFAULT_ALLOWED_CLIENT_REDIRECTS)
        values["allow_send"] = not _off(source.get("GCHAT_MCP_ALLOW_SEND"))
        values["trust_proxy"] = _flag(source.get("MCP_TRUST_PROXY"))
        values["chat_api_base"] = (
            (source.get("GCHAT_API_BASE") or DEFAULT_CHAT_API_BASE).strip().rstrip("/")
        )
        port_raw = (source.get("MCP_HOSTED_PORT") or "").strip()
        try:
            values["port"] = int(port_raw) if port_raw else DEFAULT_GCHAT_PORT
        except ValueError as exc:
            raise RuntimeError(f"MCP_HOSTED_PORT must be an integer, got {port_raw!r}.") from exc
        return cls(**values)  # type: ignore[arg-type]


def _csv(raw: str | None) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def _flag(raw: str | None) -> bool:
    return (raw or "").strip().lower() in _TRUE_VALUES


def _off(raw: str | None) -> bool:
    """True only for an explicit false value; unset or blank keeps the default (on)."""
    value = (raw or "").strip().lower()
    if value and value not in _FALSE_VALUES | _TRUE_VALUES:
        raise RuntimeError(f"GCHAT_MCP_ALLOW_SEND must be one of on/off/true/false/1/0, got {raw!r}.")
    return value in _FALSE_VALUES
