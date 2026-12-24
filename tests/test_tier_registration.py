"""Integration tests for tier resolution and tool registration counts.

Tests Tasks 26 from PLAT-MCP-UNIFY-1 plan:
- resolve_tier returns correct tier based on env vars
- Server registers correct number of tools per tier

Tool registration happens at module import time (_register_tools()), so we use
subprocess to get a clean Python process for each tier test.
"""

import json
import os
import subprocess
import sys

from smartmemory_mcp.tier import Tier, resolve_tier

MCP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Snippet executed in subprocess to count tools and list names
_COUNT_SNIPPET = """\
import asyncio
import json
import os
import smartmemory_mcp.tier as tier
import smartmemory_mcp.capabilities as capabilities
from smartmemory_mcp.backends.remote import RemoteBackend

# Isolate registration from stored login credentials and local database setup.
# The listing still runs the real capability middleware against a remote backend.
tier.get_api_key = lambda: os.environ.get("SMARTMEMORY_API_KEY", "")
capabilities.get_backend = lambda: RemoteBackend(api_key="sk_test_key_123")
from smartmemory_mcp.server import mcp
tools = asyncio.run(mcp.list_tools())
print(json.dumps({"count": len(tools), "names": sorted(tool.name for tool in tools)}))
"""


def _clean_env(**overrides) -> dict[str, str]:
    """Return a copy of os.environ with tier-related vars removed, then overrides applied."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("SMARTMEMORY_API_KEY", "SMARTMEMORY_MCP_FULL_TOOLS", "SMARTMEMORY_CHECKPOINTS")
    }
    env.update(overrides)
    return env


def _run_snippet(env: dict[str, str]) -> dict:
    """Run the count snippet in a subprocess and return parsed JSON."""
    result = subprocess.run(
        [sys.executable, "-c", _COUNT_SNIPPET],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=MCP_ROOT,
    )
    assert result.returncode == 0, (
        f"Subprocess failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    # Parse the last line (skip any warnings on stderr)
    output = result.stdout.strip().splitlines()[-1]
    data = json.loads(output)
    assert "list_workspaces" in data["names"]  # Available on stdio in every tier.
    return data


# ---------------------------------------------------------------------------
# Tier resolution tests (in-process, safe because resolve_tier is stateless)
# ---------------------------------------------------------------------------


class TestResolveTier:
    def test_resolve_tier_free(self, monkeypatch):
        """No API key anywhere -> FREE."""
        monkeypatch.delenv("SMARTMEMORY_API_KEY", raising=False)
        monkeypatch.delenv("SMARTMEMORY_MCP_FULL_TOOLS", raising=False)
        # Also block keyring / file fallback paths
        monkeypatch.setattr("smartmemory_mcp.tier.get_api_key", lambda: "")
        assert resolve_tier() == Tier.FREE

    def test_resolve_tier_pro_from_env(self, monkeypatch):
        """SMARTMEMORY_API_KEY env var set -> PRO."""
        monkeypatch.setenv("SMARTMEMORY_API_KEY", "sk_test_key_123")
        monkeypatch.delenv("SMARTMEMORY_MCP_FULL_TOOLS", raising=False)
        assert resolve_tier() == Tier.PRO

    def test_resolve_tier_pro_plus(self, monkeypatch):
        """API key + SMARTMEMORY_MCP_FULL_TOOLS=true -> PRO_PLUS."""
        monkeypatch.setenv("SMARTMEMORY_API_KEY", "sk_test_key_123")
        monkeypatch.setenv("SMARTMEMORY_MCP_FULL_TOOLS", "true")
        assert resolve_tier() == Tier.PRO_PLUS

    def test_resolve_tier_pro_plus_requires_pro(self, monkeypatch):
        """SMARTMEMORY_MCP_FULL_TOOLS=true but NO API key -> FREE (not PRO+)."""
        monkeypatch.delenv("SMARTMEMORY_API_KEY", raising=False)
        monkeypatch.delenv("SMARTMEMORY_MCP_FULL_TOOLS", raising=False)
        monkeypatch.setattr("smartmemory_mcp.tier.get_api_key", lambda: "")
        # Even with full tools flag, no key means FREE
        monkeypatch.setenv("SMARTMEMORY_MCP_FULL_TOOLS", "true")
        assert resolve_tier() == Tier.FREE


# ---------------------------------------------------------------------------
# Tool count tests (subprocess — clean Python process per tier)
# ---------------------------------------------------------------------------

FREE_TOOLS = sorted(
    [
        "procedure_create",
        "procedure_get",
        "procedure_list",
        "procedure_promote",
        "procedure_dismiss",
        "procedure_record_outcome",
        "login",
        "whoami",
        "list_workspaces",
        "switch_workspace",  # MCP-SWITCH-WORKSPACE-1
        "switch_team",  # deprecated alias of switch_workspace, one release
        "create_workspace",  # WS-POLICY-10 B
        "memory_save",
        "memory_search",
        "memory_recall",
        "memory_ask",
        "memory_get",
        "memory_explain",  # PLAT-AUDITABLE-MEMORY-1 — FREE by design (positioning wedge)
        "memory_audit_verify",  # PLAT-AUDIT-VERIFY-MCP-1 — registered free; the Enterprise gate stays in the service (402 -> words)
        "memory_export",
        "memory_import",
        "memory_migrate",
        "memory_auto",  # DIST-AGENT-HOOKS-1
        "memory_feedback",  # SELF-IMPROVE-* feedback surface
        "get_working_context",  # CORE-MEMORY-DYNAMICS-1 M1a
        "read_around",  # CORE-RECALL-CENTERED-1 Phase 2
        "memory_recall_pack",  # CORE-RECALL-BUDGET-1 — budgeted context assembly, FREE by design
        "memory_policy_bundle",  # GOV-STRATUM-SEAM-1 P1 — required before a runner plans
        # DEV-ONBOARD-FU-MCP-DECISION-TOOLS-FREE-1 — the decision suite is FREE
        # (tests/test_decision_tools_free_tier.py pins each name).
        "decision_create",
        "decision_get",
        "decision_effects",
        "decision_list",
        "decision_search",
        "decision_supersede",
        "decision_retract",
        "decision_restore",  # DECISION-RESTORE-ONE-ACTION-1
        "decision_reinforce",
        "decision_contradict",
        "decision_provenance",
        "decision_history",  # STUDIO-DECISION-VIEW-1 U5
        "decision_sites",  # STUDIO-DECISION-VIEW-1 U5
        "decision_find_conflicts",
        "decision_create_pending",
        "decision_resolve_requirement",
        "decision_try_activate",
        "decision_link_evidence",  # SM-EVIDENCE-TYPE-1
        "evidence_record",  # SM-EVIDENCE-TYPE-1
    ]
)


class TestToolRegistration:
    def test_free_tier_tool_count(self):
        """FREE tier registers exactly 47 tools (DECISION-RESTORE-ONE-ACTION-1 added decision_restore; WS-POLICY-10 added create_workspace; 18 + the 15 decision-suite tools; MCP-SWITCH-WORKSPACE-1 added switch_workspace; SM-EVIDENCE-TYPE-1 added decision_link_evidence + evidence_record)."""
        env = _clean_env()
        data = _run_snippet(env)
        assert data["count"] == 47, (
            f"Expected 47 FREE tools, got {data['count']}: {data['names']}"
        )
        assert data["names"] == FREE_TOOLS

    def test_pro_tier_tool_count(self):
        """PRO tier registers exactly 77 remote tools (-memory_checkpoint_save/_get unless switched on, CONTINUITY-EXIT-2; -10 BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1: anchors, plans and the failure journal have no remote implementation; +decision_restore DECISION-RESTORE-ONE-ACTION-1; +create_workspace WS-POLICY-10; +transcript_search/_status, DIST-CC-INGEST-1 Phase 4; +2 SM-EVIDENCE-TYPE-1; +4 SM-PATTERN-CRUD-1: pattern_create/update/retire/seed)."""
        env = _clean_env(SMARTMEMORY_API_KEY="sk_test_key_123")
        data = _run_snippet(env)
        assert data["count"] == 77, (
            f"Expected 77 remote PRO tools, got {data['count']}: {data['names']}"
        )
        assert {"code_blame", "code_read_transcript", "peer_chat"}.isdisjoint(
            data["names"]
        )
        assert "memory_save_document" in data["names"]
        assert "memory_supersede" in data["names"]
        # Verify FREE tools are a subset of PRO tools
        for tool in FREE_TOOLS:
            assert tool in data["names"], f"FREE tool {tool!r} missing from PRO tier"

    def test_pro_plus_tier_tool_count(self):
        """PRO_PLUS tier registers exactly 103 remote tools (-memory_checkpoint_save/_get unless switched on, CONTINUITY-EXIT-2; -21 BUG-MCP-REMOTE-UNIMPLEMENTED-SILENT-1: the 10 PRO ones, evolution, clustering and insight tools; +decision_restore DECISION-RESTORE-ONE-ACTION-1; +create_workspace WS-POLICY-10; +transcript_search/_status, DIST-CC-INGEST-1 Phase 4; +2 SM-EVIDENCE-TYPE-1; +4 SM-PATTERN-CRUD-1: pattern_create/update/retire/seed; +4 OUTREACH-MARIUS-HITL-SURFACE-1: review_queue_list/settle, supersession_policy_get/set; +2 part 7: review_approval_get/set)."""
        env = _clean_env(
            SMARTMEMORY_API_KEY="sk_test_key_123", SMARTMEMORY_MCP_FULL_TOOLS="true"
        )
        data = _run_snippet(env)
        assert data["count"] == 103, (
            f"Expected 103 remote PRO_PLUS tools, got {data['count']}: {data['names']}"
        )
        assert {
            "review_queue_list",
            "review_queue_settle",
            "supersession_policy_get",
            "supersession_policy_set",
            "review_approval_get",
            "review_approval_set",
        } <= set(data["names"])
        assert {"code_blame", "code_read_transcript", "peer_chat"}.isdisjoint(
            data["names"]
        )
        assert "memory_save_document" in data["names"]
        assert "memory_supersede" in data["names"]
        # Verify FREE tools are a subset of PRO_PLUS tools
        for tool in FREE_TOOLS:
            assert tool in data["names"], (
                f"FREE tool {tool!r} missing from PRO_PLUS tier"
            )
