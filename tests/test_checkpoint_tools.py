"""CONTINUITY-MCP-1: the checkpoint tools over the frozen cases of CORE-PLAN-NEXT-LOOP-1 (expected.md E1, E2, E4, E10, E11).

The local half runs the real LocalBackend over a Lite store. The remote half runs RemoteBackend against the real service
app (sibling smart-memory-service checkout, throwaway Mongo, Redis and FalkorDB); it is skipped, saying why, when
either is missing. Made-up people and notes only.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("smartmemory.checkpoints", reason="needs a smartmemory-core with checkpoints")

from fastmcp import Client, FastMCP  # noqa: E402
from smartmemory.checkpoints import CheckpointManager  # noqa: E402
from smartmemory.tools.factory import create_lite_memory  # noqa: E402

from smartmemory_mcp.backends.local import LocalBackend  # noqa: E402
from smartmemory_mcp.backends.remote import RemoteBackend  # noqa: E402
from smartmemory_mcp.tools import checkpoint_tools, common, memory_tools  # noqa: E402

N1_TEXT = "The March data has 41 duplicate rows from the old importer"
E1_PROGRESS = "Export query done and tested. CSV writer written for header and body, quoting of commas not done."
E1_NEXT = "Finish comma quoting in the CSV writer"
E4_PROGRESS = "CSV writer done. Export run failed on 41 duplicate rows."
E4_BLOCKER = "Duplicates must be removed or kept, Dana has to decide"
E4_NEXT = "Ask Dana whether the 41 duplicate March rows are dropped or kept"
NONE_JSON = {"state": "none", "checkpoint": None}


@pytest.fixture(autouse=True)
def _checkpoints_on(monkeypatch):
    monkeypatch.setenv("SMARTMEMORY_CHECKPOINTS", "on")  # off unless set (CONTINUITY-EXIT-2)


def server(monkeypatch, backend) -> FastMCP:
    monkeypatch.setattr(common, "_backend", backend)
    mcp = FastMCP("test_checkpoint_tools")
    checkpoint_tools.register(mcp)
    memory_tools.register_free(mcp)
    return mcp


def call(mcp, tool, args=None):
    async def go():
        async with Client(mcp) as client:
            result = await client.call_tool(tool, args or {})
            return result.data if result.data is not None else result.content[0].text

    return asyncio.run(go())


def raw(mcp, tool, args=None):
    """(is_error, text): the MCP error flag as a client sees it, with no exception raised."""

    async def go():
        async with Client(mcp) as client:
            result = await client.call_tool(tool, args or {}, raise_on_error=False)
            return result.is_error, result.content[0].text

    return asyncio.run(go())


def invoice_plan(backend) -> tuple[str, list[str]]:
    """The notes' plan: four chained tasks, T1 complete, T2 in progress."""
    created = backend.plan_create(
        "Ship the invoice export",
        [
            {"content": "Write the export query"},
            {"content": "Add the CSV writer", "depends_on": [0]},
            {"content": "Run the export on the March data", "depends_on": [1]},
            {"content": "Send the file to Dana in finance", "depends_on": [2]},
        ],
    )
    plan_id, tasks = created["plan_id"], created["task_ids"]
    backend.plan_update_task(plan_id, tasks[0], "complete")
    backend.plan_update_task(plan_id, tasks[1], "in_progress")
    return plan_id, tasks


def save_e1(mcp, plan_id, tasks, note_id) -> dict:
    return json.loads(
        call(
            mcp,
            "memory_checkpoint_save",
            {
                "progress": E1_PROGRESS,
                "next_action": {"text": E1_NEXT, "action_kind": "task", "task_id": tasks[1]},
                "sources": [{"ref_type": "item", "ref": note_id, "field": "progress"}],
                "plan_id": plan_id,
            },
        )
    )


