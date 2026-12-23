"""MCP-DECISION-CAPTURE-GAPS-1 on the HOSTED connector's tool code and the real service.

The harness of ``test_hosted_decisions_connector_notes.py`` (real service app over HTTP, two signed-up tenants,
throwaway stores, the hosted registry and allowlist), with each call made by a real MCP client. How to run: copy this
file and ``_decision_capture_notes.py`` into a service checkout's ``tests/security/``, with this repo on PYTHONPATH.
In this repo's own run it skips (no ``service``).
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

try:
    for _module in ("service", "service_common.testing"):
        importlib.import_module(_module)
    _NO_SERVICE = ""
except ModuleNotFoundError as exc:
    _NO_SERVICE = f"needs a service checkout: {exc}"

# Skipped test by test, not as one file, so a run without the service names every check it did not make.
pytestmark = [
    pytest.mark.skipif(bool(_NO_SERVICE), reason=_NO_SERVICE or "the service is here"),
    pytest.mark.integration,
    pytest.mark.usefixtures("cleanup_module_falkordb_graphs"),
]

_spec = importlib.util.spec_from_file_location(
    "_decision_capture_notes", Path(__file__).with_name("_decision_capture_notes.py")
)
notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notes)


def _port() -> int:
    """The reserved port when one is given, else the first free one of the test range (a box has none reserved)."""
    if os.environ.get("DECISIONS_CONNECTOR_API_PORT"):
        return int(os.environ["DECISIONS_CONNECTOR_API_PORT"])
    for port in range(19700, 19800):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise AssertionError("no free test port")


@pytest.fixture(scope="module")
def api_url(real_app):
    import uvicorn

    port = _port()
    assert 19000 <= port <= 19999, port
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
def hosted_server():
    from fastmcp import FastMCP

    from smartmemory_mcp.hosted.identity import set_hosted_mode
    from smartmemory_mcp.hosted.tools import apply_allowlist, register_module_tools

    server = FastMCP("hosted-capture")
    register_module_tools(server)
    apply_allowlist(server)
    set_hosted_mode(True)
    try:
        yield server
    finally:
        set_hosted_mode(False)


@pytest.fixture
def policy(monkeypatch):
    """The workspace's supersession policy (these throwaway backends have no settings store)."""
    from service_common.workspaces import settings

    state = {"value": "retire"}
    monkeypatch.setattr(
        settings, "runtime_supersession", lambda tenant_id, workspace_id: state["value"]
    )
    return state


@pytest.fixture(autouse=True)
def check(monkeypatch):
    """What the create door's conflict check finds. The check asks a model, and these runs have none, so its finding is
    stated here; reading the caller's choices, the replace, the hold and every store write are the service's own."""
    from memory_service.api import decision_create_check

    found = {"contradicts": [], "conflict_check": None}
    monkeypatch.setattr(decision_create_check, "run_check", lambda *a, **k: found)
    return found


def _arm(server, api: str, tenant: dict):
    """``call`` with this tenant's identity bound, exactly as the hosted middleware binds it, and ``stored``."""
    from smartmemory_client import SmartMemoryClient

    from smartmemory_mcp.hosted.exchange import ExchangeCache
    from smartmemory_mcp.hosted.identity import (
        HostedIdentity,
        VerifiedIdentity,
        build_hosted_backend,
        current_identity,
    )

    workspace = tenant.get("workspace_id") or tenant["team_id"]
    verified = VerifiedIdentity(
        kind="oauth",
        subject=tenant["user_id"],
        sm_access_token=tenant["access_token"],
        sm_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        user_id=tenant["user_id"],
        tenant_id=tenant["tenant_id"],
        email=tenant.get("email") or "owner@example.com",
        default_team_id=workspace,
        active_workspace_id=workspace,
        fingerprint=f"capture-{tenant['user_id']}",
    )
    cache = ExchangeCache()
    plain = notes.client_call(server)

    def call(name, **arguments):
        backend = build_hosted_backend(verified, workspace, api_url=api, cache=cache)
        token = current_identity.set(
            HostedIdentity(verified=verified, team_id=workspace, backend=backend)
        )
        try:
            return plain(name, **arguments)
        finally:
            current_identity.reset(token)

    sdk = SmartMemoryClient(
        base_url=api, token=tenant["access_token"], workspace_id=workspace
    )

    def stored(ident):
        record = sdk._request("GET", f"/memory/decisions/{ident}")
        return record.get("decision", record)

    return call, stored, verified.email, sdk


@pytest.fixture
def arms(hosted_server, api_url, test_tenant, second_tenant, policy):
    made = [
        _arm(hosted_server, api_url, tenant) for tenant in (test_tenant, second_tenant)
    ]
    try:
        yield made
    finally:
        for *_, sdk in made:
            sdk.close()


def _service_keeps_source() -> bool:
    """Whether this service takes ``source_type`` on a replacement and a pending decision (its part of this unit)."""
    from memory_service.api.routes.decisions import (
        CreatePendingDecisionRequest,
        SupersedeRequest,
    )

    return all(
        "source_type" in model.model_fields
        for model in (CreatePendingDecisionRequest, SupersedeRequest)
    )


def _needs_service_part() -> None:
    if not _service_keeps_source():
        pytest.skip(
            "this service drops who stated a replacement; test_an_older_service_is_told_as_it_is covers it"
        )


NEEDS_SERVICE_PART = {
    notes.the_correction_works,
    notes.a_stated_replacement_is_stated,
    notes.a_scheduled_replacement_is_stated,
    notes.a_stated_pending_decision,
}


@notes.each_note
def test_note(arms, note):
    if note in NEEDS_SERVICE_PART:
        _needs_service_part()
    call, stored, *_ = arms[0]
    note(call, stored)


