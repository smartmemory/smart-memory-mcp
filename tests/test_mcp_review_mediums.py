"""BUG-MCP-REVIEW-MEDIUMS-1: the MEDIUMs of the whole-code review (M1-M4) and the pre-land review's M1, L1, L2."""

import asyncio
import gzip
import io
import tarfile
from pathlib import Path

import httpx
import pytest
from smartmemory.pipeline.config import PipelineConfig
from smartmemory.tools.factory import create_lite_memory
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from smartmemory_mcp.backends import atomic, remote
from smartmemory_mcp.backends.local import LocalBackend
from smartmemory_mcp.hosted.ratelimit import HostedRateLimit
from smartmemory_mcp.tools import dev_tools, portability_tools, save_tools

from ._hosted_fixtures import hosted_config


def _backend():
    backend = remote.RemoteBackend(api_url="https://api.test", api_key="k", team_id="w")
    backend._session["_bootstrapped"] = True
    return backend


def test_m1_a_failed_export_keeps_the_previous_backup(tmp_path, monkeypatch):
    class Body(httpx.SyncByteStream):
        def __iter__(self):
            yield b"partial"
            raise httpx.ReadError("dropped")

    def answer(status):
        def stream(method, url, **kwargs):
            client = httpx.Client(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(status, stream=Body())
                )
            )
            return client.stream(method, url)

        return stream

    backup = tmp_path / "backup.tar.gz"
    for status, error in ((200, httpx.ReadError), (401, Exception)):
        backup.write_bytes(b"old backup")
        monkeypatch.setattr(remote.httpx, "stream", answer(status))
        with pytest.raises(error):
            portability_tools._export_okf(_backend(), backup)
        assert backup.read_bytes() == b"old backup"
        assert list(tmp_path.iterdir()) == [backup]

    # The local archive writer is the same class: it must not truncate before it has a whole archive.
    bundle = tmp_path / "bundle"
    bundle.mkdir()

    def broken_add(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(portability_tools.tarfile.TarFile, "add", broken_add)
    with pytest.raises(OSError):
        portability_tools._archive_bundle(bundle, backup)
    assert backup.read_bytes() == b"old backup"
    assert sorted(tmp_path.iterdir()) == [backup, bundle]


def test_m2_one_caller_cannot_use_up_the_shared_registration_budget():
    async def ok(request):
        return PlainTextResponse("ok")

    now = [1000.0]
    app = Starlette(routes=[Route("/register", ok, methods=["POST"])])
    app.add_middleware(
        HostedRateLimit, config=hosted_config(trust_proxy=True), clock=lambda: now[0]
    )

    async def run():
        transport = httpx.ASGITransport(app=app, client=("10.0.0.1", 1))
        async with httpx.AsyncClient(
            transport=transport, base_url="https://mcp.test"
        ) as client:
            admitted = 0
            for index in range(300):
                if index % 10 == 0:
                    now[0] += 61 if index < 100 else 0
                # The caller varies what it sends; the proxy appends the real peer last.
                sent = {"X-Forwarded-For": f"198.51.100.{index % 250}, 203.0.113.7"}
                admitted += (
                    await client.post("/register", headers=sent)
                ).status_code == 200
            other = await client.post(
                "/register", headers={"X-Forwarded-For": "203.0.113.8"}
            )
            return admitted, other.status_code

    admitted, other = asyncio.run(run())
    assert admitted <= 30  # the per-caller hourly budget
    assert other == 200


def test_m3_a_lost_write_reply_is_unknown_not_failed(monkeypatch):
    def lost(method, url, **kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(remote.httpx, "request", lost)
    backend = _backend()
    writes = [
        lambda: backend.ingest_with_receipt("note"),
        lambda: backend.supersede("id1", "new", "why"),
        lambda: backend.ingest_conversation_sync([{"role": "user", "content": "x"}]),
        lambda: backend.ingest_document("https://example.com/a"),
        lambda: backend.decision_create_pending("d", []),
    ]
    for write in writes:
        with pytest.raises(remote.WriteOutcomeUnknown, match="before retrying"):
            write()
    # A gateway timeout is the same: the request reached the service.
    monkeypatch.setattr(
        remote.httpx,
        "request",
        lambda m, u, **k: httpx.Response(504, request=httpx.Request(m, u)),
    )
    with pytest.raises(remote.WriteOutcomeUnknown):
        backend.ingest("note")
    # Reads keep their error result: nothing could have been stored.
    monkeypatch.setattr(remote.httpx, "request", lost)
    assert "error" in backend.request("POST", "/memory/recall/pack", json={})
    assert "error" in backend.request("GET", "/memory/list")


def test_m4_dev_tools_report_errors_and_keep_metadata(monkeypatch):
    class MCP:
        tools: dict = {}

        def tool(self, **kwargs):
            return lambda fn: self.tools.setdefault(fn.__name__, fn)

    dev_tools.register(MCP())
    sent = []
    reply = {"error": "API error 422: boom", "status_code": 422}

    class Backend:
        def ingest(self, content, memory_type, **kwargs):
            sent.append(kwargs.get("metadata") or {})
            return reply

    monkeypatch.setattr(dev_tools, "get_backend", lambda: Backend())

    def session():
        return MCP.tools["dev_save_session"](
            summary="s", next_steps=["ship it"], tags=["t"]
        )

    def friction():
        return MCP.tools["dev_log_friction"](description="d", category="tool_failure")

    for out in (session(), friction()):
        assert "NOT saved" in out and "boom" in out
    assert sent[0]["next_steps"] == ["ship it"] and sent[0]["tags"] == [
        "t",
        "dev-session",
    ]
    assert sent[0]["recorded_at"] and sent[1]["category"] == "tool_failure"

    reply = {"status": "ok"}
    assert "not confirmed" in session()
    reply = {"item_id": "abc"}
    assert session().startswith("Session saved: abc")


def _tar_gz(*names):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name in names:
            info = tarfile.TarInfo(f"smartmemory-okf/{name}")
            info.size = 4
            archive.addfile(info, io.BytesIO(b"page"))
    return buffer.getvalue()


_EMPTY_STORE = _tar_gz("index.md", "log.md", "_ontology/notes.md")
_ONE_PAGE = _tar_gz("index.md", "item.md")


def _export_tool(monkeypatch, backend):
    tools = {}

    class MCP:
        def tool(self, **kwargs):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    portability_tools.register(MCP())
    monkeypatch.setattr(portability_tools, "get_backend", lambda: backend)
    return tools["memory_export"]


def _serve(monkeypatch, body):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=body))
    )
    monkeypatch.setattr(remote.httpx, "stream", client.stream)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>login</html>",
        gzip.compress(b""),
        _ONE_PAGE[: len(_ONE_PAGE) // 2],
        gzip.compress(gzip.decompress(_ONE_PAGE)[:2048]),
        _tar_gz("item.md"),
    ],
    ids=["empty", "html", "empty-gzip", "truncated", "no-tar-end", "no-index"],
)
def test_m1_unusable_download_keeps_the_old_archive(monkeypatch, tmp_path, body):
    backup = tmp_path / "backup.tar.gz"
    backup.write_bytes(b"old backup")
    _serve(monkeypatch, body)
    with pytest.raises((tarfile.TarError, ValueError)):
        _export_tool(monkeypatch, _backend())(path=str(backup))
    assert backup.read_bytes() == b"old backup"
    assert list(tmp_path.iterdir()) == [backup]


