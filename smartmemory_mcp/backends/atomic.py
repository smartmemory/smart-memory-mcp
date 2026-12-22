"""Replace a file or bundle directory only once its new content is complete."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class NothingToPublish(Exception):
    """Raise inside ``replacing`` to end the block quietly and leave the destination as it is."""


@contextmanager
def replacing(destination: Path) -> Iterator[Path]:
    """Yield a temp path beside ``destination``; move it over ``destination`` only if the block succeeds.

    The block must check the new content before it returns: whatever it leaves is published. A failed block, a missing
    result or a 0-byte file leaves any existing file or directory untouched. An existing file keeps its mode.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".sm-partial-", dir=destination.parent
    ) as temp_dir:
        partial = Path(temp_dir) / destination.name
        try:
            yield partial
        except NothingToPublish:
            return
        if partial.is_dir():
            _publish_directory(partial, destination)
            return
        if not partial.is_file() or partial.stat().st_size == 0:
            raise RuntimeError(f"Refused to write an empty file to {destination}")
        with partial.open("rb+") as handle:
            os.fsync(handle.fileno())
        if destination.is_file():
            shutil.copymode(destination, partial)
        os.replace(partial, destination)


def _publish_directory(partial: Path, destination: Path) -> None:
    """Swap a complete directory in. A directory cannot be renamed over a non-empty one, so the old one steps aside."""
    if not destination.exists():
        partial.rename(destination)
        return
    # Outside the auto-cleaned staging directory: if the rollback fails too, the old content must survive.
    aside = Path(tempfile.mkdtemp(prefix=".sm-previous-", dir=destination.parent))
    previous = aside / destination.name
    try:
        destination.rename(previous)
    except BaseException:
        aside.rmdir()
        raise
    try:
        partial.rename(destination)
    except BaseException as exc:
        try:
            previous.rename(destination)
        except BaseException as rollback:
            raise RuntimeError(
                f"Could not write {destination} ({exc}); the previous content is kept at {previous}"
            ) from rollback
        aside.rmdir()
        raise
    shutil.rmtree(aside)
