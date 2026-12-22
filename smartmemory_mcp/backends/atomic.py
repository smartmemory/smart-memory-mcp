"""Replace a file only once its new content is complete."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def replacing(destination: Path) -> Iterator[Path]:
    """Yield a temp path beside ``destination``; move it over ``destination`` only if the block succeeds.

    A failed block leaves any existing file untouched and removes the partial one. An existing file keeps its mode.
    """
    with tempfile.TemporaryDirectory(
        prefix=".sm-partial-", dir=destination.parent
    ) as temp_dir:
        partial = Path(temp_dir) / destination.name
        yield partial
        if destination.is_file():
            shutil.copymode(destination, partial)
        os.replace(partial, destination)
