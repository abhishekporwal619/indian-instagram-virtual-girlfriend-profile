"""H1/S1: the netguard blocks every non-loopback destination; loopback is allowed."""

from __future__ import annotations

import pytest

from app import netguard
from app.netguard import EgressBlocked, is_loopback


def test_loopback_detection():
    assert is_loopback("http://127.0.0.1:18434/v1")
    assert is_loopback("http://localhost:8188/prompt")
    assert not is_loopback("https://graph.instagram.com/v21.0")
    assert not is_loopback("https://api.openai.com/v1")
    assert not is_loopback("https://huggingface.co")


def test_guard_blocks_external():
    netguard.BLOCKED_ATTEMPTS.clear()
    with pytest.raises(EgressBlocked):
        netguard.sync_client().get("https://api.openai.com/v1/models")
    assert any("api.openai.com" in u for u in netguard.BLOCKED_ATTEMPTS)


def test_guard_blocks_telemetry_hosts():
    for url in (
        "https://otel.collector.example/v1/traces",
        "https://sentry.io/api/0/",
        "https://huggingface.co/api/models",
    ):
        with pytest.raises(EgressBlocked):
            netguard.sync_client().get(url)


def test_graph_host_requires_opt_in():
    # default client blocks even the Graph host (publishing must opt in explicitly)
    with pytest.raises(EgressBlocked):
        netguard.sync_client().get("https://graph.instagram.com/v21.0/me")
    # the allow_external client would attempt it; we do not call out in tests.
    client = netguard.sync_client(allow_external=True)
    assert client is not None
    client.close()
