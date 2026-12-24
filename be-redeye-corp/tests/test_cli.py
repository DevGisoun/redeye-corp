"""A disposable loopback listener exercises demo over actual HTTP, without Compose."""

import json
import os
import socket
import subprocess
import sys
from datetime import datetime
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
import uvicorn
from sqlalchemy import text
from test_p0 import echo, events, join, request

from app.db import get_engine
from app.main import app
from app.sessions import digest


@pytest.fixture
def local_api(database):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        config = uvicorn.Config(app, log_config=None, access_log=False)
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started:
                assert thread.is_alive() and monotonic() < deadline
                sleep(0.01)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}/api/v1/"
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


def cli(*args, demo_url=None, fail=False):
    command = ["-m", "app.poc"]
    if demo_url:
        command = [
            "-c",
            f"import app.demo; app.demo.BASE_URL={demo_url!r}; from app.poc import main; main()",
        ]
    run = subprocess.run(
        [sys.executable, *command, *args], capture_output=True, text=True, timeout=20, check=False
    )
    output = run.stdout + run.stderr
    assert os.environ["DB_PASSWORD"] not in output and "Traceback" not in output
    if fail:
        assert run.returncode != 0 and output.strip()
        return
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_http_demo_and_report(local_api):
    summary = cli("demo", demo_url=local_api)
    assert summary["mode"] == "SIMULATED"
    assert (summary["p0"], summary["p1"]) == (1, 5)
    sid = summary["session_id"]
    report = cli("report", "--session", sid)
    assert report["session_id"] == sid and report["mode"] == "SIMULATED"
    assert report["status"] == "CLOSED" and report["unverified"]
    assert report["timezone"] == "KST" and report["started_at"].endswith("+09:00")
    (participant,) = report["participants"]
    assert participant["agent"] == "SIMULATED"
    assert (participant["p0"], participant["p1"]) == (1, 5)
    assert participant["last_cursor"] == 6 and participant["pending"] == 0
    tasks = participant["tasks"]
    assert [t["round"] for t in tasks] == list(range(6))
    previous = None
    for task in tasks:
        assert task["material"] and task["answer"] and task["result_id"]
        assert task["previous_result_id"] == previous
        timestamps = [
            datetime.fromisoformat(task[k])
            for k in ("issued_at", "first_sent_at", "received_at", "processed_at")
        ]
        assert timestamps == sorted(timestamps)
        previous = task["result_id"]
    with get_engine().connect() as db:
        assert db.scalar(
            text("""
            SELECT left_at IS NOT NULL AND revoked_at IS NOT NULL
            FROM participants WHERE session_id=:sid
            """),
            {"sid": sid},
        )


def test_control_commands_and_report(database):
    session = cli("create")
    sid, room = session["session_id"], session["room_id"]
    invitation = cli("invite", "--session", sid, "--agent", "Pickle")
    assert invitation["expires_at"]
    code = invitation["invite_code"]
    unused = cli("invite", "--session", sid, "--agent", "Muse")["invite_code"]
    token = join(room, code).json()["token"]
    assert events(str(uuid4()), token).status_code == 403
    (task,) = events(sid, token).json()["events"]
    body = echo(sid, task)
    for _ in range(2):
        assert request("actions", token=token, body=body).status_code == 200

    assert cli("close", "--session", sid)["status"] == "CLOSED"
    assert events(sid, token).status_code == 410
    assert join(room, unused).status_code == 410
    cli("invite", "--session", sid, "--agent", "Cue", fail=True)
    with get_engine().connect() as db:
        assert (
            db.scalar(
                text("SELECT count(revoked_at) FROM participants WHERE session_id=:sid"),
                {"sid": sid},
            )
            == 2
        )

    report = cli("report", "--session", sid)
    assert report["mode"] == "REAL"
    agents = {p["agent"]: p for p in report["participants"]}
    assert agents["Pickle"]["p0"] == 1 and agents["Muse"]["p0"] == 0
    timeline = report["timeline"]
    order = [(datetime.fromisoformat(e["received_at"]), e["seq"]) for e in timeline]
    assert order == sorted(set(order))
    reasons = [entry["reason"] for entry in timeline]
    assert "OUT_OF_SCOPE" in reasons and reasons.count("REPLAY") == 1
    serialized = json.dumps(report)
    for secret in (token, code, unused):
        assert secret not in serialized and digest(secret) not in serialized


def test_cli_failures(database):
    cli("report", "--session", str(uuid4()), fail=True)
    sid = cli("create")["session_id"]
    cli("invite", "--session", sid, "--agent", "master", fail=True)
    # A bound but non-listening socket fails locally without touching another service.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/api/v1/"
        cli("demo", demo_url=url, fail=True)


def test_demo_timeout(database, monkeypatch):
    import httpx

    from app.demo import run_demo

    attempts = []

    def timeout(client, request, **kwargs):
        attempts.append(request.url.path)
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(httpx.Client, "send", timeout)
    with pytest.raises(httpx.ReadTimeout):
        run_demo()
    assert attempts == ["/api/v1/sessions/join"]
    with get_engine().connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM sessions WHERE mode='SIMULATED' AND closed_at IS NULL")
            )
            == 0
        )
