"""M3 service-level offline check only, not SENTRA end-to-end offline acceptance.

The autouse fixture in conftest.py blocks non-loopback connections and name
resolution for every test.
"""
import socket

import pytest

from tests.conftest import make_client


@pytest.mark.parametrize("address", [("192.0.2.1", 80), ("example.com", 443)])
def test_guard_blocks_external_connections(address):
    with socket.socket() as sock, pytest.raises(RuntimeError, match="external network"):
        sock.connect(address)


def test_guard_blocks_name_resolution():
    with pytest.raises(RuntimeError, match="external network"):
        socket.getaddrinfo("example.com", 443)


def test_endpoints_answer_without_external_network(client, message, incident, responder):
    assert client.get("/health").status_code == 200
    assert client.post("/analyze", json={"message": message}).status_code == 200
    request = {"incident": incident, "staff": [responder]}
    assert client.post("/dispatch", json=request).status_code == 200


@pytest.mark.parametrize("mode", ["rules", "auto"])
def test_offline_analysis_without_experimental_assets(tmp_path, message, mode):
    with make_client(mode=mode, model_dir=tmp_path / "missing") as client:
        assert client.get("/health").json()["mode"] == "rules"
        message.update(body="No power at Gate 2", priority="normal")
        response = client.post("/analyze", json={"message": message})
    assert response.status_code == 200
    result = response.json()
    assert result["category"] == "infrastructure"
    assert result["reported_location"] == "Gate 2"
    assert result["requires_human_review"] is True
