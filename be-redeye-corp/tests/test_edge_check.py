"""CLI tests use HTTPX in-memory transports only, including the HTTPS target."""

import json
import sys
from uuid import UUID

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app import edge, poc, sessions
from app.main import app

QUICK = "https://mock-check-only.trycloudflare.com"
NO_STORE = {"Cache-Control": "no-store"}
MARKER = "PRIVATE_CANARY"


@pytest.fixture(autouse=True)
def mock_http(monkeypatch):
    """Reject any attempt to use a socket-backed HTTP transport."""

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", unexpected)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unexpected)
    init = httpx.AsyncClient.__init__

    def install(handler):
        def stub(client, **kwargs):
            assert kwargs.get("verify", True) is not False
            assert not kwargs.get("follow_redirects", False)
            init(client, **kwargs, transport=httpx.MockTransport(handler))

        monkeypatch.setattr(httpx.AsyncClient, "__init__", stub)

    install(unexpected)
    return install


def failure(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["app.poc", "edge-check", *args])
    with pytest.raises(SystemExit) as exit_info:
        poc.main()
    assert exit_info.value.code != 0
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert MARKER not in output and "Traceback" not in output
    return output


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--gateway", "--quick-url", QUICK),
        ("--quick-url", ""),
        ("--quick-url", QUICK.replace("https", "http")),
        ("--quick-url", QUICK + ":443"),
        ("--quick-url", QUICK + "/api/v1"),
        ("--quick-url", QUICK + "?token=" + MARKER),
        ("--quick-url", QUICK + "#section"),
        ("--quick-url", QUICK + ".invalid"),
        ("--quick-url", QUICK.replace("//", "//sub.")),
        ("--quick-url", QUICK.replace("//", f"//user:{MARKER}@")),
        ("--quick-url", "https://trycloudflare.com"),
        ("--quick-url", "https://127.0.0.1"),
    ],
)
def test_reject_options_without_network(monkeypatch, capsys, args):
    failure(monkeypatch, capsys, *args)


@pytest.mark.parametrize("case", ["tls", "redirect", "html", "wrong_error", "wrong_status"])
def test_no_credentials_on_bad_preflight(monkeypatch, capsys, mock_http, case):
    calls = []

    def rejected(request):
        assert request.method == "GET" and not request.content
        assert "Authorization" not in request.headers and "X-Forwarded-Proto" not in request.headers
        calls.append(request.url.path)
        if case == "tls":
            raise httpx.ConnectError(MARKER)
        if case == "redirect":
            return httpx.Response(302, headers={"Location": f"/{MARKER}"})
        if len(calls) == 1:
            return httpx.Response(404, json={"error": "NOT_FOUND"}, headers=NO_STORE)
        assert len(calls) == 2
        UUID(request.url.params["session_id"])
        if case == "html":
            return httpx.Response(
                401, text=MARKER, headers=NO_STORE | {"Content-Type": "text/html"}
            )
        if case == "wrong_error":
            return httpx.Response(401, json={"error": MARKER}, headers=NO_STORE)
        return httpx.Response(200, json={"error": "INVALID_TOKEN"}, headers=NO_STORE)

    mock_http(rejected)
    monkeypatch.setattr(edge, "create", lambda *args: pytest.fail("Premature session creation"))
    failure(monkeypatch, capsys, "--quick-url", QUICK)
    expected = ["/health"]
    if case not in {"tls", "redirect"}:
        expected.append("/api/v1/events")
    assert calls == expected


@pytest.mark.parametrize("manual_close", [False, True])
def test_timeout_after_join(database, monkeypatch, capsys, mock_http, manual_close):
    real = sessions.create()
    simulated = {}
    secrets = []
    timeouts = []
    upstream = httpx.ASGITransport(app=app)

    async def handle(request):
        if manual_close:
            assert request.url.host == "gateway" and request.url.port == 8080
            assert request.headers["X-Forwarded-Proto"] == "https"
        else:
            assert str(request.url).startswith(QUICK + "/")
            assert "X-Forwarded-Proto" not in request.headers
        if request.url.path == "/health":
            return httpx.Response(404, json={"error": "NOT_FOUND"}, headers=NO_STORE)
        if simulated and request.headers.get("Authorization") == "Bearer " + simulated["token"]:
            timeouts.append(request.url.path)
            raise httpx.ReadTimeout(MARKER)
        response = await upstream.handle_async_request(request)
        response.headers.update(NO_STORE)
        await response.aread()
        if request.url.path == "/api/v1/sessions/join":
            secrets.append(json.loads(request.content)["invite_code"])
            if response.status_code == 200:
                simulated.update(response.json())
                secrets.append(simulated["token"])
        return response

    mock_http(handle)
    options = ("--quick-url", QUICK)
    if manual_close:
        options = ("--gateway",)

        def unavailable(*_):
            raise SQLAlchemyError(MARKER)

        monkeypatch.setattr(edge, "close", unavailable)
    try:
        output = failure(monkeypatch, capsys, *options)
        assert timeouts == ["/api/v1/events"]
        sid = simulated["session_id"]
        assert sid in output and not any(secret in output for secret in secrets)
        assert poc.report(real["session_id"])["status"] == "ACTIVE"
        report = poc.report(sid)
        assert report["mode"] == "SIMULATED"
        if manual_close:
            assert f"close --session {sid}" in output
            assert report["status"] == "ACTIVE"
        else:
            assert report["status"] == "CLOSED"
            assert report["participants"][0]["revoked_at"]
    finally:
        sessions.close(real["session_id"])
        if simulated and manual_close:
            sessions.close(simulated["session_id"])
