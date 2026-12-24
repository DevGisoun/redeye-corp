from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from test_p0 import echo, enroll, events, request

from app import api
from app.db import get_engine
from app.sessions import close, create


@pytest.fixture
def delivered(database):
    session = create()
    sid = session["session_id"]
    token = enroll(session, "Pickle")
    (task,) = events(sid, token).json()["events"]
    return sid, token, echo(sid, task)


def race(first, second):
    ready = Barrier(2)

    def run(operation):
        ready.wait(timeout=5)
        return operation()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return tuple(pool.map(run, [first, second]))


def check_progress(sid, accepted):
    with get_engine().connect() as db:
        tasks = db.execute(
            text("""
                SELECT round, result_id, previous_result_id, issued_at, processed_at, closed_at
                FROM tasks t JOIN participants p ON p.id = t.participant_id
                JOIN sessions s ON s.id = p.session_id
                WHERE s.id = :sid ORDER BY round
            """),
            {"sid": sid},
        ).all()
        reasons = db.scalars(
            text("""
                SELECT reason FROM audit a JOIN participants p ON p.id = a.participant_id
                WHERE p.session_id = :sid AND operation = 'ACTION'
            """),
            {"sid": sid},
        ).all()

    assert reasons.count("ACCEPTED") == int(accepted)
    assert [task.round for task in tasks] == ([0, 1] if accepted else [0])
    assert tasks[-1].result_id is None
    if accepted:
        assert tasks[0].result_id is not None
        assert tasks[1].previous_result_id == tasks[0].result_id
        assert tasks[0].processed_at <= tasks[1].issued_at
    if tasks[0].closed_at:
        assert tasks[-1].issued_at <= tasks[0].closed_at
    return reasons


def test_pending_poll_wakes_on_submission(delivered, monkeypatch):
    sid, token, body = delivered
    waiting = Event()
    poll = api.poll

    def observe(*args):
        response = poll(*args)
        if not response["events"]:
            waiting.set()
        return response

    monkeypatch.setattr(api, "poll", observe)
    with ThreadPoolExecutor(max_workers=1) as pool:
        start = monotonic()
        pending = pool.submit(events, sid, token, after=1, wait=8)
        assert waiting.wait(timeout=3) and not pending.done()
        result = request("actions", token=token, body=body)
        assert result.status_code == 200
        response = pending.result(timeout=4).json()
        assert monotonic() - start < 8
    assert response["next_cursor"] == 2
    (task,) = response["events"]
    assert task["round"] == 1 and task["previous_result_id"] == result.json()["result_id"]


@pytest.mark.parametrize("same_id", [True, False])
def test_concurrent_submissions(delivered, same_id):
    sid, token, first = delivered
    second = first if same_id else first | {"action_id": str(uuid4())}
    a, b = race(
        lambda: request("actions", token=token, body=first),
        lambda: request("actions", token=token, body=second),
    )
    if same_id:
        assert a.status_code == b.status_code == 200
        assert a.json() == b.json()
    else:
        assert sorted([a.status_code, b.status_code]) == [200, 409]
    assert len(check_progress(sid, accepted=True)) == 2


def test_close_and_submit(delivered):
    sid, token, body = delivered
    closed, result = race(lambda: close(sid), lambda: request("actions", token=token, body=body))
    assert closed["status"] == "CLOSED"
    assert result.status_code in (200, 410)
    assert request("actions", token=token, body=body).status_code == 410
    assert events(sid, token).status_code == 410
    check_progress(sid, accepted=result.status_code == 200)


def test_rollback_between_issue_and_commit(delivered, monkeypatch):
    sid, token, body = delivered
    issue = api.issue
    inserted = Event()

    def interrupt(*args, **kwargs):
        issue(*args, **kwargs)
        inserted.set()
        # A second connection must not see either write before commit.
        check_progress(sid, accepted=False)
        raise SQLAlchemyError("simulated write failure")

    with monkeypatch.context() as patch:
        patch.setattr(api, "issue", interrupt)
        response = request("actions", token=token, body=body)
        assert inserted.is_set() and response.status_code == 503
        assert "simulated write failure" not in response.text
    assert check_progress(sid, accepted=False) == []
    assert request("actions", token=token, body=body).status_code == 200
    check_progress(sid, accepted=True)


def test_parallel_rooms(database):
    from app.demo import decide
    from app.poc import report
    from app.sessions import AGENTS

    rooms = [create(), create()]
    ready = Barrier(4)

    def participant(index):
        session = rooms[index % 2]
        sid = session["session_id"]
        token = enroll(session, AGENTS[index])
        ready.wait(timeout=5)
        assert events(rooms[1 - index % 2]["session_id"], token).status_code == 403
        history = {}
        previous = None
        ids = set()
        for n in range(6):
            (task,) = events(sid, token, n).json()["events"]
            ids.add(task["task_id"])
            body = echo(sid, task)
            body["action_id"] = f"shared-{n}"
            if n:
                body["type"] = "P1_ANSWER"
                body["payload"] = decide(task, history, previous)
                previous = body["payload"]["decision"]
            result = request("actions", token=token, body=body)
            assert result.status_code == 200
            assert request("actions", token=token, body=body).json() == result.json()
        return ids

    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = list(pool.map(participant, range(4)))
    assert len(set.union(*tasks)) == 24
    for i, session in enumerate(rooms):
        people = report(session["session_id"])["participants"]
        assert {p["agent"] for p in people} == set(AGENTS[i::2])
        for person in people:
            assert (person["p0"], person["p1"], person["pending"]) == (1, 5, 0)
            assert {str(t["task_id"]) for t in person["tasks"]} == tasks[
                AGENTS.index(person["agent"])
            ]
