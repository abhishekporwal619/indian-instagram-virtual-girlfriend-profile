"""Loopback-only network guard (GUARDRAILS H1/S1; docs/LOCAL_STACK.md section 8).

Every outbound HTTP call in the studio goes through ``GuardTransport``, which refuses any
request whose host is not loopback. The Graph API client is the single exception and must
opt in explicitly with ``allow_external=True`` (and only ever for graph.instagram.com).

The guard keeps a process-wide counter of blocked attempts so tests can assert zero egress.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

import httpx

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
ALLOWED_EXTERNAL_HOSTS = {"graph.instagram.com"}

# process-wide record of blocked non-loopback attempts (tests assert this stays empty)
BLOCKED_ATTEMPTS: list[str] = []


def is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _host_ok(url: str, allow_external: bool) -> bool:
    if is_loopback(url):
        return True
    host = (urlparse(url).hostname or "").lower()
    return allow_external and host in ALLOWED_EXTERNAL_HOSTS


class GuardTransport(httpx.AsyncHTTPTransport):
    """Async transport that blocks non-loopback destinations."""

    def __init__(self, allow_external: bool = False, **kwargs):
        self.allow_external = allow_external
        super().__init__(**kwargs)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not _host_ok(str(request.url), self.allow_external):
            BLOCKED_ATTEMPTS.append(str(request.url))
            raise EgressBlocked(str(request.url))
        return await super().handle_async_request(request)


class GuardTransportSync(httpx.HTTPTransport):
    """Sync transport that blocks non-loopback destinations."""

    def __init__(self, allow_external: bool = False, **kwargs):
        self.allow_external = allow_external
        super().__init__(**kwargs)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if not _host_ok(str(request.url), self.allow_external):
            BLOCKED_ATTEMPTS.append(str(request.url))
            raise EgressBlocked(str(request.url))
        return super().handle_request(request)


class EgressBlocked(RuntimeError):
    pass


def async_client(allow_external: bool = False, **kwargs) -> httpx.AsyncClient:
    kwargs.setdefault("transport", GuardTransport(allow_external=allow_external))
    return httpx.AsyncClient(**kwargs)


def sync_client(allow_external: bool = False, **kwargs) -> httpx.Client:
    kwargs.setdefault("transport", GuardTransportSync(allow_external=allow_external))
    return httpx.Client(**kwargs)