def check_e1(saved, plan_id):
    assert re.fullmatch(r"ckpt_[0-9a-f]{12}", saved["checkpoint_id"])
    assert saved["kind"] == "stored"
    assert saved["thread"] == plan_id
    assert saved["visibility"] == "workspace"
    assert saved["supersedes"] is None
    assert saved["next_action"]["ready"] is True
    assert saved["next_action"]["ready_reason"] == "dependencies_complete"
    assert saved["origin"] == "agent:checkpoint"
    lines = saved["rendered"].splitlines()
    assert lines[0] == "## Where the work stands"
    for start in ("Progress:", "Blocker: none", f"Next: {E1_NEXT}", "Sources:"):
        assert any(line.startswith(start) for line in lines), (start, lines)


# -- Local backend, Lite store ----------------------------------------------------------------------------------


@pytest.fixture
def mem(tmp_path):
    memory = create_lite_memory(data_dir=str(tmp_path), spawn_worker=False)
    try:
        yield memory
    finally:
        memory.close()


@pytest.fixture
def local(monkeypatch, mem):
    backend = LocalBackend()
    backend._mem = mem
    return server(monkeypatch, backend), backend


@pytest.fixture
def stopped(local):
    """E1 done: the plan, note N1 and the saved checkpoint."""
    mcp, backend = local
    plan_id, tasks = invoice_plan(backend)
    note_id = backend.add(N1_TEXT)
    assert isinstance(note_id, str)
    return mcp, plan_id, tasks, note_id, save_e1(mcp, plan_id, tasks, note_id)


def test_e1_save_stores_one_checkpoint(stopped, mem):
    _, plan_id, _, _, saved = stopped
    check_e1(saved, plan_id)
    rows = CheckpointManager(mem).history(thread=plan_id)["checkpoints"]
    assert [row["checkpoint_id"] for row in rows] == [saved["checkpoint_id"]]


def test_e2_get_with_no_arguments_returns_the_checkpoint(stopped):
    mcp, _, _, note_id, saved = stopped
    latest = json.loads(call(mcp, "memory_checkpoint_get"))
    assert latest["state"] == "found"
    found = latest["checkpoint"]
    assert found["checkpoint_id"] == saved["checkpoint_id"]
    assert isinstance(found["next_action"], dict)
    assert [(s["ref"], s["label"]) for s in found["sources"]] == [(note_id, N1_TEXT)]
    assert found["progress_counts"] == {"complete": 1, "total": 4}


@pytest.mark.parametrize("preset", ["wakeup", "resume"])
def test_e2_recall_pack_carries_the_rendered_card(stopped, preset):
    mcp, _, _, _, saved = stopped
    pack = call(mcp, "memory_recall_pack", {"budget_tokens": 4000, "preset": preset})
    assert "error" not in pack, pack["error"]
    assert saved["rendered"] in pack["block"]


def test_e4_blocked_stop_supersedes_and_leaves_history_alone(stopped, mem):
    mcp, plan_id, _, note_id, first = stopped
    before = CheckpointManager(mem).get(first["checkpoint_id"])
    saved = json.loads(
        call(
            mcp,
            "memory_checkpoint_save",
            {
                "progress": E4_PROGRESS,
                "blocker": {"text": E4_BLOCKER, "waiting_on": "owner"},
                "next_action": {"text": E4_NEXT, "action_kind": "ask"},
                "sources": [{"ref_type": "item", "ref": note_id, "field": "blocker"}],
                "plan_id": plan_id,
            },
        )
    )
    assert saved["supersedes"] == first["checkpoint_id"]
    assert saved["next_action"]["ready"] is True
    assert saved["next_action"]["ready_reason"] == "no_task"
    assert f"Blocker: {E4_BLOCKER} (waiting on owner)" in saved["rendered"].splitlines()
    latest = json.loads(call(mcp, "memory_checkpoint_get"))
    assert latest["checkpoint"]["checkpoint_id"] == saved["checkpoint_id"]
    rows = CheckpointManager(mem).history(thread=plan_id)["checkpoints"]
    assert [row["checkpoint_id"] for row in rows] == [saved["checkpoint_id"], first["checkpoint_id"]]
    after = CheckpointManager(mem).get(first["checkpoint_id"])
    for name in ("progress", "next_action", "sources"):
        assert after[name] == before[name]


