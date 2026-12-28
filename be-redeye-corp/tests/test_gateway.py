"""Run the real proxy against a mock, without published ports or Internet routing."""

import json
import os
import subprocess
import sysconfig
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import pytest

PYTHON = "python:3.14.11-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85"
ROOT = Path(__file__).resolve().parents[1]


def docker(*args, data=None):
    return (
        subprocess.run(
            ["docker", *args], input=data, capture_output=True, check=True, cwd=ROOT, timeout=120
        )
        .stdout.decode()
        .strip()
    )


@pytest.fixture
def isolated_network():
    name = f"redeye-test-{uuid4().hex[:12]}"
    with ExitStack() as cleanup:
        docker("build", "-t", name, "gateway")
        cleanup.callback(docker, "image", "rm", name)
        docker("network", "create", "--internal", name)
        cleanup.callback(docker, "network", "rm", name)

        def start(alias, *args):
            cid = docker("run", "--rm", "-d", "--network", name, "--network-alias", alias, *args)
            cleanup.callback(docker, "stop", "-t", "2", cid)
            return cid

        yield start, name


def proxy(start, name):
    cid = start("gateway", "--read-only", "--tmpfs", "/tmp", "--cap-drop=ALL", name)
    docker("exec", cid, "nginx", "-t")
    return cid


def test_proxy(isolated_network):
    start, name = isolated_network
    api = start("api", PYTHON, "sleep", "180")
    gateway = proxy(start, name)
    script = Path(__file__).with_name("gateway_probe.py").read_bytes()
    probe = subprocess.run(
        ["docker", "exec", "-i", api, "python", "-"],
        input=script,
        check=False,
        capture_output=True,
        timeout=90,
    )
    for cid in (gateway, api):
        logs = subprocess.run(["docker", "logs", cid], capture_output=True, check=True)
        if b"REDEYE_CANARY_" in logs.stdout + logs.stderr:
            raise AssertionError("Sensitive marker in container logs")
    assert probe.returncode == 0, probe.stderr.decode()
    print(probe.stdout.decode())

    # Recreate the upstream at another address; the stale DNS entry must expire.
    address = "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
    old_ip = docker("inspect", "-f", address, api)
    docker("network", "disconnect", name, api)
    start("placeholder", "--ip", old_ip, PYTHON, "sleep", "60")
    replacement = start("api", PYTHON, "sleep", "60")
    assert docker("inspect", "-f", address, replacement) != old_ip
    docker(
        "exec",
        "-i",
        replacement,
        "python",
        "-",
        data=b"""
from http.server import BaseHTTPRequestHandler, HTTPServer
from http.client import HTTPConnection
from threading import Thread
from time import sleep

class API(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()

Thread(target=HTTPServer(("0.0.0.0",8000),API).serve_forever,daemon=True).start()
for _ in range(10):
    sleep(1)
    client=HTTPConnection("gateway",8080,timeout=5)
    client.request("GET","/api/v1/events",headers={"X-Forwarded-Proto":"https"})
    if client.getresponse().status==204:
        break
else:
    raise AssertionError("Upstream address did not refresh")
""",
    )


def test_edge_roundtrip(database, isolated_network):
    from app.poc import report

    start, name = isolated_network
    # Share only the test socket and the two read-only Python trees.
    assert os.environ["DB_NAME"] == "redeye_test"
    sock = os.environ["DB_HOST"]
    assert Path(sock).name == "socket" and Path(sock).parent.name.startswith("redeye-")
    api = start(
        "api",
        "--mount",
        f"type=bind,src={sock},dst=/socket",
        "--mount",
        f"type=bind,src={ROOT / 'app'},dst=/srv/app,readonly",
        "--mount",
        f"type=bind,src={sysconfig.get_path('purelib')},dst=/deps,readonly",
        "-w",
        "/srv",
        "-e",
        "PYTHONPATH=/deps",
        "-e",
        "DB_HOST=/socket",
        "-e",
        "DB_PORT",
        "-e",
        "DB_NAME",
        "-e",
        "DB_USER",
        "-e",
        "DB_PASSWORD",
        PYTHON,
        "python",
        "-B",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--no-access-log",
    )
    gateway = proxy(start, name)
    docker(
        "exec",
        "-i",
        api,
        "python",
        "-",
        data=b"""
from time import sleep
from http.client import HTTPConnection
for _ in range(40):
    try:
        request=HTTPConnection("127.0.0.1",8000,timeout=2)
        request.request("GET","/health")
        if request.getresponse().status==200:
            break
    except OSError:
        pass
    sleep(0.25)
else:
    raise AssertionError("API not ready")
""",
    )
    result = docker("exec", api, "python", "-B", "-m", "app.poc", "edge-check", "--gateway")
    lines = [json.loads(line) for line in result.splitlines()]
    checks = {r["step"]: r for r in lines if "step" in r}
    assert all(r["http_ok"] for r in checks.values())
    assert 7.9 <= checks["wait_8s"]["seconds"] < 12
    assert [
        checks[k]["http"] for k in ("health_blocked", "no_token", "bad_token", "other_room")
    ] == [404, 401, 401, 403]
    summary = lines[-1]
    assert summary["left"] and summary["closed"] and summary["completed"]
    assert (summary["p0"], summary["p1"]) == (1, 5)
    saved = report(summary["session_id"])
    assert saved["mode"] == "SIMULATED" and saved["status"] == "CLOSED"
    (participant,) = saved["participants"]
    assert participant["agent"] == "SIMULATED" and participant["revoked_at"]
    assert participant["p0"] == 1 and participant["p1"] == 5 and participant["pending"] == 0
    print(
        "API via gateway: 1+5 accepted, credentials revoked, empty wait",
        checks["wait_8s"]["seconds"],
    )
    for cid in (api, gateway):
        logs = subprocess.run(["docker", "logs", cid], capture_output=True, check=True)
        output = logs.stdout + logs.stderr + result.encode()
        if any(
            mark in output
            for mark in (
                b"tok.",
                b"inv.",
                b"Bearer ",
                b"?session_id=",
                b"invite_code",
                b"material",
                os.environ["DB_PASSWORD"].encode(),
            )
        ):
            raise AssertionError("Sensitive data in logs or edge-check output")
