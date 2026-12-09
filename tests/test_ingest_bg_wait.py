"""INGEST-BG-MCP-1: what ``memory_save`` sends and says about ``wait`` (G11), without a service.

One explicit row table per surface (no stacked ``parametrize``):

* ``WIRE_ROWS``  the request body the real ``RemoteBackend`` puts on the wire, for each save route and each ``wait``.
* ``TOOL_ROWS``  what the tool hands the backend and refuses before touching it (G98, local mode, ``data``).
* ``TEXT_ROWS``  what the tool text says for a receipt at each stage.

The real-stack proof (a save, then a fresh chat that recalls) is ``test_ingest_bg_real_stack.py``.
"""

import pytest
from fastmcp.exceptions import ToolError

from smartmemory_mcp.backends.local import SaveReturn
from smartmemory_mcp.backends.remote import RemoteBackend, save_wait
from smartmemory_mcp.tools import save_tools


class FakeMCP:
    def __init__(self):
        self.fns = {}

    def tool(self, **_kwargs):
        def deco(fn):
            self.fns[fn.__name__] = fn
            return fn

        return deco


def _receipt(stage: str, *, terminal: bool, outcome=None, state="running") -> dict:
    return {
        "schema_version": "1.2",
        "subject": {"kind": "item_save", "item_id": "mem_1"},
        "run_id": "run_1",
        "status_url": "/memory/status/run_1",
        "processing_stage": stage,
        "execution_state": state,
        "outcome": outcome,
        "terminal": terminal,
        "result_availability": "partial" if stage == "stored" else "complete",
    }


STORED = _receipt("stored", terminal=False)
EXTRACTED = _receipt("extracted", terminal=True, outcome="completed", state="completed")


class WireBackend(RemoteBackend):
    """A real ``RemoteBackend`` whose ``_request`` records the call and answers a preset receipt."""

    def __init__(self, answer: dict):
        super().__init__(api_url="http://svc.test", api_key="[masked:keyed]", team_id="ws")
        self.answer = answer
        self.requests: list[tuple[str, str, dict]] = []

    def _request(self, method, path, workspace_id=None, timeout=30, **kwargs):
        self.requests.append((method, path, kwargs.get("json")))
        return self.answer


# --- WIRE_ROWS ---------------------------------------------------------------------------------------------------
# (label, method name, kwargs, expected path, expected "wait" in the body: a value, or None for "key absent")
WIRE_ROWS = [
    ("add: no wait sends none", "add_with_receipt", {}, "/memory/add", None),
    ("add: stored", "add_with_receipt", {"wait": "stored"}, "/memory/add", "stored"),
    ("add: extracted", "add_with_receipt", {"wait": "extracted"}, "/memory/add", "extracted"),
    ("ingest: no wait sends none", "ingest_with_receipt", {}, "/memory/ingest", None),
    ("ingest: stored", "ingest_with_receipt", {"wait": "stored"}, "/memory/ingest", "stored"),
    ("ingest: extracted", "ingest_with_receipt", {"wait": "extracted"}, "/memory/ingest", "extracted"),
    ("ingest: wait None is no wait", "ingest_with_receipt", {"wait": None}, "/memory/ingest", None),
]


@pytest.mark.parametrize("label,method,kwargs,path,expected", WIRE_ROWS, ids=[r[0] for r in WIRE_ROWS])
def test_wire_rows(label, method, kwargs, path, expected):
    backend = WireBackend(STORED)
    saved = getattr(backend, method)("A note.", **kwargs)
    (_, sent_path, body), = backend.requests
    assert sent_path == path
    if expected is None:
        assert "wait" not in body, f"{label}: a caller that sent no wait must not be pinned"
    else:
        assert body["wait"] == expected
    assert saved.receipt["processing_stage"] == "stored"


def test_wait_outside_the_vocabulary_is_refused_before_any_request():
    backend = WireBackend(STORED)
    with pytest.raises(ValueError, match="stored.*extracted"):
        backend.ingest_with_receipt("A note.", wait="terminal")
    assert backend.requests == []
    assert save_wait({}) is None and save_wait({"wait": "stored"}) == "stored"


# --- TOOL_ROWS ---------------------------------------------------------------------------------------------------


