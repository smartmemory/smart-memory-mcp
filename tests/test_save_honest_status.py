"""BUG-MCP-SAVE-HONEST-STATUS-1: a hosted raw save skips the pipeline; a save that stored 0 chunks is `failed`."""

from smartmemory_mcp.backends.local import SaveReturn
from smartmemory_mcp.backends.remote import RemoteBackend
from smartmemory_mcp.tools import save_tools


class WireBackend(RemoteBackend):
    def __init__(self):
        super().__init__(
            api_url="http://svc.test", api_key="[masked:keyed]", team_id="ws"
        )
        self.requests: list[dict] = []

    def _request(self, method, path, workspace_id=None, timeout=30, **kwargs):
        self.requests.append(kwargs.get("json"))
        return {"item_id": "mem_1"}


def test_hosted_pending_save_sends_use_pipeline_false():
    backend = WireBackend()
    backend.add_with_receipt("Alice prefers tea.", memory_type="pending")
    assert backend.requests[0]["use_pipeline"] is False


def test_hosted_default_type_save_leaves_pipeline_to_the_service():
    backend = WireBackend()
    backend.add_with_receipt("Alice prefers tea.", memory_type="semantic")
    assert "use_pipeline" not in backend.requests[0]


def test_zero_chunk_conversation_is_failed_not_saved():
    value = {
        "conversation_id": "c1",
        "chunks_ingested": 0,
        "chunks_failed": 0,
        "chunk_results": [],
    }
    result = save_tools._conversation_result(SaveReturn(value), "c1")
    sc = result.structured_content
    assert sc["status"] == "failed"
    assert "0 chunks" in sc["error"]


def test_conversation_with_stored_chunks_still_saved():
    value = {
        "conversation_id": "c1",
        "chunks_ingested": 2,
        "chunks_failed": 0,
        "chunk_results": [],
    }
    assert (
        save_tools._conversation_result(SaveReturn(value), "c1").structured_content[
            "status"
        ]
        == "saved"
    )


def test_zero_chunk_document_is_failed_not_saved():
    result = save_tools._document_result(
        SaveReturn({"document_id": "d1", "chunk_ids": [], "status": "ok"})
    )
    sc = result.structured_content
    assert sc["status"] == "failed"
    assert "0 chunks" in sc["error"]


def test_duplicate_document_with_no_new_chunks_still_saved():
    result = save_tools._document_result(
        SaveReturn({"document_id": "d1", "status": "duplicate"})
    )
    assert result.structured_content["status"] == "saved"


def test_document_with_chunks_still_saved():
    result = save_tools._document_result(
        SaveReturn({"document_id": "d1", "chunk_ids": ["a"], "status": "ok"})
    )
    assert result.structured_content["status"] == "saved"


# One row per producer status of the document save (core: ingested | existing | resumed; older spellings kept).
_ZERO_CHUNK_DOCUMENT_STATUS_ROWS = [
    ("ingested", "failed"),
    ("ok", "failed"),
    (None, "failed"),
    ("existing", "saved"),
    ("resumed", "saved"),
    ("duplicate", "saved"),
    ("unchanged", "saved"),
    ("exists", "saved"),
]


def test_zero_chunk_document_outcome_by_producer_status():
    wrong = []
    for status, expected in _ZERO_CHUNK_DOCUMENT_STATUS_ROWS:
        value = {"document_id": "d1", "chunk_ids": []}
        if status is not None:
            value["status"] = status
        got = save_tools._document_result(SaveReturn(value)).structured_content[
            "status"
        ]
        if got != expected:
            wrong.append((status, expected, got))
    assert not wrong, wrong
