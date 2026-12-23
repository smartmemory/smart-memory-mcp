"""Real local scanner and hosted HTTP read against a real scoped SQLite graph."""

import hashlib
import inspect
import json
import shutil
import pytest
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from smartmemory.code.effects import scan_effects, snapshot_record
from smartmemory.graph.backends.sqlite import SQLiteBackend
from smartmemory.graph.smartgraph import SmartGraph
from smartmemory_mcp.hosted import effects
from smartmemory_mcp.hosted.tools import _CapturingRegistrar, HOSTED_TOOLS
from smartmemory_mcp.tools import code_tools, common


class Registrar:
    def tool(self, *args, **kwargs):
        return lambda f: f


@pytest.fixture(autouse=True)
def cleanup_effects_test_files(tmp_path):
    """Remove this test's source/checkpoint fixtures even after a failure."""
    try:
        yield
    finally:
        shutil.rmtree(tmp_path)


def test_local_effects_uses_real_parser_without_backend(tmp_path):
    root = tmp_path / "test_fx_repo"
    root.mkdir()
    (root / "app.py").write_text(
        'import sqlite3\ndef write():\n    sqlite3.connect(":memory:").execute("INSERT INTO a VALUES (1)")\n'
    )
    registrar = _CapturingRegistrar(Registrar())
    code_tools.register(registrar)
    result = registrar.captured["code_effects"].function(
        directory=str(root), repo_name="test_fx_repo"
    )
    assert result == scan_effects(root, "test_fx_repo")
    assert any(a["kind"] == "write" for a in result["atoms"])


@pytest.fixture
def sqlite_backend():
    backend = SQLiteBackend()
    try:
        yield backend
    finally:
        backend.close()


@pytest.mark.parametrize("repo", ["test_fx_repo", "仓库-é"])
def test_hosted_effects_scoped_http_sqlite(tmp_path, monkeypatch, caplog, repo):
    from memory_service.api.routes import crud
    from service_common.security.secure_smart_memory import SecureSmartMemory
    from service_common.testing.scope_doubles import bind_facade, hosted_scope_provider

    root = tmp_path / "test_fx_repo"
    root.mkdir()
    (root / "app.py").write_text('def write():\n    open("test_fx_file", "w")\n')
    output = scan_effects(root, repo)
    record = snapshot_record(output)
    key = record["effects_key"]
    # The hosted listing walks core's gated frozen read (`read_gated_roots_page`, since efcdc4e), which a stub facade
    # does not have: the facade wraps a real Lite core and the evidence rows are seeded under its legacy-row doorway.
    from smartmemory.tools.factory import create_lite_memory

    from ._legacy_seed import legacy_rows

    core = create_lite_memory(data_dir=str(tmp_path / "test_fx_store"), spawn_worker=False)
    backend = core._graph.backend
    from smartmemory.memory.ingestion.handlers.generic_record import (
        GenericRecordHandler,
    )
    from smartmemory.ontology_types import OntologyType
    from smartmemory.utils.serialization import MemoryItemSerializer

    for iid, workspace in [
        (record["item_id"], "test_fx_own"),
        ("test_fx_foreign", "test_fx_foreign"),
    ]:
        handler = GenericRecordHandler(
            OntologyType(name="fa_snapshot", kind="record", storage_strategy="append")
        )
        assert handler.validate(record)
        item = handler.to_memory_item(record)
        item.item_id = (
            iid  # ingest_structured preserves the supplied ID after conversion.
        )
        item.metadata["workspace_id"] = workspace
        assert "metadata" not in item.metadata
        assert item.metadata["effects_key"] == key
        props = MemoryItemSerializer.to_storage(item)
        # the scoped read gate reads the row's ownership stamps, not only the metadata copy
        props.update(tenant_id="test_fx_tenant", workspace_id=workspace, user_id="test_fx_user")
        with legacy_rows(core):
            backend.add_node(iid, props, memory_type="fa_snapshot")
    # common's sanctioned test seam: the production provider with its workspace row present (the hosted read refuses
    # a workspace whose state it cannot read).
    scope = hosted_scope_provider(
        workspace_id="test_fx_own",
        tenant_id="test_fx_tenant",
        user_id="test_fx_user",
        team_id="test_fx_own",
    )
    # This is the existing retrieval-only SQLite seam. Service startup rejects
    # single-tenant Lite. Actual scope/filter/list/codec/SQLite calls remain real.
    secure = SecureSmartMemory.__new__(SecureSmartMemory)
    secure.scope_provider = scope
    secure._smart_memory = core
    # common's bound-scope check (aeaa7d46, 2026-10-13) refuses a facade whose core is bound to another provider; the
    # sanctioned test seam binds the core and its graph backend to this facade's provider.
    bind_facade(secure)
    monkeypatch.setattr(crud, "create_secure_smart_memory", lambda s: secure)
    app = FastAPI()
    app.include_router(crud.router, prefix="/memory")
    for dep in crud.router.dependencies:
        app.dependency_overrides[dep.dependency] = lambda: scope
    app.dependency_overrides[crud.get_scope_provider] = lambda: scope
    registrar = _CapturingRegistrar(Registrar())
    effects.register(registrar)
    tool = registrar.captured["code_effects"].function
    assert "code_effects" in HOSTED_TOOLS
    assert "directory" not in inspect.signature(tool).parameters
    try:
        with TestClient(app) as client:

            class HttpBackend:
                def supports(self, name):
                    return name == "request"

                def request(self, method, path, **kwargs):
                    response = client.request(method, path, **kwargs)
                    assert response.status_code == 200, response.text
                    return response.json()

            monkeypatch.setattr(common, "get_backend", lambda: HttpBackend())
            result = tool(repo=repo, source_snapshot=output["source_snapshot"])
            assert result["total"] == 1
            assert result["items"][0]["item_id"] == record["item_id"]
            assert result["items"][0]["metadata"]["effects_bundle"] == output
            missing = tool(repo=repo, source_snapshot="sha256:" + "0" * 64)
            assert missing["total"] == 0
            assert "Uploaded effects evidence unavailable" in caplog.text
            assert (
                key
                == hashlib.sha256(
                    json.dumps(
                        [output["repo"], output["source_snapshot"]],
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest()
            )
    finally:
        core.close()


def test_local_unavailable_import_warns_in_standalone_process(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    paths = [
        str(Path(__file__).resolve().parents[1]),
        *[p for p in sys.path if "site-packages" in p],
    ]
    script = """import sys, importlib.util
sys.path[:0] = PATHS
assert importlib.util.find_spec("smartmemory") is None
from fastmcp.exceptions import ToolError
from smartmemory_mcp.hosted.tools import _CapturingRegistrar
from smartmemory_mcp.tools import effects_tools
class Registrar:
    def tool(self, *args, **kwargs): return lambda f: f
registrar = _CapturingRegistrar(Registrar())
effects_tools.register(registrar)
try:
    result = registrar.captured["code_effects"].function(directory=".")
except ToolError as e:
    assert "not installed" in str(e), e
else:
    raise AssertionError(f"a missing package was answered as success: {result}")
""".replace("PATHS", repr(paths))
    import os

    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "Python effects evidence was not obtained" in result.stderr