def test_m1_empty_remote_store_keeps_the_old_archive_and_says_so(monkeypatch, tmp_path):
    backup = tmp_path / "backup.tar.gz"
    backup.write_bytes(b"old backup")
    export = _export_tool(monkeypatch, _backend())
    _serve(monkeypatch, _EMPTY_STORE)
    reply = export(path=str(backup))
    assert backup.read_bytes() == b"old backup"
    assert "No memories to export" in reply and "kept unchanged" in reply
    # A good export still replaces it, and leaves nothing else behind.
    _serve(monkeypatch, _ONE_PAGE)
    assert export(path=str(backup)).startswith("Exported 1 memories")
    assert backup.read_bytes() == _ONE_PAGE
    assert list(tmp_path.iterdir()) == [backup]


def test_m1_download_never_writes_over_an_existing_file(monkeypatch, tmp_path):
    backup = tmp_path / "backup.tar.gz"
    backup.write_bytes(b"old backup")
    _serve(monkeypatch, b"")
    with pytest.raises(FileExistsError):
        _backend().export_okf(str(backup))
    assert backup.read_bytes() == b"old backup"


@pytest.mark.parametrize("kind", ["archive", "directory"])
def test_m1_empty_lite_store_keeps_the_old_export(monkeypatch, tmp_path, kind):
    """Real Lite stores: export one memory, then export an empty store to the same path."""
    monkeypatch.setenv("SMARTMEMORY_CONFIG_DIR", str(tmp_path / "config"))
    out = tmp_path / "out"
    target = out / ("backup.tar.gz" if kind == "archive" else "backup")

    def content():
        files = [target] if target.is_file() else sorted(target.rglob("*"))
        return {str(f): f.read_bytes() for f in files if f.is_file()}

    def export(name, *notes):
        memory = create_lite_memory(
            data_dir=str(tmp_path / name),
            pipeline_profile=PipelineConfig.lite_hermetic(llm_enabled=False),
            spawn_worker=False,
        )
        try:
            backend = LocalBackend()
            backend._mem = memory
            for note in notes:
                backend.add(note)
            return _export_tool(monkeypatch, backend)(path=str(target))
        finally:
            memory.close()

    assert export("full", "The launch is on Friday.").startswith("Exported 1 ")
    first = content()
    assert first
    reply = export("empty")
    assert content() == first
    assert "No memories to export" in reply and "kept unchanged" in reply
    assert export("fuller", "One note.", "Another note.").startswith("Exported 2 ")
    assert content() != first
    assert list(out.iterdir()) == [target]


