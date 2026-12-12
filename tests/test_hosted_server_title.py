"""The hosted initialize answer carries the display title "SmartMemory"."""

from __future__ import annotations

import anyio
import pytest
from fastmcp import Client

from smartmemory_mcp.hosted import identity as hosted_identity
from smartmemory_mcp.hosted.exchange import ExchangeCache
from smartmemory_mcp.hosted.server import build_hosted_server

from ._hosted_fixtures import hosted_config, memory_store


@pytest.fixture(autouse=True)
def _restore_hosted_mode():
    before = hosted_identity.hosted_mode_enabled()
    yield
    hosted_identity.set_hosted_mode(before)


def test_hosted_initialize_carries_title() -> None:
    server = build_hosted_server(
        hosted_config(), redis_store=memory_store(), exchange_cache=ExchangeCache()
    )

    async def init():
        async with Client(server) as client:
            return client.server_info

    info = anyio.run(init)
    assert info.title == "SmartMemory"
    assert info.name == "smartmemory"
