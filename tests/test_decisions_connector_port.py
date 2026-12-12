"""Exercise the hosted connector's port check without loading the service."""

import pytest

from tests.real_service._decisions_connector_notes import connector_api_port


@pytest.mark.parametrize("port", [19000, 19999])
def test_connector_port_accepts_endpoints(port: int) -> None:
    assert connector_api_port(str(port)) == port


@pytest.mark.parametrize("port", [18999, 20000])
def test_connector_port_rejects_outside_range(port: int) -> None:
    with pytest.raises(AssertionError, match=str(port)):
        connector_api_port(str(port))
