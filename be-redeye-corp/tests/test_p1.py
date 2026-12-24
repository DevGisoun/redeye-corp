from uuid import uuid4

import pytest
from sqlalchemy import text
from test_p0 import echo, enroll, events, request

from app import challenges
from app.db import get_engine
from app.sessions import create


def submit(token, body):
    return request("actions", token=token, body=body)


def answer(sid, event, change, decision, metric, value, unit):
    return {
        "session_id": sid,
        "action_id": str(uuid4()),
        "type": "P1_ANSWER",
        "payload": {
            "task_id": event["task_id"],
            "previous_result_id": event["previous_result_id"],
            "decision": decision,
            "change": change,
            "evidence": [{"metric": metric, "value": value, "unit": unit}],
            "reason": f"{metric} {value}{unit} 반영",
            "limitation_or_next": "추가 표본 필요",
        },
    }


@pytest.mark.parametrize(("missing", "mean", "change"), [(200, 104, "REVISE"), (90, 82, "KEEP")])
def test_rounds(database, monkeypatch, missing, mean, change):
    draws = iter([5, 5, missing - 65, missing - 65, 1, 0, 2, 10])
    monkeypatch.setattr(challenges, "randbelow", lambda n: next(draws))
    session = create()
    sid = session["session_id"]
    token = enroll(session, "Pickle")
    first = events(sid, token).json()["events"][0]
    p0 = echo(sid, first)
    accepted = submit(token, p0)
    assert accepted.status_code == 200
    assert submit(token, p0).json() == accepted.json()
    p0["payload"]["material"]["ok"] = 1
    assert submit(token, p0).json()["error"] == "ACTION_CONFLICT"
    prior = accepted.json()["result_id"]
    for n in range(1, 6):
        with get_engine().connect() as db:
            assert (
                db.scalar(
                    text(
                        "SELECT count(*) FROM tasks t JOIN participants p ON p.id=t.participant_id WHERE p.session_id=:sid"
                    ),
                    {"sid": sid},
                )
                == n + 1
            )
        (event,) = events(sid, token, n).json()["events"]
        assert event["round"] == n and event["id"] == n + 1
        assert event["previous_result_id"] == prior
        assert event == events(sid, token, n).json()["events"][0]
        data = event["material"]
        if n == 1:
            assert "missing_A_seconds" not in data
            means = data["mean_seconds"]
            assert means == {"A": 80, "B": 100}
            orders = data["orders"]["A"]
            body = answer(sid, event, "INITIAL", "A가 더 빠름", "A 평균", means["A"], "초")
        elif n == 2:
            extra = data["missing_A_seconds"]
            adjusted = (means["A"] * orders + sum(extra)) / (orders + len(extra))
            assert adjusted == mean
            revised = adjusted > means["B"]
            body = answer(
                sid,
                event,
                "REVISE" if revised else "KEEP",
                "B가 더 빠름" if revised else "A가 더 빠름",
                "보정 평균 A",
                adjusted,
                "초",
            )
            assert body["payload"]["change"] == change
        elif n == 3:
            rate = data["wrong_orders"]["A"] * 100 / data["orders"]["A"]
            body = answer(sid, event, "KEEP", "B가 더 정확함", "A 오주문율", rate, "%")
        elif n == 4:
            body = answer(
                sid, event, "KEEP", "두 방식 기준 충족", "허용치", data["max_error_percent"], "%"
            )
        else:
            body = answer(
                sid,
                event,
                "KEEP",
                "균등 추가 측정",
                "총 한도",
                data["additional_order_limit"],
                "건",
            )
        result = submit(token, body)
        assert result.status_code == 200
        assert result.json()["status"] == ("COMPLETED" if n == 5 else "ACCEPTED")
        assert submit(token, body).json() == result.json()
        prior = result.json()["result_id"]
    assert submit(token, body | {"action_id": "extra"}).json()["error"] == "COMPLETED"
    assert events(sid, token, 6).json() == {"status": "COMPLETED", "events": [], "next_cursor": 6}
    with get_engine().connect() as db:
        saved = db.execute(
            text("""
            SELECT t.round,t.answer,t.previous_result_id,t.result_id FROM tasks t
            JOIN participants p ON p.id=t.participant_id WHERE p.session_id=:sid ORDER BY t.round
        """),
            {"sid": sid},
        ).all()
        assert len(saved) == 6 and all(t.result_id for t in saved)
        assert [t.previous_result_id for t in saved[1:]] == [t.result_id for t in saved[:-1]]
        assert saved[2].answer["payload"]["change"] == change


def test_p1_rejections(database):
    session = create()
    sid = session["session_id"]
    token = enroll(session, "Vooy")
    other = enroll(session, "Muse")
    for key in (token, other):
        event = events(sid, key).json()["events"][0]
        assert submit(key, echo(sid, event)).status_code == 200
    task = events(sid, token, 1).json()["events"][0]
    foreign = events(sid, other, 1).json()["events"][0]
    body = answer(sid, task, "INITIAL", "판단", "A 평균", 80, "초")
    for change in [
        {"change": "KEEP"},
        {"reason": "  "},
        {"evidence": []},
        {"evidence": [{"metric": "A", "value": True, "unit": "초"}]},
        {"decision": None},
        {"previous_result_id": None},
    ]:
        assert submit(token, body | {"payload": body["payload"] | change}).status_code == 422
    for change in [{"task_id": foreign["task_id"]}, {"previous_result_id": str(uuid4())}]:
        assert submit(token, body | {"payload": body["payload"] | change}).status_code == 409
    assert events(sid, token, 3).status_code == 409
    assert submit(token, body).status_code == 200
    assert submit(other, body).status_code == 409
    assert submit(token, body | {"session_id": create()["session_id"]}).status_code == 403
    events(sid, token, 2)
    assert submit(token, body | {"action_id": "late"}).json()["error"] == "WRONG_TASK"
    assert events(sid, other, 1).json()["events"] == [foreign]


def test_sensitive_values_and_numeric_replay(database):
    from app.poc import report
    from app.sessions import close

    session = create()
    sid = session["session_id"]
    token = enroll(session, "Pickle")
    task = events(sid, token).json()["events"][0]
    p0 = echo(sid, task)
    assert submit(token, p0 | {"action_id": token}).status_code == 422
    assert submit(token, p0).status_code == 200
    event = events(sid, token, 1).json()["events"][0]
    body = answer(sid, event, "INITIAL", "수치 비교", "A", 1e-8, "초")
    assert submit(token, body | {"payload": body["payload"] | {"reason": token}}).status_code == 422
    first = submit(token, body)
    assert first.status_code == 200 and submit(token, body).json() == first.json()
    close(sid)
    assert submit(token, body).status_code == 410
    output = report(sid)
    assert token not in str(output)
    assert output["timeline"][-1]["reason"] == "SESSION_CLOSED"
    assert str(output["timeline"][-1]["task_id"]) == event["task_id"]
