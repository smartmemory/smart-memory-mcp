"""The MCP Registry entry and the Gemini CLI extension name the released version, and the release sync keeps it so."""

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SYNC_WORKFLOW = REPO / ".github" / "workflows" / "sync-core.yml"


def package_version(root: Path) -> str:
    return re.search(
        r'^version = "([^"]+)"', (root / "pyproject.toml").read_text(), re.M
    ).group(1)


def sync_script() -> str:
    """The Python the sync workflow runs, as the runner's shell would receive it."""
    block = re.search(
        r"python3 - <<'PY'\n(.*?)\n\s*PY\n", SYNC_WORKFLOW.read_text(), re.S
    )
    return textwrap.dedent(block.group(1))


def run_sync(root: Path, version: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ["PATH"],
        "PRODUCT_VERSION": version,
        "GITHUB_OUTPUT": str(root / "out.txt"),
    }
    return subprocess.run(
        [sys.executable, "-I", "-c", sync_script()],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


ENTRIES = ("server.json", "gemini-extension.json")


def entry(root: Path, name: str) -> dict:
    return json.loads((root / name).read_text())


def test_registry_entries_name_the_package_version():
    for name in ENTRIES:
        assert entry(REPO, name)["version"] == package_version(REPO), name


def test_release_sync_raises_every_version(tmp_path):
    for name in ("pyproject.toml", *ENTRIES):
        (tmp_path / name).write_text((REPO / name).read_text())

    result = run_sync(tmp_path, "99.0.1")

    assert result.returncode == 0, result.stderr
    assert package_version(tmp_path) == "99.0.1"
    for name in ENTRIES:
        assert entry(tmp_path, name) == entry(REPO, name) | {"version": "99.0.1"}


def test_release_sync_stops_when_an_entry_has_no_version(tmp_path):
    (tmp_path / "pyproject.toml").write_text((REPO / "pyproject.toml").read_text())
    (tmp_path / "server.json").write_text('{"name": "x"}\n')

    result = run_sync(tmp_path, "99.0.1")

    assert result.returncode != 0
    assert "server.json version line" in result.stderr