def test_a_refused_save_names_the_code_and_stores_nothing(local, mem):
    mcp, backend = local
    plan_id, tasks = invoice_plan(backend)
    is_error, answer = raw(
        mcp,
        "memory_checkpoint_save",
        {
            "progress": "x",
            "next_action": {"text": "Send the file to Dana", "action_kind": "task", "task_id": tasks[3]},
            "plan_id": plan_id,
        },
    )
    assert is_error is True
    assert answer.startswith("Checkpoint not saved (next_action_not_ready)")
    detail = json.loads(answer.split("\n", 1)[1])["detail"]
    assert sorted(detail["unmet_dependencies"]) == sorted(tasks[1:3])
    assert CheckpointManager(mem).history(thread=plan_id)["checkpoints"] == []


def test_a_refused_read_is_an_error_and_nothing_saved_yet_is_not(local, monkeypatch):
    mcp, _ = local
    is_error, answer = raw(mcp, "memory_checkpoint_get")
    assert is_error is False
    assert answer.startswith("No checkpoint.\n")

    monkeypatch.setenv("SMARTMEMORY_CHECKPOINTS", "off")
    is_error, answer = raw(mcp, "memory_checkpoint_get")
    assert is_error is True
    assert answer.startswith("Checkpoint not read (checkpoints_off)")
    assert json.loads(answer.split("\n", 1)[1])["detail"]["code"] == "checkpoints_off"


# -- Selectors and receipts, no store needed ---------------------------------------------------------------------

ASK = {"text": "Ask Dana", "action_kind": "ask"}


class Recording:
    """A backend that records checkpoint calls and answers every one with ``reply``."""

    def __init__(self, reply=None):
        self.reply = reply
        self.calls = []

    def checkpoint_save(self, **kwargs):
        self.calls.append(("save", kwargs))
        return self.reply

    def checkpoint_latest(self, **kwargs):
        self.calls.append(("latest", kwargs))
        return NONE_JSON


@pytest.mark.parametrize("field", ["thread", "plan_id"])
@pytest.mark.parametrize(
    "tool, args, what",
    [
        ("memory_checkpoint_save", {"progress": "CSV done", "next_action": ASK}, "Checkpoint not saved"),
        ("memory_checkpoint_get", {}, "Checkpoint not read"),
    ],
)
def test_an_empty_thread_or_plan_id_is_refused_before_the_backend(monkeypatch, tool, args, what, field):
    backend = Recording()
    is_error, answer = raw(server(monkeypatch, backend), tool, {**args, field: ""})
    assert is_error is True
    assert answer.startswith(f"{what} (checkpoint_invalid)")
    detail = json.loads(answer.split("\n", 1)[1])["detail"]
    assert (detail["code"], detail["field"]) == ("checkpoint_invalid", field)
    assert backend.calls == []


def test_leaving_the_selectors_out_still_reaches_the_backend(monkeypatch):
    backend = Recording()
    is_error, _ = raw(server(monkeypatch, backend), "memory_checkpoint_get")
    assert is_error is False
    assert backend.calls == [("latest", {"thread": None, "plan_id": None})]


@pytest.mark.parametrize(
    "reply",
    [
        None,
        {},
        {"kind": "stored", "checkpoint_id": None},
        {"kind": "derived", "checkpoint_id": "ckpt_0123456789ab"},
        {"kind": "stored", "checkpoint_id": "not-an-id"},
        "ok",
    ],
)
def test_a_save_without_a_stored_receipt_is_not_reported_as_saved(monkeypatch, reply):
    mcp = server(monkeypatch, Recording(reply))
    is_error, answer = raw(mcp, "memory_checkpoint_save", {"progress": "CSV done", "next_action": ASK})
    assert is_error is True
    assert "not confirmed" in answer
    assert "look at the thread before saving again" in answer
    assert "CSV done" not in answer and "Ask Dana" not in answer


