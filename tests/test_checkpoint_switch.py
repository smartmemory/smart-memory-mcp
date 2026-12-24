"""CONTINUITY-EXIT-2: the checkpoint tools are listed only when SMARTMEMORY_CHECKPOINTS is on (local and remote)."""

from __future__ import annotations

import re

import pytest

from tests.test_tier_registration import _COUNT_SNIPPET, _clean_env, _run_snippet

TOOLS = {"memory_checkpoint_save", "memory_checkpoint_get"}
# The count snippet lists through the remote capability middleware; the local run swaps in a LocalBackend.
_REMOTE_LINE = re.compile(r"^capabilities\.get_backend = .*$", re.MULTILINE)
_LOCAL_LINE = (
    "from smartmemory_mcp.backends.local import LocalBackend\n"
    "capabilities.get_backend = lambda: LocalBackend()"
)


def _listed(monkeypatch, backend: str, value: str | None) -> set[str]:
    if backend == "local":
        snippet, found = _REMOTE_LINE.subn(lambda _: _LOCAL_LINE, _COUNT_SNIPPET)
        assert found == 1
        monkeypatch.setattr("tests.test_tier_registration._COUNT_SNIPPET", snippet)
    extra = {} if value is None else {"SMARTMEMORY_CHECKPOINTS": value}
    env = _clean_env(SMARTMEMORY_API_KEY="test-key", SMARTMEMORY_MCP_FULL_TOOLS="true", **extra)
    return TOOLS & set(_run_snippet(env)["names"])


@pytest.mark.parametrize(
    "backend, value",
    [("local", None), ("local", "off"), ("local", "maybe"), ("remote", None), ("remote", "off"), ("remote", "maybe")],
)
def test_not_listed_unless_on(monkeypatch, backend, value):
    assert _listed(monkeypatch, backend, value) == set()


@pytest.mark.parametrize("backend", ["local", "remote"])
def test_listed_when_on(monkeypatch, backend):
    assert _listed(monkeypatch, backend, "on") == TOOLS
