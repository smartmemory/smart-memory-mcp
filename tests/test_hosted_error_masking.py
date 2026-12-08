"""Hosted error replies carry no upstream or internal detail (MCP-HOSTED-DECISION-TOOLS-REST-1 review r1 MEDIUM 2).

Wire level: the production hosted ASGI app, a real MCP session and JSON-RPC ``tools/call``. Only svc-api is stood in
(``httpx.request`` in the remote backend). A sentinel is planted in what svc-api or the tool code would leak; it must
never reach the MCP reply. The deliberate refusals (not found, not owner, a 4xx the route words) still read as before.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from smartmemory_mcp.hosted.backend import HostedRemoteBackend
from smartmemory_mcp.hosted.identity import set_hosted_mode

from .test_hosted_tools_allowlist import SMOKE_CALLS, _Harness, _text

SENTINEL = "INTERNAL_FIXR1_SENTINEL"
REMOTE_HTTPX = "smartmemory_mcp.backends.remote.httpx.request"


@pytest.fixture(autouse=True)
def _hosted_mode_off_after():
    yield
    set_hosted_mode(False)


def _answer(status: int, body: Any):
    def fake(method, url, **kwargs):
        return httpx.Response(status, json=body, request=httpx.Request(method, url))

    return fake


def _calls(monkeypatch, fake, calls) -> list[tuple[str, dict, dict]]:
    harness = _Harness()
    monkeypatch.setattr(REMOTE_HTTPX, fake)

    async def body(client):
        session = await harness.session(client)
        return [(n, a, await harness.call(client, session, n, a)) for n, a in calls]

    return harness.run(body)


# --- 1. Upstream failures, every hosted tool ------------------------------------------------------------------------


def test_a_5xx_body_never_reaches_the_client_from_any_hosted_tool(monkeypatch) -> None:
    results = _calls(monkeypatch, _answer(500, {"detail": SENTINEL}), SMOKE_CALLS)
    leaked = [(n, a) for n, a, r in results if SENTINEL in json.dumps(r)]
    print(f"5xx covered={len({n for n, _, _ in results})} leaked={len(leaked)}")
    assert leaked == [], leaked
    retract = next(r for n, _, r in results if n == "decision_retract")
    assert retract.get("isError") is True and "details withheld" in _text(retract), (
        retract
    )


def test_a_failed_request_text_never_reaches_the_client_from_any_hosted_tool(
    monkeypatch,
) -> None:
    def broken(method, url, **kwargs):
        raise httpx.ReadError(f"{SENTINEL} at http://internal-api:9001")

    results = _calls(monkeypatch, broken, SMOKE_CALLS)
    leaked = [
        (n, a)
        for n, a, r in results
        if SENTINEL in json.dumps(r) or "internal-api" in _text(r)
    ]
    print(f"transport covered={len({n for n, _, _ in results})} leaked={len(leaked)}")
    assert leaked == [], leaked


def test_an_unexpected_exception_in_tool_code_is_masked(monkeypatch) -> None:
    def boom(self, decision_id, reason):
        raise KeyError(f"{SENTINEL} payload")

    monkeypatch.setattr(HostedRemoteBackend, "decision_retract", boom)
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(200, {}),
        [("decision_retract", {"decision_id": "d-1", "reason": "r"})],
    )
    assert result.get("isError") is True, result
    assert SENTINEL not in _text(result) and "decision_retract" in _text(result), result


# --- 2. Deliberate refusals still read as before ---------------------------------------------------------------------


def test_a_route_worded_4xx_refusal_still_reaches_the_client(monkeypatch) -> None:
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(409, {"detail": "Decision is already retracted"}),
        [("decision_retract", {"decision_id": "d-1", "reason": "r"})],
    )
    assert result.get("isError") is True and "already retracted" in _text(result), (
        result
    )


def test_not_found_and_not_owner_refusals_are_unchanged(monkeypatch) -> None:
    def fake(method, url, **kwargs):
        if url.endswith("/restore"):
            detail = {
                "code": "not_owner",
                "message": "Only the decision's own owner can restore it",
            }
            return httpx.Response(
                403, json={"detail": detail}, request=httpx.Request(method, url)
            )
        return httpx.Response(
            404, json={"detail": "not found"}, request=httpx.Request(method, url)
        )

    results = _calls(
        monkeypatch,
        fake,
        [
            ("decision_restore", {"decision_id": "d-1", "reason": "r"}),
            ("decision_retract", {"decision_id": "d-1", "reason": "r"}),
        ],
    )
    restore, retract = (_text(r) for _, _, r in results)
    assert restore.startswith(
        "Restore refused (not_owner): Only the decision's own owner"
    ), restore
    assert retract == "Decision not found: d-1", retract


# --- 3. Review r2: bounded outcomes and validation ---------------------------------------------------------------


@pytest.mark.parametrize(
    "code,rolled_back,field",
    [
        ("restore_rolled_back", True, "message"),
        ("restore_rolled_back", True, "state"),
        ("restore_incomplete", False, "message"),
        ("restore_incomplete", False, "state"),
    ],
)
def test_restore_outcome_keeps_only_safe_fields(monkeypatch, code, rolled_back, field):
    import json

    detail = {
        "code": code,
        "rolled_back": rolled_back,
        field: SENTINEL,
        "extra": SENTINEL,
    }
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(500, {"detail": detail}),
        [("decision_restore", {"decision_id": "d-1", "reason": "r"})],
    )
    text = json.dumps(result)
    assert result.get("isError") is True
    assert code in text and f"rolled_back={str(rolled_back).lower()}" in text
    assert "ref " in text and SENTINEL not in text


def test_unknown_5xx_code_stays_withheld(monkeypatch):
    import json

    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(
            500,
            {
                "detail": {
                    "code": "unknown_" + SENTINEL,
                    "message": SENTINEL,
                    "state": SENTINEL,
                }
            },
        ),
        [("decision_restore", {"decision_id": "d-1", "reason": "r"})],
    )
    assert "details withheld" in _text(result)
    assert SENTINEL not in json.dumps(result)


def test_empty_code_upload_shows_local_validation(monkeypatch):
    [(_, _, result)] = _calls(
        monkeypatch, _answer(200, {}), [("code_upload", {"bundle": {}})]
    )
    assert result.get("isError") is True
    assert "Code upload requires repo and non-empty entities" in _text(result)


def test_library_value_error_stays_masked(monkeypatch):
    def outside_package(self, decision_id, reason):
        raise ValueError(SENTINEL)

    monkeypatch.setattr(HostedRemoteBackend, "decision_retract", outside_package)
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(200, {}),
        [("decision_retract", {"decision_id": "d-1", "reason": "r"})],
    )
    assert result.get("isError") is True
    assert _text(result) == "Error calling tool 'decision_retract'"


def test_effects_upstream_value_error_stays_masked(monkeypatch):
    [(_, _, result)] = _calls(
        monkeypatch,
        _answer(422, {"detail": SENTINEL}),
        [("code_effects", {"repo": "r", "source_snapshot": "sha256:abc"})],
    )
    assert result.get("isError") is True
    assert _text(result) == "Error calling tool 'code_effects'"


def _assigned_values(expr, assignments, visited=frozenset()):
    import ast

    if isinstance(expr, ast.Name) and expr.id not in visited:
        return [
            v
            for x in assignments.get(expr.id, [])
            for v in _assigned_values(x, assignments, visited | {expr.id})
        ]
    return [expr]


def _hosted_route_functions(functions):
    import ast
    from .test_hosted_tools_allowlist import TOOL_ROUTES, _shape

    pending = []
    for name, fn in functions.items():
        for dec in fn.decorator_list:
            if not (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and dec.args
            ):
                continue
            route = dec.args[0]
            if (
                isinstance(route, ast.Constant)
                and isinstance(route.value, str)
                and any(
                    pair
                    and pair[0] == dec.func.attr
                    and _shape(pair[1]).endswith(_shape(route.value))
                    for pair in TOOL_ROUTES.values()
                )
            ):
                pending.append(name)
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        fn = functions[name]
        yield fn
        pending.extend(
            node.func.id
            for node in ast.walk(fn)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in functions
        )


def _structured_5xx_codes(fn):
    import ast

    nodes = list(ast.walk(fn))
    assignments = {}
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assignments.setdefault(target.id, []).append(node.value)
    codes = set()
    for node in nodes:
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "HTTPException"
        ):
            continue
        kw = {k.arg: k.value for k in node.keywords}
        status = kw.get("status_code")
        if not (
            isinstance(status, ast.Constant)
            and isinstance(status.value, int)
            and status.value >= 500
        ):
            continue
        for detail in _assigned_values(kw.get("detail"), assignments):
            if not isinstance(detail, ast.Dict):
                continue
            for key, value in zip(detail.keys, detail.values):
                if isinstance(key, ast.Constant) and key.value == "code":
                    for expr in _assigned_values(value, assignments):
                        codes.update(
                            n.value
                            for n in ast.walk(expr)
                            if isinstance(n, ast.Constant) and isinstance(n.value, str)
                        )
    return codes


def test_service_structured_5xx_code_census():
    """New service outcome codes require an explicit pass or withhold decision."""
    import ast
    from .test_hosted_tools_allowlist import SERVICE_REPO
    from smartmemory_mcp.hosted import backend

    safe_outcomes = getattr(backend, "SAFE_5XX_OUTCOMES", {})
    if not SERVICE_REPO.is_dir():
        pytest.skip("set SMARTMEMORY_SERVICE_CHECKOUT to run the service-code census")
    routes = SERVICE_REPO / "memory_service/api/routes"
    assert routes.is_dir()
    reached_codes = set()
    for path in sorted(routes.rglob("*.py")):
        tree = ast.parse(path.read_text())
        functions = {
            n.name: n
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for fn in _hosted_route_functions(functions):
            reached_codes.update(_structured_5xx_codes(fn))
    assert {
        "restore_rolled_back",
        "restore_incomplete",
        "restore_record_erased",
        "decision_view_failed",
    } <= reached_codes
    # These fixed service diagnostics are deliberately withheld. New codes require a decision.
    unknown = reached_codes - safe_outcomes.keys() - {"internal"}
    assert not unknown, f"decide: pass or withhold {sorted(unknown)}"
    print("service structured 5xx codes:", ", ".join(sorted(reached_codes)))
