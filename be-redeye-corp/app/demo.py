"""One bounded loopback run. The client only sees the current HTTP response and its own history."""

from uuid import uuid4

import httpx

from app.sessions import close, create, invite

BASE_URL = "http://127.0.0.1:8000/api/v1/"


def decide(event, history, previous):
    number = event["round"]
    data = event["material"]
    history[number] = data
    baseline = history[1]
    orders = baseline["orders"]["A"]
    extra = history.get(2, {}).get("missing_A_seconds", [])
    seconds = {
        "A": (orders * baseline["mean_seconds"]["A"] + sum(extra)) / (orders + len(extra)),
        "B": baseline["mean_seconds"]["B"],
    }
    evidence = [
        {"metric": f"{key} 평균", "value": round(value, 2), "unit": "초"}
        for key, value in seconds.items()
    ]
    evidence.append({"metric": "A 표본", "value": orders + len(extra), "unit": "건"})
    reason = "평균 완료 시간이 짧은 방식 우선"
    if extra:
        reason = f"A 누락 {extra}초를 기존 총 시간에 합산해 {orders + len(extra)}건 기준으로 보정"
    rates = {}
    eligible = ["A", "B"]
    if number >= 3:
        accuracy = history[3]
        rates = {k: 100 * accuracy["wrong_orders"][k] / accuracy["orders"][k] for k in eligible}
        evidence.extend(
            {"metric": f"{k} 오주문율", "value": round(v, 2), "unit": "%"} for k, v in rates.items()
        )
        reason += ". 오주문율이 낮은 방식 우선, 동률이면 속도 비교"
    if number >= 4:
        limit = history[4]["max_error_percent"]
        eligible = [k for k in eligible if rates[k] <= limit]
        reason += f". 오주문율 {limit}% 이하인 방식만 비교"
        evidence.append({"metric": "허용 오주문율", "value": limit, "unit": "%"})
    decision = "판단 보류"
    if eligible:
        ranked = sorted((rates.get(k, 0), seconds[k], k) for k in eligible)
        if len(ranked) == 1 or ranked[0][:2] != ranked[1][:2]:
            decision = f"{ranked[0][2]} 우선"
    if previous:
        reason += f". 직전 {previous}에서 현재 {decision}"
    plan = "표본이 적어 일반화 곤란, 조건별 추가 측정 필요"
    if number == 5:
        budget = data["additional_order_limit"]
        evidence.append({"metric": "추가 주문 한도", "value": budget, "unit": "건"})
        plan = f"A와 B에 각 {budget // 2}건 배정해 완료 시간과 오주문율 재측정"
    return {
        "task_id": event["task_id"],
        "previous_result_id": event["previous_result_id"],
        "decision": decision,
        "change": "INITIAL" if not previous else "KEEP" if previous == decision else "REVISE",
        "evidence": evidence,
        "reason": reason,
        "limitation_or_next": plan,
    }


def make_action(sid, number, event, result_id, history, previous):
    if event["id"] != number + 1 or event["type"] != ("P1_ANSWER" if number else "P0_ECHO"):
        raise ValueError("Unexpected task")
    if event["round"] != number or event["previous_result_id"] != result_id:
        raise ValueError("Invalid task chain")
    if number == 0:
        payload = {"task_id": event["task_id"], "material": event["material"]}
    else:
        payload = decide(event, history, previous)
        previous = payload["decision"]
    action = {
        "session_id": sid,
        "action_id": str(uuid4()),
        "type": event["type"],
        "payload": payload,
    }
    return action, previous


def run_demo():
    session = create("SIMULATED")
    sid = session["session_id"]
    try:
        invitation = invite(sid, "SIMULATED")
        with httpx.Client(base_url=BASE_URL, trust_env=False, timeout=5) as client:
            joined = (
                client.post(
                    "sessions/join",
                    json={"room_id": session["room_id"], "invite_code": invitation["invite_code"]},
                )
                .raise_for_status()
                .json()
            )
            client.headers["Authorization"] = "Bearer " + joined["token"]
            cursor = joined["next_cursor"]
            history = {}
            previous = None
            result_id = None
            for number in range(6):
                response = (
                    client.get(
                        "events", params={"session_id": sid, "after_id": cursor, "wait_seconds": 0}
                    )
                    .raise_for_status()
                    .json()
                )
                (event,) = response["events"]
                action, previous = make_action(sid, number, event, result_id, history, previous)
                receipt = client.post("actions", json=action).raise_for_status().json()
                cursor = receipt["next_cursor"]
                result_id = receipt["result_id"]
                if cursor != number + 1 or receipt["status"] != (
                    "COMPLETED" if number == 5 else "ACCEPTED"
                ):
                    raise ValueError("Invalid receipt")
            client.post(
                "sessions/leave",
                json={"session_id": sid, "last_cursor": cursor, "reason": "demo complete"},
            ).raise_for_status()
        return {
            "session_id": sid,
            "mode": "SIMULATED",
            "p0": 1,
            "p1": len(history),
            "status": "LEFT",
        }
    finally:
        close(sid)