class RecordingBackend:
    def __init__(self, supports: bool):
        self.calls: list[tuple[str, dict]] = []
        if supports:
            self.supports_save_wait = True

    def add_with_receipt(self, content, memory_type="semantic", **kwargs):
        self.calls.append(("add_with_receipt", kwargs))
        return SaveReturn("id-1")

    def ingest_with_receipt(self, content, memory_type="semantic", **kwargs):
        self.calls.append(("ingest_with_receipt", kwargs))
        return SaveReturn("id-1")

    def ingest_structured_with_receipt(self, data, schema):
        self.calls.append(("ingest_structured_with_receipt", {}))
        return SaveReturn("id-1")


def _memory_save(monkeypatch, backend):
    monkeypatch.setattr(save_tools, "get_backend", lambda: backend)
    monkeypatch.setattr(save_tools, "target_workspace", lambda _b: None)
    monkeypatch.setattr(save_tools, "name_workspace", lambda result, _w: result)
    mcp = FakeMCP()
    save_tools.register_free(mcp)
    return mcp.fns["memory_save"]


# (label, backend supports wait, tool kwargs, backend method, kwargs the backend got, refusal fragment or None)
TOOL_ROWS = [
    ("hosted, no wait: nothing sent", True, {}, "ingest_with_receipt", {}, None),
    ("hosted, stored", True, {"wait": "stored"}, "ingest_with_receipt", {"wait": "stored"}, None),
    ("hosted, extracted", True, {"wait": "extracted"}, "ingest_with_receipt", {"wait": "extracted"}, None),
    (
        "hosted, pending and stored",
        True,
        {"memory_type": "pending", "wait": "stored"},
        "add_with_receipt",
        {"wait": "stored"},
        None,
    ),
    ("hosted, pending and extracted is refused (G98)", True, {"memory_type": "pending", "wait": "extracted"}, None, None, "never extracted"),
    ("local, stored is what a local save already is", False, {"wait": "stored"}, "ingest_with_receipt", {}, None),
    ("local, extracted cannot be honoured", False, {"wait": "extracted"}, None, None, "hosted server only"),
    ("data takes no wait", True, {"data": {"a": 1}, "memory_type": "schema_x", "wait": "stored"}, None, None, "content saves"),
]


@pytest.mark.parametrize("label,supports,kwargs,method,got,refusal", TOOL_ROWS, ids=[r[0] for r in TOOL_ROWS])
def test_tool_rows(monkeypatch, label, supports, kwargs, method, got, refusal):
    backend = RecordingBackend(supports)
    save = _memory_save(monkeypatch, backend)
    args = {"content": "A note."}
    args.update(kwargs)
    if "data" in args:
        args.pop("content")
    if refusal:
        with pytest.raises(ToolError, match=refusal):
            save(**args)
        assert backend.calls == [], f"{label}: a refused save must not reach the backend"
        return
    save(**args)
    (name, sent), = backend.calls
    assert name == method
    sent = {k: v for k, v in sent.items() if k == "wait"}
    assert sent == got


# --- TEXT_ROWS ---------------------------------------------------------------------------------------------------
# (label, receipt, the tool text must say facts arrive later)
TEXT_ROWS = [
    ("stored receipt says so", STORED, True),
    ("extracted receipt does not", EXTRACTED, False),
    ("received (older service) does not", _receipt("received", terminal=False, state="queued"), False),
]


@pytest.mark.parametrize("label,receipt,later", TEXT_ROWS, ids=[r[0] for r in TEXT_ROWS])
def test_text_rows(label, receipt, later):
    result = save_tools._item_result(
        SaveReturn("mem_1", receipt, "mem_1 (Saved, processing)"), noun="Memory"
    )
    text = result.content[0].text
    assert ("a few seconds later" in text) is later, text
    assert ("saved and searchable now" in text) is later, text
    assert text.startswith("Memory: mem_1 (")


def test_tool_description_says_what_a_save_returns():
    """The tool's own description (what the model reads before it saves) names the stored answer and ``wait``."""
    mcp = FakeMCP()
    save_tools.register_free(mcp)
    doc = mcp.fns["memory_save"].__doc__
    assert "a few seconds after the save" in doc
    assert 'wait="extracted"' in doc and 'wait="stored"' in doc
