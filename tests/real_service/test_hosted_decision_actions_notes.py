"""MCP-HOSTED-DECISION-TOOLS-REST-1: the frozen notes against the HOSTED connector's tool code and the real service.

Real service app (``service.app`` after its real startup) served over HTTP by uvicorn on a reserved test port, real
auth, throwaway FalkorDB, Redis and Mongo, the workspace settings on a throwaway SQLite spine (``settings_spine``, no
setting stated: the write-mode and ``restore.replacement`` defaults). Three people: Priya (signs up, owns the
workspace), Tom (a second user moved into Priya's tenant and workspace as a plain member) and Sam (another tenant).
The hosted connector's own registry (``register_module_tools`` + ``apply_allowlist``) supplies the tools; each call runs
with a ``HostedIdentity`` bound the way ``HostedIdentityMiddleware`` binds it, so ``get_backend()`` is the per-call
``HostedRemoteBackend``.

The story runs once per module (the notes build on each other: D1 is retracted, restored, contradicted, reinforced);
each note is one test that reports its own outcome. Every tool call is written as one JSON file under
``DECISION_ACTIONS_EVIDENCE_DIR`` when set.

How to run: copy this file and ``_decision_actions_notes.py`` into a service checkout's ``tests/security/`` and run there
(``scripts/run_security_tier.sh`` with this repo and smart-memory-client on PYTHONPATH and
``DECISION_ACTIONS_API_PORT`` set to a reserved test port). In this repo's own run it skips (no ``service``).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("service")
pytest.importorskip("service_common.testing")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("cleanup_module_falkordb_graphs", "settings_spine"),
]

_spec = importlib.util.spec_from_file_location(
    "_decision_actions_notes", Path(__file__).with_name("_decision_actions_notes.py")
)
notes = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = notes  # dataclasses read the module of the class being built
_spec.loader.exec_module(notes)

# --- 1. The served app and the hosted registry -------------------------------------------------------------------


@pytest.fixture(scope="module")
def api_url(real_app):
    import uvicorn

    port = int(os.environ["DECISION_ACTIONS_API_PORT"])
    assert port not in (9010, 9012, 9013, 9444) and 19000 <= port <= 19999, port
    server = uvicorn.Server(
        uvicorn.Config(
            real_app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture(scope="module")
def hosted_tools():
    """The hosted registry, filtered by the hosted allowlist, as the hosted server builds it."""
    from fastmcp import FastMCP

    from smartmemory_mcp.hosted.identity import set_hosted_mode
    from smartmemory_mcp.hosted.tools import apply_allowlist, register_module_tools

    mcp = FastMCP("hosted-decision-actions")
    captured = register_module_tools(mcp)
    apply_allowlist(mcp)
    advertised = {tool.name for tool in asyncio.run(mcp.list_tools())}
    set_hosted_mode(True)
    try:
        yield (
            {name: captured[name].function for name in advertised if name in captured},
            advertised,
        )
    finally:
        set_hosted_mode(False)


# --- 2. One connector session per person -------------------------------------------------------------------------


class Recorder:
    """Every call, its answer and its wall time, written one JSON file per call when an evidence dir is set."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.note = "setup"
        out = os.environ.get("DECISION_ACTIONS_EVIDENCE_DIR")
        self.dir = Path(out) if out else None
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)

    def add(self, row: dict) -> None:
        row = {"n": len(self.calls) + 1, "note": self.note, **row}
        self.calls.append(row)
        if self.dir:
            name = f"{row['n']:03d}-{row['note']}-{row['who']}-{row['tool']}.json"
            (self.dir / name).write_text(json.dumps(row, indent=2, default=str))


def _flat(result) -> tuple[str, object]:
    if isinstance(result, str):
        return result, None
    parts = [getattr(block, "text", "") for block in (result.content or [])]
    return "\n".join(p for p in parts if p), result.structured_content


def _session(tools: dict, api: str, who: str, person: dict, recorder: Recorder) -> dict:
    """Each call runs with this person's identity bound, exactly as the hosted middleware binds it."""
    from smartmemory_mcp.hosted.exchange import ExchangeCache
    from smartmemory_mcp.hosted.identity import (
        HostedIdentity,
        VerifiedIdentity,
        build_hosted_backend,
        current_identity,
    )

    wid = person["workspace_id"]
    verified = VerifiedIdentity(
        kind="oauth",
        subject=person["user_id"],
        sm_access_token=person["access_token"],
        sm_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        user_id=person["user_id"],
        tenant_id=person["tenant_id"],
        email=person.get("email") or "",
        default_team_id=wid,
        active_workspace_id=wid,
        fingerprint=f"notes-{person['user_id']}",
    )
    cache = ExchangeCache()

    def bind(name, fn):
        def call(**kwargs):
            backend = build_hosted_backend(verified, wid, api_url=api, cache=cache)
            token = current_identity.set(
                HostedIdentity(verified=verified, team_id=wid, backend=backend)
            )
            started = time.perf_counter()
            try:
                out, structured = _flat(fn(**kwargs))
            finally:
                current_identity.reset(token)
            ms = round((time.perf_counter() - started) * 1000, 1)
            recorder.add(
                {
                    "who": who,
                    "tool": name,
                    "args": kwargs,
                    "text": out,
                    "structured": structured,
                    "ms": ms,
                }
            )
            return out, structured

        return call

    return {name: bind(name, fn) for name, fn in tools.items()}


