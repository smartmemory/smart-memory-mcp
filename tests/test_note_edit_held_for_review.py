"""WS-NOTE-EDIT-REVIEW-SDK-1: memory_update says when an edit waits for review, never "Updated" for a held one."""

import httpx
import pytest

from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.tools import memory_tools

HELD = {"status": "held_for_review", "review_id": "rev-1", "item_id": "note-1"}
SENT = "Sent for review: note-1 (review rev-1); the note is unchanged until a person approves it"


class _Registrar:
    def __init__(self):
        self.functions = {}

    def tool(self, **kwargs):
        def capture(function):
            self.functions[function.__name__] = function
            return function

        return capture


class _Mem:
    def __init__(self, answer):
        self.answer = answer
        self.edits = []
        self.direct_writes = []

    def get(self, item_id):
        return {"metadata": {}}

    def edit_item(self, item_id, props, write_mode=None):
        self.edits.append((item_id, props, write_mode))
        return self.answer

    def update_properties(self, item_id, props, write_mode=None):
        self.direct_writes.append(item_id)


def _local(answer):
    backend = object.__new__(LocalBackend)
    backend._mem = _Mem(answer)
    return backend


def _tool_answer(monkeypatch, backend):
    registrar = _Registrar()
    memory_tools.register_pro(registrar)
    monkeypatch.setattr(memory_tools, "get_backend", lambda: backend)
    monkeypatch.setattr(memory_tools, "target_workspace", lambda backend: "ws-1")
    return registrar.functions["memory_update"]("note-1", content="opens at 9")


def test_local_held_edit_returns_the_held_dictionary():
    backend = _local(dict(HELD))
    assert backend.update("note-1", content="opens at 9") == HELD
    assert backend._mem.edits == [("note-1", {"content": "opens at 9"}, None)]
    assert backend._mem.direct_writes == []  # goes through edit_item, never update_properties


def test_local_applied_edit_still_says_updated():
    backend = _local({"item_id": "note-1"})
    assert backend.update("note-1", content="opens at 8") == "Updated: note-1"
    assert _local(None).update("note-1", content="x") == "Updated: note-1"


class _OldMem:
    """A core with no ``edit_item``."""

    def __init__(self):
        self.direct_writes = []

    def get(self, item_id):
        return {"metadata": {}}

    def update_properties(self, item_id, props, write_mode=None):
        self.direct_writes.append(item_id)


def test_local_older_core_without_edit_item_warns_and_writes(caplog):
    backend = object.__new__(LocalBackend)
    backend._mem = _OldMem()
    with caplog.at_level("WARNING"):
        assert backend.update("note-1", content="x") == "Updated: note-1"
    assert backend._mem.direct_writes == ["note-1"]
    assert any("no edit_item" in r.getMessage() for r in caplog.records)


def _remote(monkeypatch, status, body):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body)))
    monkeypatch.setattr(
        "smartmemory_mcp.backends.remote.httpx.request",
        lambda method, url, **kw: client.request(method, url, **{k: v for k, v in kw.items() if k != "timeout"}),
    )
    backend = RemoteBackend(api_url="https://api.test", api_key="k", team_id="ws-1")
    backend._session["_bootstrapped"] = True
    return backend


def test_remote_202_returns_the_held_dictionary(monkeypatch):
    backend = _remote(monkeypatch, 202, {**HELD, "user_id": "u1"})
    assert backend.update("note-1", content="opens at 9") == {**HELD, "user_id": "u1"}


def test_remote_200_is_unchanged(monkeypatch):
    backend = _remote(monkeypatch, 200, {"item_id": "note-1", "user_id": "u1"})
    assert backend.update("note-1", content="opens at 8") == {"item_id": "note-1", "user_id": "u1"}


def test_remote_503_is_an_error_never_updated(monkeypatch):
    body = {"error_code": "review_setting_unavailable", "setting": "review.note_edits", "message": "m"}
    backend = _remote(monkeypatch, 503, body)
    result = backend.update("note-1", content="x")
    assert isinstance(result, dict) and "503" in result["error"]


def test_memory_update_tool_words_a_local_held_edit(monkeypatch):
    out = _tool_answer(monkeypatch, _local(dict(HELD)))
    assert out == f"{SENT}\nWorkspace: ws-1"


def test_memory_update_tool_words_a_remote_held_edit(monkeypatch):
    out = _tool_answer(monkeypatch, _remote(monkeypatch, 202, {**HELD, "user_id": "u1"}))
    assert out == f"{SENT}\nWorkspace: ws-1"
