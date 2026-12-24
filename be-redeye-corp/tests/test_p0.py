import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from app.db import get_engine
from app.main import app
from app.sessions import create, invite


def request(path, *, token=None, query=None, body=None, headers=None):
    async def send():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
        ) as client:
            if token:
                client.headers["Authorization"] = f"Bearer {token}"
            if query is not None:
                return await client.get(path, params=query, headers=headers)
            return await client.post(path, json=body, headers=headers)

    return asyncio.run(send())


def join(room, code):
    return request("sessions/join", body={"room_id": room, "invite_code": code})


def enroll(session, agent):
    code = invite(session["session_id"], agent)["invite_code"]
    response = join(session["room_id"], code)
    assert response.status_code == 200 and code not in response.text
    assert response.json()["session_id"] == session["session_id"]
    assert response.json()["next_cursor"] == 0
    return response.json()["token"]


def events(session_id, token, after=0, wait=0, **kwargs):
    return request(
        "events",
        token=token,
        query={"session_id": session_id, "after_id": after, "wait_seconds": wait},
        **kwargs,
    )


def echo(session_id, task):
    return {
        "session_id": session_id,
        "action_id": str(uuid4()),
        "type": "P0_ECHO",
        "payload": {"task_id": task["task_id"], "material": task["material"]},
    }


def test_invite_scope_and_single_consumer(database):
    session = create()
    room, sid = session["room_id"], session["session_id"]
    code = invite(sid, "Pickle")["invite_code"]
    assert join(create()["room_id"], code).status_code == 403
    assert join(room, "z" * len(code)).status_code == 401
    barrier = Barrier(2)

    def compete(_):
        barrier.wait(timeout=5)
        return join(room, code).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(compete, range(2))) == [200, 409]
    assert join(room, code).status_code == 409


def test_credentials_and_errors(database):
    session = create()
    room, sid = session["room_id"], session["session_id"]
    code = invite(sid, "Cue")["invite_code"]
    token = enroll(session, "Muse")
    malformed = join("invalid", code)
    assert malformed.status_code == 422 and code not in malformed.text
    bad_token = "nonexistent-secret-token"
    denied = events(sid, bad_token)
    assert denied.status_code == 401 and bad_token not in denied.text
    assert events(sid, None).status_code == 401
    assert events(sid, code).status_code == 401
    assert events(create()["session_id"], token).status_code == 403
    for wait in (-1, 9):
        assert events(sid, token, wait=wait).status_code == 422
    with get_engine().begin() as db:
        db.execute(
            text(
                "UPDATE participants SET invite_expires = now() - interval '1 minute', "
                "token_expires = now() - interval '1 minute' WHERE session_id = :sid"
            ),
            {"sid": sid},
        )
    expired = join(room, code)
    assert expired.status_code == 401 and code not in expired.text
    expired = events(sid, token)
    assert expired.status_code == 401 and token not in expired.text
    assert expired.json()["error"] != denied.json()["error"]


def test_four_independent_participants(database):
    session = create()
    sid = session["session_id"]
    tokens = [enroll(session, agent) for agent in ("Pickle", "Cue", "Vooy", "Muse")]
    tasks = []
    for token in tokens:
        first = events(sid, token).json()
        assert first["next_cursor"] == 1
        (task,) = first["events"]
        assert task["round"] == 0 and task["type"] == "P0_ECHO"
        assert task["previous_result_id"] is None
        assert any("가" <= c <= "힣" for c in task["material"]["text"])
        assert type(task["material"]["count"]) is int
        assert type(task["material"]["ok"]) is bool
        assert events(sid, token).json()["events"] == [task]
        tasks.append(task)
    assert len({t["task_id"] for t in tasks}) == 4
    spoofed = events(sid, tokens[0], headers={"X-Agent-Id": "Cue"})
    assert spoofed.status_code == 403 or spoofed.json()["events"] == [tasks[0]]
    foreign = request("actions", token=tokens[0], body=echo(sid, tasks[1]))
    assert foreign.status_code in (403, 409)
    forged = echo(sid, tasks[0]) | {"sender": "master"}
    assert request("actions", token=tokens[0], body=forged).status_code == 422
    start = time.monotonic()
    empty = events(sid, tokens[0], after=1, wait=1).json()
    assert time.monotonic() - start >= 0.9
    assert empty["next_cursor"] == 1 and empty["events"] == []
    sent = [echo(sid, task) for task in tasks]
    for token, body in zip(tokens, sent, strict=True):
        result = request("actions", token=token, body=body)
        assert result.status_code == 200 and result.json()["result_id"]
        assert result.json()["next_cursor"] == 1
    leave = request(
        "sessions/leave",
        token=tokens[0],
        body={"session_id": sid, "last_cursor": 1, "reason": "done"},
    )
    assert leave.status_code == 200
    assert events(sid, tokens[0]).status_code == 401
    assert events(sid, tokens[1], after=1).status_code == 200
    with get_engine().connect() as db:
        rows = db.execute(
            text(
                "SELECT t.id,t.first_sent_at,t.answer FROM tasks t "
                "JOIN participants p ON t.participant_id=p.id "
                "WHERE p.session_id=:sid AND t.round=0 AND t.result_id IS NOT NULL"
            ),
            {"sid": sid},
        ).all()
        assert {str(row.id): row.answer for row in rows if row.first_sent_at} == {
            body["payload"]["task_id"]: body for body in sent
        }


@pytest.mark.parametrize(
    ("field", "value"), [("ok", 1), ("ok", "true"), ("count", True), ("text", "변경")]
)
def test_strict_echo(database, field, value):
    session = create()
    sid = session["session_id"]
    token = enroll(session, "Vooy")
    task = events(sid, token).json()["events"][0]
    body = echo(sid, task)
    body["payload"]["material"] = task["material"] | {field: value}
    assert request("actions", token=token, body=body).status_code == 422
    assert events(sid, token, after=1).json()["events"] == []
    assert events(sid, token).json()["events"] == [task]