def _bridge_token(client, user_id: str) -> str:
    """The access token the real Clerk OAuth exchange route mints for this user, as the hosted connector holds it
    (claim ``auth_source: clerk_oauth``, a ``connector`` principal). Only the Clerk side is stood in; the route, the
    mint and the token are real (same stand-in as the service's ``tests/security/test_approver_final_notes.py``)."""
    from types import SimpleNamespace

    def resolve_user(_identity, auth_service):
        user = auth_service.repo.get_user_by_id(user_id)
        return user, auth_service.repo.get_tenant_by_id(user.tenant_id)

    identity = SimpleNamespace(
        external_subject=f"clerk:user_notes_{user_id}", org_id=None
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "memory_service.api.routes.auth.get_clerk_sso_service",
            lambda: SimpleNamespace(
                verify_oauth_token=lambda _token: SimpleNamespace(
                    identity=identity, expires_at=None
                ),
                resolve_user=resolve_user,
            ),
        )
        client.cookies.clear()
        resp = client.post(
            "/auth/clerk/oauth-exchange", json={"token": f"oauth-notes-{user_id}"}
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["user_id"] == user_id
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def people(base_client):
    """(Priya, Tom, Sam), each holding a connector token: Tom is moved into Priya's tenant and workspace as a member."""
    from service_common.testing import cleanup_test_tenants, signup_user

    from tests.security.test_decision_as_of_tenant_isolation import _move_into_workspace

    priya, tom, sam = (signup_user(base_client) for _ in range(3))
    try:
        _move_into_workspace(tom, priya)
        pw = priya.get("workspace_id") or priya["team_id"]
        people = [
            {**priya, "workspace_id": pw},
            {**tom, "tenant_id": priya["tenant_id"], "workspace_id": pw},
            {**sam, "workspace_id": sam.get("workspace_id") or sam["team_id"]},
        ]
        yield [
            {**p, "access_token": _bridge_token(base_client, p["user_id"])}
            for p in people
        ]
    finally:
        cleanup_test_tenants([priya["tenant_id"], tom["tenant_id"], sam["tenant_id"]])


# --- 3. The story: setup, then each note once, in order ----------------------------------------------------------


@pytest.fixture(scope="module")
def story(hosted_tools, api_url, people):
    tools, _ = hosted_tools
    rec = Recorder()
    priya, tom, sam = people
    s = notes.Story(
        priya=_session(tools, api_url, "priya", priya, rec),
        tom=_session(tools, api_url, "tom", tom, rec),
        sam=_session(tools, api_url, "sam", sam, rec),
        priya_label=f"connector:{priya['user_id']}",
        tom_label=tom["user_id"],
    )
    outcomes: dict[str, tuple[str, str]] = {}
    notes.setup(s)
    for note in notes.NOTES:
        rec.note = note.__name__
        try:
            note(s)
            outcomes[note.__name__] = ("pass", "")
        except notes.InvalidNote as invalid:
            outcomes[note.__name__] = ("invalid", str(invalid))
        except (
            Exception
        ) as error:  # one note's failure is reported on its own test; the story goes on
            outcomes[note.__name__] = (
                "fail",
                f"{type(error).__name__}: {error}"[:4000],
            )
    rec.note = "propose"
    s.observed["propose_one_call"] = _propose_one_call(s)
    if rec.dir:
        summary = {
            "outcomes": outcomes,
            "ids": s.ids,
            "observed": s.observed,
            "calls": len(rec.calls),
        }
        (rec.dir / "000-summary.json").write_text(
            json.dumps(summary, indent=2, default=str)
        )
    return outcomes


def _propose_one_call(s) -> dict:
    """One connector retract in a workspace that holds writes for review (propose): what it answers and what changed."""
    from service_common.workspaces import settings

    rid = notes.one(
        r"Decision created: (\S+)",
        notes.text(s.priya, "decision_create", content="Propose-mode probe rule."),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            settings, "runtime_supersession", lambda tenant_id, workspace_id: "propose"
        )
        answer = notes.text(
            s.priya, "decision_retract", decision_id=rid, reason="propose-mode probe"
        )
    return {"answer": answer, "state_after": notes.state_of(s.priya, rid)}


# --- 4. One test per frozen note ---------------------------------------------------------------------------------


def test_the_decision_actions_are_advertised_on_the_hosted_connector(hosted_tools):
    _, advertised = hosted_tools
    wanted = {
        "decision_retract", "decision_restore", "decision_find_conflicts", "decision_link_evidence",
        "evidence_record", "decision_create_pending", "decision_resolve_requirement", "decision_try_activate",
    }  # fmt: skip
    assert wanted <= advertised, wanted - advertised
    assert not set(notes.HELD) & advertised, (
        set(notes.HELD) & advertised
    )  # real-use-notes-2.md


@pytest.mark.parametrize("note", [n.__name__ for n in notes.NOTES])
def test_frozen_note_on_the_hosted_connector(story, note):
    outcome, why = story[note]
    if outcome == "invalid":
        pytest.skip(f"INVALID {why}")
    assert outcome == "pass", why
