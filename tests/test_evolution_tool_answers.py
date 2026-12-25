"""The evolution tools say what happened: ran, ran nothing, ran in part, or failed."""

import asyncio

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from smartmemory_mcp.tools import evolution_tools

TRIGGER_OK = "Memory evolution cycle completed successfully."


class Result:
    """The shape of core's EvolverResult as ``to_dict()`` gives it."""

    def __init__(self, created=(), updated=(), notes=(), errors=None):
        self._data = {
            "created_ids": list(created),
            "updated_ids": list(updated),
            "deleted_ids": [],
            "stats": {},
            "notes": list(notes),
            "errors": dict(errors or {}),
        }

    def to_dict(self):
        return dict(self._data)


class Backend:
    def __init__(self, answer):
        self.answer = answer

    def _give(self, *args, **kwargs):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    run_evolution_cycle = run_evolver = run_clustering = search = _give


def call(monkeypatch, tool, answer):
    monkeypatch.setattr(evolution_tools, "get_backend", lambda: Backend(answer))
    mcp = FastMCP("test_evolution_answers")
    evolution_tools.register(mcp)

    async def go():
        async with Client(mcp) as client:
            return await client.call_tool(tool, {})

    return asyncio.run(go())


def text(monkeypatch, tool, answer):
    result = call(monkeypatch, tool, answer)
    # the machine-readable part keeps its one field
    assert set(result.structured_content) == {"result"}
    assert result.structured_content["result"] == result.data
    return result.data


def cycle(status, reason=None, executed=(), errors=None):
    answer = {"status": status, "executed": list(executed), "skipped": [], "errors": dict(errors or {}), "results": {}}
    if reason:
        answer["reason"] = reason
    return answer


@pytest.mark.parametrize(
    ("reason", "why"),
    [
        ("no_workflow_installed", "no evolution steps are set up"),
        ("workflow_executed_nothing", "every evolution step was skipped"),
        ("something_new", "did not say why"),
    ],
)
def test_trigger_that_ran_nothing_says_so_and_why(monkeypatch, reason, why):
    answer = text(monkeypatch, "evolution_trigger", cycle("noop", reason))
    assert answer.startswith("Nothing ran")
    assert why in answer
    assert "No memories were changed." in answer
    assert "success" not in answer.lower() and "completed" not in answer.lower()
    assert reason not in answer


def test_trigger_that_ran_says_it_ran(monkeypatch):
    assert text(monkeypatch, "evolution_trigger", cycle("ok", executed=["a"])) == TRIGGER_OK


def test_trigger_that_ran_in_part_does_not_claim_success(monkeypatch):
    answer = text(monkeypatch, "evolution_trigger", cycle("partial", executed=["a"], errors={"b": "boom"}))
    assert "1 step failed" in answer
    assert "success" not in answer.lower()


@pytest.mark.parametrize(
    "answer",
    [
        cycle("noop", "workflow_all_errored", errors={"a": "boom"}),
        cycle("failed"),
        PermissionError("write refused"),
    ],
)
def test_trigger_that_failed_or_was_refused_is_an_error(monkeypatch, answer):
    with pytest.raises(ToolError):
        call(monkeypatch, "evolution_trigger", answer)


def test_trigger_with_no_report_does_not_claim_success(monkeypatch):
    answer = text(monkeypatch, "evolution_trigger", None)
    assert "did not report" in answer
    assert "success" not in answer.lower()


EVOLVER_TOOLS = [
    ("evolution_synthesize_opinions", "Opinion synthesis"),
    ("evolution_synthesize_observations", "Observation synthesis"),
    ("evolution_reinforce_opinions", "Opinion reinforcement"),
]


@pytest.mark.parametrize(("tool", "name"), EVOLVER_TOOLS)
def test_evolver_that_changed_memories_says_how_many(monkeypatch, tool, name):
    answer = text(monkeypatch, tool, Result(created=["1"], updated=["2", "3"]))
    assert answer == f"{name} completed: 1 memory created, 2 updated."


@pytest.mark.parametrize(("tool", "name"), EVOLVER_TOOLS)
def test_evolver_that_failed_everywhere_is_an_error(monkeypatch, tool, name):
    with pytest.raises(ToolError, match=f"{name} failed"):
        call(monkeypatch, tool, Result(errors={"x": "ValueError"}))


@pytest.mark.parametrize(("tool", "name"), EVOLVER_TOOLS)
def test_evolver_that_failed_in_part_says_so(monkeypatch, tool, name):
    answer = text(monkeypatch, tool, Result(created=["1"], errors={"x": "ValueError"}))
    assert "1 item failed" in answer
    assert f"{name} completed" not in answer


@pytest.mark.parametrize(
    ("tool", "note", "why"),
    [
        ("evolution_synthesize_opinions", "no episodic memories", "there are no recent events to learn from"),
        ("evolution_synthesize_opinions", "no significant patterns detected", "no repeated pattern was found"),
        ("evolution_synthesize_observations", "no entities with facts", "nothing has facts to summarize"),
        (
            "evolution_synthesize_observations",
            "no entities meet min_facts_per_entity=3",
            "nothing has enough facts to summarize",
        ),
        ("evolution_reinforce_opinions", "no opinions found", "there are no opinions"),
    ],
)
def test_evolver_with_nothing_to_work_on_says_why(monkeypatch, tool, note, why):
    answer = text(monkeypatch, tool, Result(notes=[note]))
    assert why in answer
    assert "completed" not in answer
    assert "min_facts" not in answer


@pytest.mark.parametrize(("tool", "name"), EVOLVER_TOOLS)
def test_evolver_that_changed_nothing_says_so(monkeypatch, tool, name):
    answer = text(monkeypatch, tool, Result())
    assert answer.startswith(f"{name} ran")
    assert "completed" not in answer


@pytest.mark.parametrize(("tool", "name"), EVOLVER_TOOLS)
def test_evolver_with_no_report_does_not_claim_success(monkeypatch, tool, name):
    answer = text(monkeypatch, tool, None)
    assert "did not report" in answer
    assert "completed" not in answer


def test_clustering_that_failed_is_an_error(monkeypatch):
    with pytest.raises(ToolError, match="Clustering failed"):
        call(monkeypatch, "clustering_run", {"error": "vector store unavailable"})


def test_clustering_with_no_entities_says_nothing_to_merge(monkeypatch):
    answer = text(monkeypatch, "clustering_run", {"merged_count": 0, "clusters_found": 0, "total_entities": 0})
    assert answer.startswith("Nothing to merge")


def test_clustering_that_ran_keeps_its_counts(monkeypatch):
    answer = text(monkeypatch, "clustering_run", {"merged_count": 2, "clusters_found": 1, "total_entities": 5})
    assert answer == "Clustering completed.\nTotal entities: 5\nClusters found: 1\nEntities merged: 2"


def test_status_that_cannot_read_memories_is_an_error_not_idle(monkeypatch):
    with pytest.raises(ToolError):
        call(monkeypatch, "evolution_status", RuntimeError("store unreadable"))
