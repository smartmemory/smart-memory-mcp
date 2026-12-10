"""Test setup: legacy source rows on a Lite store whose source-write boundary is on (MCP-TEST-STALE-SWEEP-2).

A bound Lite store refuses a raw source write with no capability (core `smartmemory/save/source_write.py`). A fixture
that seeds rows straight through `mem._graph.backend.add_node` states that with `legacy_rows`: the raw INSERTs run under
the boundary's seeding scope, then the rows get the migration baseline the bind gives every pre-existing legacy row.
It is core's own `tests/_legacy_seed.py` helper (same registered doorway name), kept here because core's tests are not
importable from this repo. With no boundary installed it changes nothing. Setup only; never a product path.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from smartmemory.save.legacy_baseline import ensure_legacy_baselines
from smartmemory.save.source_write import seeding_write_scope


@contextmanager
def legacy_rows(mem: Any) -> Iterator[None]:
    backend = getattr(getattr(mem, "_graph", None), "backend", mem)
    owner = getattr(backend, "_source_boundary_owner", None)
    if not isinstance(owner, tuple):
        yield
        return
    with seeding_write_scope(backend._db_file, "tests._legacy_seed.legacy_rows"):
        yield
    with backend.transaction_context():
        ensure_legacy_baselines(backend._conn, owner=owner)