@pytest.mark.parametrize("status, body", [(200, b"{}"), (204, b""), (200, b"[]")])
def test_remote_save_answered_without_a_receipt_is_not_confirmed(monkeypatch, status, body):
    def answer_with(method, url, **kwargs):
        return httpx.Response(status, content=body, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", answer_with)
    backend = RemoteBackend(api_url="http://127.0.0.1:1", api_key="test-token", team_id="ws-test")
    monkeypatch.setattr(backend, "_bootstrap_from_api_key", lambda: None)
    is_error, answer = raw(
        server(monkeypatch, backend), "memory_checkpoint_save", {"progress": "CSV done", "next_action": ASK}
    )
    assert is_error is True
    assert "not confirmed" in answer and "look at the thread before saving again" in answer


def test_e10_derived_from_the_plan_stores_nothing_and_can_be_switched_off(local, mem, monkeypatch):
    mcp, backend = local
    created = backend.plan_create(
        "Rotate the backup keys",
        [{"content": "Create the new backup key"}, {"content": "Retire the old key", "depends_on": [0]}],
    )
    plan_id, tasks = created["plan_id"], created["task_ids"]

    latest = json.loads(call(mcp, "memory_checkpoint_get", {"plan_id": plan_id}))

    assert latest["state"] == "derived"
    derived = latest["checkpoint"]
    assert derived["checkpoint_id"] is None
    assert derived["kind"] == "derived"
    assert derived["origin"] == "derived:plan"
    assert derived["progress_counts"] == {"complete": 0, "total": 2}
    next_action = derived["next_action"]
    assert (next_action["text"], next_action["action_kind"], next_action["task_id"], next_action["ready"]) == (
        "Create the new backup key",
        "task",
        tasks[0],
        True,
    )
    assert derived["rendered"].splitlines()[0] == f"Derived from plan {plan_id}, no saved checkpoint."
    assert CheckpointManager(mem).history(thread=plan_id)["checkpoints"] == []

    monkeypatch.setenv("SMARTMEMORY_CHECKPOINT_DERIVE_FROM_PLAN", "off")
    off = call(mcp, "memory_checkpoint_get", {"plan_id": plan_id})
    assert off.startswith("No checkpoint.\n")
    assert json.loads(off.split("\n", 1)[1]) == NONE_JSON


@pytest.mark.parametrize("preset", ["wakeup", "resume"])
def test_e11_no_checkpoint_is_an_explicit_none(local, preset):
    mcp, _ = local
    answer = call(mcp, "memory_checkpoint_get")
    assert answer.startswith("No checkpoint.\n")
    assert json.loads(answer.split("\n", 1)[1]) == NONE_JSON

    pack = call(mcp, "memory_recall_pack", {"budget_tokens": 4000, "preset": preset})
    assert "error" not in pack, pack["error"]
    assert "Where the work stands" not in pack["block"]


# -- Remote backend against the service app -----------------------------------------------------------------------

SERVICE_DIR = Path(__file__).resolve().parents[1].parent / "smart-memory-service"
if not SERVICE_DIR.is_dir():  # a .worktrees/<branch> checkout sits two levels deeper
    SERVICE_DIR = Path(__file__).resolve().parents[3] / "smart-memory-service"
#: Users are provisioned inside the service process, the only one that holds its test config, database name and secret.
REMOTE_USERS = 3  # one per remote test
SERVE = (
    "import json, sys, tests.conftest\n"
    "from service import app, startup_handler\n"
    "startup_handler()\n"
    "from fastapi.testclient import TestClient\n"
    "from service_common.testing import signup_user\n"
    "client = TestClient(app)\n"
    "users = [signup_user(client) for _ in range(int(sys.argv[3]))]\n"
    "with open(sys.argv[2], 'w') as handle:\n"
    "    json.dump(users, handle)\n"
    "import uvicorn\n"
    "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')\n"
)


def _listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    """(base URL, fresh users) of the real service app on a free port."""
    if not (SERVICE_DIR / "service.py").is_file():
        pytest.skip(f"no smart-memory-service checkout at {SERVICE_DIR}")
    mongo = os.environ.get("MONGODB_PORT")
    if not mongo or mongo == "9013" or not _listening(os.environ.get("MONGODB_HOST", "localhost"), int(mongo)):
        pytest.skip("no throwaway MongoDB named by MONGODB_PORT")
    port = _free_port()
    scratch = tmp_path_factory.mktemp("service")
    log_path, users_path = scratch / "service.log", scratch / "users.json"
    env = dict(os.environ, SMARTMEMORY_CHECKPOINTS="on")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(SERVICE_DIR), env.get("PYTHONPATH")]))
    with log_path.open("w") as log_file:
        process = subprocess.Popen(
            [sys.executable, "-c", SERVE, str(port), str(users_path), str(REMOTE_USERS)], cwd=SERVICE_DIR, env=env, stdout=log_file, stderr=log_file
        )
        try:
            deadline = time.monotonic() + 180
            while not _listening("127.0.0.1", port):
                if process.poll() is not None or time.monotonic() > deadline:
                    pytest.fail(f"service did not start:\n{log_path.read_text()[-4000:]}")
                time.sleep(0.5)
            yield f"http://127.0.0.1:{port}", json.loads(users_path.read_text())
        finally:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.fixture
