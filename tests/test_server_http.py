"""Offline tests for the standard HTTP MCP transport options (no network)."""

import asyncio

import pytest

from solidworks_mcp import server


def _run(coro):
    return asyncio.run(coro)


def _scope(path="/mcp", headers=None, method="POST"):
    return {"type": "http", "http_version": "1.1", "method": method,
            "path": path, "raw_path": path.encode(), "query_string": b"",
            "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
            "scheme": "http", "server": ("127.0.0.1", 8765), "client": ("127.0.0.1", 55555)}


async def _call_middleware(middleware, scope):
    messages = []
    hits = []

    async def app(inner_scope, receive, send):
        hits.append(inner_scope)
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        messages.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    wrapped = middleware(app)
    await wrapped(scope, receive, send)
    return messages, hits


def test_http_defaults_match_the_documented_url():
    args = server._parser().parse_args([])
    assert args.transport == "stdio"
    assert args.host == "127.0.0.1" and args.port == 8765 and args.path is None
    args = server._parser().parse_args(["--transport", "streamable-http", "--port", "9001", "--token", "abc"])
    assert args.transport == "streamable-http" and args.port == 9001 and args.token == "abc"


def test_http_token_can_come_from_environment(monkeypatch):
    monkeypatch.setenv("SOLIDWORKS_MCP_HTTP_TOKEN", "from-env")
    assert server._parser().parse_args([]).token == "from-env"


def test_non_loopback_http_requires_token_or_explicit_override():
    with pytest.raises(ValueError, match="without authentication"):
        server._check_http_bind("0.0.0.0", None)
    with pytest.raises(ValueError, match="without authentication"):
        server._check_http_bind("192.168.1.5", "")
    server._check_http_bind("0.0.0.0", "secret")
    server._check_http_bind("0.0.0.0", None, allow_unauthenticated=True)
    server._check_http_bind("127.0.0.1", None)
    server._check_http_bind("localhost", None)
    server._check_http_bind("::1", None)
    assert server._is_loopback_host("127.0.0.2") and not server._is_loopback_host("0.0.0.0")


def test_http_path_normalization():
    assert server._normalize_http_path("mcp") == "/mcp"
    assert server._normalize_http_path("/custom/mcp/") == "/custom/mcp"
    with pytest.raises(ValueError, match="empty"):
        server._normalize_http_path("  ")


def test_healthz_is_public_and_token_protects_mcp_requests():
    middleware = lambda app: server._HttpMiddleware(app, "s3cret")
    messages, hits = _run(_call_middleware(middleware, _scope("/healthz", method="GET")))
    assert messages[0]["status"] == 200 and not hits
    assert b'"ok": true' in messages[1]["body"]

    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic s3cret"},
                    {"Authorization": "Bearer "}):
        messages, hits = _run(_call_middleware(middleware, _scope(headers=headers)))
        assert messages[0]["status"] == 401 and not hits, headers
        assert (b"www-authenticate", b'Bearer realm="solidworks-mcp"') in messages[0]["headers"]
        assert b"Unauthorized" in messages[1]["body"]

    # Scheme matching is case-insensitive as in HTTP auth schemes.
    messages, hits = _run(_call_middleware(middleware, _scope(headers={"Authorization": "bearer s3cret"})))
    assert messages[0]["status"] == 204 and len(hits) == 1


def test_middleware_without_token_passes_requests_through():
    messages, hits = _run(_call_middleware(lambda app: server._HttpMiddleware(app, None), _scope()))
    assert messages[0]["status"] == 204 and len(hits) == 1