def test_raw_create_result(arms):
    """What a client receives, printed for the report."""
    text, data = arms[0][0](
        "decision_create", content=notes.statement(), rationale=notes.WHY
    )
    print("RAW decision_create structured_content:", json.dumps(data, sort_keys=True))
    print("RAW decision_create text:", text)


def test_own_email_is_not_stored_as_a_stated_name(arms):  # N19
    call, stored, email, _ = arms[0]
    ident, text, data, _ = notes.created(
        call, stated_by="user", decided_by=email.upper(), recommended_by="Sam"
    )
    record = stored(ident)
    assert record["decided_by"] is None and record["recommended_by"] == "Sam"
    assert (
        "decided_by was not stored" in text
        and "decided_by was not stored" in data["message"]
    )
    ident, text, _, _ = notes.created(
        call, stated_by="user", decided_by="someone.else@example.org"
    )
    assert (
        stored(ident)["decided_by"] == "someone.else@example.org"
        and "not stored" not in text
    )
    said = notes.statement()
    text, data = call(
        "decision_supersede",
        decision_id=ident,
        new_content=said,
        reason="r",
        decided_by=email,
    )
    assert (
        stored(data["decision_id"])["decided_by"] is None
        and "decided_by was not stored" in text
    )


def test_an_older_service_is_told_as_it_is(arms, policy, caplog):  # N9
    """A service without its part of this unit stores a replacement as inferred: the reply must not claim otherwise."""
    if _service_keeps_source():
        pytest.skip("this service keeps who stated a replacement")
    call, stored, *_ = arms[0]
    claim = "Recorded as: stated by the user"
    for extra in (
        {},
        {"scope_go_lives": [{"scope": None, "valid_from": "2999-01-01T00:00:00Z"}]},
    ):
        old, *_ = notes.created(call)
        said = notes.statement()
        caplog.clear()
        text, data = call(
            "decision_supersede",
            decision_id=old,
            new_content=said,
            reason="r",
            stated_by="user",
            **extra,
        )
        record = stored(data["decision_id"])
        assert (
            record["source_type"],
            record["decision_type"],
            record["confidence"],
        ) == ("inferred", "choice", 0.9)
        assert (
            "not recorded as stated by the user" in text
            and claim not in text
            and said in text
        )
        assert (
            data["source_type"] == "inferred"
            and "answered with source inferred" in caplog.text
        )
    text, _ = call(
        "decision_create_pending",
        content=notes.statement(),
        stated_by="user",
        requirements=[{"description": "load test", "requirement_type": "evidence"}],
    )
    assert "not recorded as stated by the user" in text and claim not in text
    old, *_ = notes.created(call)
    policy["value"] = "propose"
    text, data = call(
        "decision_supersede",
        decision_id=old,
        new_content=notes.statement(),
        reason="r",
        stated_by="user",
    )
    assert data["status"] == "held_for_review" and data["source_type"] is None
    assert "did not confirm" in text and claim not in text


def test_held_replacement_keeps_who_said_it_through_approval(arms, policy):  # N6, N13
    _needs_service_part()
    call, stored, _, sdk = arms[0]
    ident, *_ = notes.created(call)
    policy["value"] = "propose"
    said = notes.statement()
    text, data = call(
        "decision_supersede",
        decision_id=ident,
        new_content=said,
        reason="r",
        stated_by="user",
    )
    assert data["status"] == "held_for_review" and data["decision_id"] is None
    assert data["review_id"] in text and said in text and data["content"] == said
    sdk._request(
        "POST",
        f"/memory/reasoning/reviews/{data['review_id']}/settle",
        json_body={"action": "keep_b", "reason": "ok"},
    )
    successor = stored(ident)["superseded_by"]
    assert stored(successor)["source_type"] == "explicit"


def test_conflict_choices_carry_statement_and_source(
    arms, policy, check
):  # N13: conflict, cancel, replace, held
    call, stored, *_ = arms[0]
    rule, _, _, rule_text = notes.created(call)
    check["contradicts"] = [
        {"id": rule, "content": rule_text, "kind": "replaces", "why": "same subject"}
    ]
    said = notes.statement()
    text, data = call("decision_create", content=said, stated_by="user")
    assert (
        data["recorded"] is False
        and data["decision_id"] is None
        and data["content"] == said
    )
    assert said in text and "conflict_choices" in data["message"]
    text, data = call(
        "decision_create",
        content=said,
        stated_by="user",
        conflict_choices={rule: "cancel"},
    )
    assert (
        data["status"] == "cancelled"
        and data["decision_id"] is None
        and data["content"] == said
        and said in text
    )
    policy["value"] = "propose"
    text, data = call(
        "decision_create",
        content=said,
        stated_by="user",
        conflict_choices={rule: "replace"},
    )
    assert (
        data["status"] == "held_for_review"
        and data["decision_id"] is None
        and data["content"] == said
        and said in text
    )
    policy["value"] = "retire"
    again = notes.statement()
    text, data = call(
        "decision_create",
        content=again,
        stated_by="user",
        conflict_choices={rule: "replace"},
    )
    assert data["decision_id"] in text and again in text and data["content"] == again
    assert stored(data["decision_id"])["source_type"] == "explicit"


def test_other_tenant_sees_nothing_new(arms):  # N17
    (call, *_), (other, *_) = arms
    ident, _, _, said = notes.created(
        call, stated_by="user", rationale=notes.WHY, rejected_alternatives=notes.OUT
    )
    for name, arguments in notes._reads(ident, said):
        text = other(name, **arguments)[0]
        assert (
            notes.WHY not in text
            and "DynamoDB" not in text
            and notes.STATED not in text
        ), (name, text)