def remote(monkeypatch, service):
    """RemoteBackend with a fresh user's own token, so each test has an empty workspace."""
    url, users = service
    user = users.pop()
    backend = RemoteBackend(api_url=url, api_key=user["access_token"], team_id=user["workspace_id"])
    return server(monkeypatch, backend), backend


def remote_invoice_plan(backend) -> tuple[str, list[str]]:
    """The same plan through the service's plan routes; the remote backend has no plan writes of its own."""
    created = backend._request(
        "POST",
        "/memory/plans/create",
        json={
            "title": "Ship the invoice export",
            "tasks": [
                {"content": "Write the export query"},
                {"content": "Add the CSV writer", "depends_on": [0]},
                {"content": "Run the export on the March data", "depends_on": [1]},
                {"content": "Send the file to Dana in finance", "depends_on": [2]},
            ],
        },
    )
    assert "error" not in created, created
    plan_id, tasks = created["plan_id"], created["task_ids"]
    for task_id, status in ((tasks[0], "complete"), (tasks[1], "in_progress")):
        updated = backend._request("PATCH", f"/memory/plans/{plan_id}/task", json={"task_id": task_id, "status": status})
        assert "error" not in (updated or {}), updated
    return plan_id, tasks


def test_remote_e1_save_and_read_back(remote):
    mcp, backend = remote
    plan_id, tasks = remote_invoice_plan(backend)
    note_id = backend.add(N1_TEXT)
    assert isinstance(note_id, str)

    saved = save_e1(mcp, plan_id, tasks, note_id)

    check_e1(saved, plan_id)
    latest = json.loads(call(mcp, "memory_checkpoint_get"))
    assert latest["state"] == "found"
    assert latest["checkpoint"]["checkpoint_id"] == saved["checkpoint_id"]
    assert [s["label"] for s in latest["checkpoint"]["sources"]] == [N1_TEXT]


def test_remote_refusal_keeps_the_contract_code(remote):
    mcp, backend = remote
    plan_id, tasks = remote_invoice_plan(backend)
    is_error, answer = raw(
        mcp,
        "memory_checkpoint_save",
        {
            "progress": "x",
            "next_action": {"text": "Send the file to Dana", "action_kind": "task", "task_id": tasks[3]},
            "plan_id": plan_id,
        },
    )
    assert is_error is True
    assert answer.startswith("Checkpoint not saved (next_action_not_ready)")
    assert sorted(json.loads(answer.split("\n", 1)[1])["detail"]["unmet_dependencies"]) == sorted(tasks[1:3])


def test_remote_e11_no_checkpoint_is_an_explicit_none(remote):
    mcp, _ = remote
    answer = call(mcp, "memory_checkpoint_get")
    assert answer.startswith("No checkpoint.\n")
    assert json.loads(answer.split("\n", 1)[1]) == NONE_JSON
