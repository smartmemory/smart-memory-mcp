"""BUG-MCP-SAVE-EXISTING-DOC-STATUS-1: re-saving an already ingested document reads as already stored.

Notes N1-N3 (units/BUG-MCP-SAVE-EXISTING-DOC-STATUS-1/real-use-notes.md) on the local backend over a real Lite store."""

from __future__ import annotations

import pytest

pytest.importorskip("smartmemory.tools.factory")

from smartmemory_mcp.tools import save_tools  # noqa: E402
from smartmemory_mcp.tools.save_tools import _document_result  # noqa: E402
from smartmemory_mcp.backends.local import SaveReturn  # noqa: E402

NOTHING_STORED = "stored nothing"


class _FakeMCP:
    def __init__(self):
        self.tools: dict = {}

    def tool(self, *args, **kwargs):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


@pytest.fixture
def save_document(tmp_path, monkeypatch):
    from smartmemory.pipeline.config import PipelineConfig
    from smartmemory.tools.factory import create_lite_memory

    from smartmemory_mcp.backends.local import LocalBackend

    for name in ("OPENAI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(name, "")
    sm = create_lite_memory(
        data_dir=str(tmp_path / "store"),
        pipeline_profile=PipelineConfig.lite(llm_enabled=False),
        spawn_worker=False,
    )
    backend = LocalBackend()
    backend._mem = sm
    monkeypatch.setattr(save_tools, "get_backend", lambda: backend, raising=False)
    mcp = _FakeMCP()
    save_tools.register_pro(mcp)
    try:
        yield mcp.tools["memory_save_document"]
    finally:
        sm.close()


def _doc(tmp_path, text, name="doc.md"):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_n1_second_save_of_the_same_document_says_already_stored(save_document, tmp_path):
    source = _doc(tmp_path, "# Notes\n\nThe quarterly review moved to Thursday.\n\nBring the budget sheet.\n")
    first = save_document(source)
    assert first.structured_content["status"] == "saved"
    second = save_document(source)
    text = second.content[0].text
    assert NOTHING_STORED not in text
    assert second.structured_content["status"] == "saved"
    assert second.structured_content["document_status"] == "existing"
    assert second.structured_content["document_id"] == first.structured_content["document_id"]
    assert "status: existing" in text


def test_n2_first_save_still_reports_its_chunks(save_document, tmp_path):
    result = save_document(_doc(tmp_path, "# Plan\n\nShip the release on Friday.\n"))
    assert result.structured_content["status"] == "saved"
    assert result.structured_content["chunk_ids"]
    assert "chunks: 0" not in result.content[0].text


@pytest.mark.parametrize("status", ["ok", "ingested", None])
def test_n3_zero_chunks_for_another_reason_still_says_so(status):
    result = _document_result(SaveReturn({"document_id": "d1", "chunk_ids": [], "status": status}))
    assert result.structured_content["status"] == "failed"
    assert NOTHING_STORED in result.content[0].text


@pytest.mark.parametrize("status", ["existing", "duplicate", "unchanged", "exists"])
def test_every_dedup_status_reads_as_saved(status):
    result = _document_result(SaveReturn({"document_id": "d1", "chunk_ids": [], "status": status}))
    assert result.structured_content["status"] == "saved"
    assert NOTHING_STORED not in result.content[0].text
