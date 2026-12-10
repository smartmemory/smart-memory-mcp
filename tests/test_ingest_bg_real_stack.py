"""INGEST-BG-MCP-1: the hosted MCP save tools against the real service app on real FalkorDB, Redis and MongoDB.

Frozen notes (ops ``units/INGEST-HOSTED-BACKGROUND-DEFAULT-1/real-use-notes.md``) S1-3 to S1-6: MCP save, save, save,
then a fresh chat that recalls. The tools are the real ``memory_save`` and ``memory_search``; the backend is the real
``RemoteBackend``; its HTTP goes in process to the service's real routes (``POST /memory/ingest``, ``/memory/add``,
``GET /memory/status/{run_id}``). Only the model provider is replaced (``create_llm_extractor``, as the service's own
``test_ingest_bg_service.py`` does): the suite never calls a live model. The model reader is the service's real
``scripts/run_background_worker.py`` drain loop on the real extract stream, with its real heartbeat.

This file needs a service checkout (``memory_service``, ``service_common``, the root ``conftest.py`` fixtures
``base_client`` and ``auth_client``), so it is run copied into the service checkout's ``tests/integration/api/``; in this
repo's own run it skips. Run (throwaway containers on registered test ports, never the shared stores' ports, see tests/_falkor.py SHARED_PORTS)::

    SMARTMEMORY_CORE_CHECKOUT=<core worktree> FALKORDB_PORT=<p1> REDIS_PORT=<p2> CACHE_REDIS_PORT=<p2> \
    MONGODB_PORT=<p4> SMARTMEMORY_EXTRACT_QUEUE_REDIS=pipeline PIPELINE_REDIS_HOST=127.0.0.1 \
    PIPELINE_REDIS_PORT=<p3> PIPELINE_REDIS_DB=2 pytest tests/integration/api/test_ingest_bg_real_stack.py
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

pytest.importorskip("memory_service")
pytest.importorskip("service_common.testing")

# The fixtures below (``cleanup_falkordb_graphs``, ``retrieval_registry_cleanup``, ``auth_client``) live in the service
# checkout's root conftest, so an importable ``memory_service`` is not enough: a gate venv that has it on the path but
# runs this repo's tests errored at setup (LAND-BATCH-2026-12-09-E). Run only when copied into a service checkout.
# Per-test skip (a mark), not a module skip: the skip is evaluated before fixture lookup and reports each test's own id.
IN_SERVICE_CHECKOUT = any(
    (p / "memory_service").is_dir() and (p / "conftest.py").is_file()
    for p in Path(__file__).resolve().parents
)

from memory_service.api import save_receipts  # noqa: E402
from smartmemory_mcp.backends.remote import RemoteBackend  # noqa: E402
from smartmemory_mcp.tools import common  # noqa: E402

pytestmark = [
    pytest.mark.skipif(
        not IN_SERVICE_CHECKOUT,
        reason="needs the service checkout's root conftest: copy into smart-memory-service/tests/integration/api/",
    ),
    pytest.mark.integration,
    pytest.mark.usefixtures("cleanup_falkordb_graphs", "retrieval_registry_cleanup"),
]

#: The stand-in model's delay on every call, so a test can see whether the model read is on the request path.
MODEL_DELAY_S = 1.0

# The three Script 1 notes (``units/DEMO-SCRIPT-1/demo-scripts.md``, beats 3 to 5), as the demo sends them.
S1_3 = "Our billing service runs on Postgres 16 in us-east-1, and month-end invoicing runs on the 1st at 02:00 UTC."
S1_4 = "I write TypeScript in strict mode and use pnpm, never npm."
S1_5 = (
    "We decided to move the billing jobs from cron to a BullMQ queue, because two cron jobs overlapped at month end "
    "and double-charged customers. We rejected Temporal because it is too heavy for two jobs."
)


# ── Helpers ──────────────────────────────────────────────────────────────────────────────────────────────────────


def _entity(name: str):
    from smartmemory.models.memory_item import MemoryItem

    sha = hashlib.sha256(f"{name.lower()}|concept".encode()).hexdigest()[:16]
    return MemoryItem(
        content=name,
        item_id=sha,
        memory_type="concept",
        metadata={"name": name, "entity_type": "concept", "confidence": 0.9},
    )


class _Provider:
    """The model provider stand-in: ``reads`` records each text, each call takes ``delay_s``."""

    def __init__(self, names: list[str], *, delay_s: float = 0.0):
        self.reads: list[str] = []
        self.names = names
        self.delay_s = delay_s

    def extract(self, text, **_kw):
        self.reads.append(text)
        if self.delay_s:
            time.sleep(self.delay_s)
        return {"entities": [_entity(n) for n in self.names], "relations": []}

    extract_cached = extract


@contextmanager
def _model(names, **kw):
    provider = _Provider(list(names), **kw)
    with patch("smartmemory.pipeline.stages.llm_extract.create_llm_extractor", return_value=provider):
        yield provider


def _load_worker():
    root = Path(save_receipts.__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("ingest_bg_mcp_worker", root / "scripts/run_background_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _clear_readers() -> None:
    from smartmemory.observability.events import extract_queue_redis_client
    from smartmemory.pipeline.transport.consumer_registry import ConsumerRegistry

    registry = ConsumerRegistry(extract_queue_redis_client())
    for name in registry.live_consumers(save_receipts.EXTRACT_READER_STAGE):
        registry.deregister(save_receipts.EXTRACT_READER_STAGE, name)
    save_receipts.reset_reader_check()


def _tag() -> str:
    return uuid4().hex[:8]


class Chat:
    """One chat session: its own ``RemoteBackend`` (a fresh one per chat), whose HTTP goes to the real service app.

    ``sent`` records every request body the backend put on the wire, so a test can say what the tool did and did not
    send. ``call`` runs a real tool by name through the real MCP tool functions.
    """

    def __init__(self, mcp, auth_client, monkeypatch):
        self.mcp = mcp
        self.sent: list[tuple[str, str, dict]] = []
        self._client, self._headers = auth_client._client, auth_client._headers
        self.backend = RemoteBackend(api_url="http://svc.test", api_key="[masked:keyed]", team_id="ws-test")
        self.backend._session["_bootstrapped"] = True
        self._monkeypatch = monkeypatch

    def _transport(self, method, url, *, headers=None, timeout=None, **kwargs):
        path = str(url).removeprefix("http://svc.test")
        self.sent.append((method.upper(), path, dict(kwargs.get("json") or {})))
        return self._client.request(method, path, headers=dict(self._headers), **kwargs)

    def call(self, tool: str, **args):
        self._monkeypatch.setattr(httpx, "request", self._transport)
        self._monkeypatch.setattr(common, "_backend", self.backend)
        return asyncio.run(self.mcp.call_tool(tool, args))


# ── Fixtures ─────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def worker():
    return _load_worker()


@pytest.fixture
def reader(worker, monkeypatch):
    """A live model reader: its heartbeat is registered, ``drain()`` runs the real drain loop until the queue is empty."""
    from smartmemory.observability.events import RedisStreamQueue

    if save_receipts.HOSTED_SAVE_DEFAULT != save_receipts.BACKGROUND:
        pytest.skip("the run's SMARTMEMORY_HOSTED_SAVE_DEFAULT is not background")
    monkeypatch.setenv("SMARTMEMORY_EXTRACT_RETRY_BACKOFF_S", "0")
    _clear_readers()
    queue = RedisStreamQueue.for_extract(group="extract-workers", consumer=f"extract-mcp-{_tag()}")
    queue.ensure_group()
    heartbeat = worker._ReaderHeartbeat(queue.consumer)
    assert heartbeat.beat() is True
    heartbeat.start()
    save_receipts.reset_reader_check()

    def drain(max_rounds: int = 20) -> int:
        rounds = 0
        while rounds < max_rounds and worker._process_extract_messages(queue):
            rounds += 1
        return rounds

    try:
        yield drain
    finally:
        heartbeat.stop()
        save_receipts.reset_reader_check()


@pytest.fixture
def no_reader():
    _clear_readers()
    yield
    save_receipts.reset_reader_check()


@pytest.fixture
def mcp():
    from fastmcp import FastMCP

    from smartmemory_mcp.tools import memory_tools, save_tools

    server = FastMCP("ingest-bg-mcp-real-stack")
    save_tools.register_free(server)
    memory_tools.register_free(server)
    return server


@pytest.fixture
def chat(mcp, auth_client, monkeypatch):
    """Open a chat session; each call to the factory is a fresh session with a fresh backend."""
    return lambda: Chat(mcp, auth_client, monkeypatch)


def _saved(result) -> dict:
    data = result.structured_content
    assert data["status"] in ("saved", "queued"), data
    assert data["item_id"], data
    return data


# ── S1-3 to S1-6: save three notes, then a fresh chat recalls ────────────────────────────────────────────────────


def test_s1_3_to_s1_6_save_then_fresh_chat_recall(chat, reader):
    """S1-3 to S1-5: each save returns an item id, stored, with no model read on the call; S1-6: a fresh chat recalls."""
    first = chat()
    names = [f"Billing Service {_tag()}", f"BullMQ {_tag()}"]
    with _model(names, delay_s=MODEL_DELAY_S) as model:
        # The inline baseline for the same kind of note: wait=extracted runs the whole pipeline in the request.
        started = time.perf_counter()
        held = first.call("memory_save", content=f"{S1_3} Baseline {_tag()}.", wait="extracted")
        inline_s = time.perf_counter() - started
        assert _saved(held)["receipt"]["processing_stage"] == "extracted"
        assert model.reads, "control: the extracted save read the model in the request"
        model.reads.clear()

        results, times = [], []
        for text in (S1_3, S1_4, S1_5):
            started = time.perf_counter()
            results.append(first.call("memory_save", content=text))
            times.append(time.perf_counter() - started)
        assert model.reads == [], "a default save called the model on the request path"

        # Right answer: an item id, stored, in no more time than the inline baseline (and here, well under it).
        for result, elapsed in zip(results, times):
            data = _saved(result)
            assert data["receipt"]["processing_stage"] == "stored", data["receipt"]
            assert data["receipt"]["status_url"].startswith("/memory/status/")
            assert elapsed <= inline_s, f"stored save {elapsed:.2f}s vs inline {inline_s:.2f}s"
            text = result.content[0].text
            # The tool text says what came back and when the rest arrives.
            assert "saved and searchable now" in text and "a few seconds later" in text, text
        print(f"S1-3..5 timing: stored {[round(t, 2) for t in times]}s, inline {inline_s:.2f}s")

        # S1-6: a fresh chat (new backend, nothing carried over) recalls before the model reader has run.
        fresh = chat()
        found = fresh.call("memory_search", query="billing runs Postgres us-east-1 invoicing", top_k=10, catalog_mode=False)
        found_text = " ".join(block.text for block in found.content)
        for fact in ("Postgres 16", "us-east-1", "1st at 02:00 UTC"):
            assert fact in found_text, f"{fact!r} missing from the fresh chat's recall: {found_text[:400]}"
        decided = fresh.call("memory_search", query="what did we decide about the billing jobs", top_k=10, catalog_mode=False)
        decided_text = " ".join(block.text for block in decided.content)
        for fact in ("BullMQ", "double-charged", "Temporal"):
            assert fact in decided_text, f"{fact!r} missing from the fresh chat's recall: {decided_text[:400]}"

        # The reader then finishes every run: status answers extracted for each receipt, never 404.
        assert reader() >= 1
        for result in results:
            status_url = result.structured_content["receipt"]["status_url"]
            done = fresh._client.get(status_url, headers=dict(fresh._headers))
            assert done.status_code == 200, done.text
            assert done.json()["processing_stage"] == "extracted", done.json()


def test_default_save_sends_no_wait_and_wait_is_passed_through(chat, reader):
    """No per-caller pinning (G6/G10): a save with no ``wait`` sends none. A given ``wait`` reaches the service (G11)."""
    session = chat()
    with _model(["X"]) as model:
        plain = session.call("memory_save", content=f"A plain note {_tag()}.")
        assert "wait" not in session.sent[-1][2]
        assert _saved(plain)["receipt"]["processing_stage"] == "stored" and model.reads == []

        stored = session.call("memory_save", content=f"A stored note {_tag()}.", wait="stored")
        assert session.sent[-1][2]["wait"] == "stored"
        assert _saved(stored)["receipt"]["processing_stage"] == "stored"

        held = session.call("memory_save", content=f"An extracted note {_tag()}.", wait="extracted")
        assert session.sent[-1][2]["wait"] == "extracted"
        data = _saved(held)
        assert data["receipt"]["processing_stage"] == "extracted" and data["receipt"]["terminal"] is True
        assert model.reads, "wait=extracted held the call until the model had read the note"
        # A finished save says nothing about facts arriving later.
        assert "arrive a few seconds later" not in held.content[0].text
        reader()


def test_pending_save_takes_wait_stored_and_refuses_extracted(chat, reader):
    """The raw ``pending`` type goes to ``/memory/add``: ``wait=stored`` is sent; ``wait=extracted`` is refused (G98)."""
    from fastmcp.exceptions import ToolError

    session = chat()
    stored = session.call("memory_save", content=f"A pending note {_tag()}.", memory_type="pending", wait="stored")
    assert session.sent[-1][1].startswith("/memory/add") and session.sent[-1][2]["wait"] == "stored"
    assert stored.structured_content["item_id"]
    sent_before = len(session.sent)
    with pytest.raises(ToolError, match="never extracted"):
        session.call("memory_save", content="Raw.", memory_type="pending", wait="extracted")
    assert len(session.sent) == sent_before, "a refused save sent nothing"


def test_no_reader_the_save_still_completes_inline(chat, no_reader, caplog):
    """B10 through the tool: with no model reader running the save runs inline, so the tool never says 'later'."""
    session = chat()
    with _model(["Y"]) as model:
        result = session.call("memory_save", content=f"A note with no reader {_tag()}.")
    data = _saved(result)
    assert data["receipt"]["processing_stage"] == "extracted" and model.reads
    assert "arrive a few seconds later" not in result.content[0].text