def test_m1_failed_directory_swap_restores_the_old_bundle(monkeypatch, tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "item.md").write_text("old")
    real = Path.rename

    def rename(self, target):
        if ".sm-partial-" in str(self):
            raise OSError("busy")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="busy"), atomic.replacing(bundle) as partial:
        partial.mkdir()
        (partial / "item.md").write_text("new")
    assert (bundle / "item.md").read_text() == "old"
    assert list(tmp_path.iterdir()) == [bundle]


def _broken_gzip(request):
    return httpx.Response(
        200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"not gzip")
    )


def _close_error(request):
    raise httpx.CloseError("closed")


@pytest.mark.parametrize("answer", [_broken_gzip, _close_error])
def test_l1_an_unreadable_write_reply_is_unknown(monkeypatch, answer):
    client = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(remote.httpx, "request", client.request)
    with pytest.raises(remote.WriteOutcomeUnknown):
        _backend().ingest("note")
    assert "error" in _backend().request("GET", "/memory/list")


@pytest.mark.parametrize(
    "status, unclear",
    [(500, True), (503, True), (524, True), (400, False), (422, False)],
)
def test_l2_a_5xx_never_claims_the_save_did_not_happen(monkeypatch, status, unclear):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, text="boom"))
    )
    monkeypatch.setattr(remote.httpx, "request", client.request)
    backend = _backend()
    _, problem = dev_tools._saved_id(backend.ingest("note"), "Session")
    turns = [{"role": "user", "content": "x"}]
    results = [
        save_tools._item_result(backend.ingest_with_receipt("note"), noun="Memory"),
        save_tools._conversation_result(
            backend.ingest_conversation_with_receipt(turns), None
        ),
    ]
    assert ("NOT saved" in problem) is not unclear
    assert ("may have been saved" in problem) is unclear
    for result in results:
        text = result.content[0].text
        assert ("save failed" in text) is not unclear
        assert ("may have been saved" in text) is unclear
        expected = "unconfirmed" if unclear else "failed"
        assert result.structured_content["status"] == expected
        assert str(status) in text
