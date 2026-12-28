"""Bounded gateway smoke test. Only the CLI can start a run."""

import asyncio
import json
import re
from time import monotonic
from uuid import UUID, uuid4

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.db import ConfigurationError
from app.demo import make_action
from app.sessions import Rejected, close, create, invite

GATEWAY = "http://gateway:8080"
QUICK = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com")


def progress(**fields):
    print(json.dumps(fields), flush=True)


async def check(client, step, path, *, status=200, error=None, body=None, **options):
    start = monotonic()
    code = None
    passed = False
    try:
        async with asyncio.timeout(12):
            response = await client.request(
                "POST" if body is not None else "GET", path, json=body, **options
            )
            code = response.status_code
            if (
                code != status
                or response.headers.get("content-type", "").split(";")[0].strip().lower()
                != "application/json"
                or "no-store" not in response.headers.get("cache-control", "").lower().split(", ")
            ):
                raise ValueError("Unexpected gateway response")
            data = response.json()
            if not isinstance(data, dict) or (error and data != {"error": error}):
                raise ValueError("Unexpected API response")
            passed = True
            return data
    finally:
        progress(step=step, http=code, http_ok=passed, seconds=round(monotonic() - start, 3))


async def exercise(client, session, summary):
    sid = session["session_id"]
    code = invite(sid, "SIMULATED")["invite_code"]
    join = "/api/v1/sessions/join"
    await check(
        client,
        "other_room",
        join,
        status=403,
        error="OUT_OF_SCOPE",
        body={"invite_code": code, "room_id": str(uuid4())},
    )
    joined = await check(
        client, "join", join, body={"invite_code": code, "room_id": session["room_id"]}
    )
    if joined["session_id"] != sid or joined["next_cursor"] != 0:
        raise ValueError("Unexpected join response")
    client.headers["Authorization"] = "Bearer " + joined["token"]
    history = {}
    previous = result_id = None
    for n in range(6):
        params = {"session_id": sid, "after_id": n, "wait_seconds": 0}
        response = await check(client, f"event_{n}", "/api/v1/events", params=params)
        (event,) = response["events"]
        if response["next_cursor"] != n + 1 or response["status"] != "ACTIVE":
            raise ValueError("Unexpected cursor")
        if n == 0:
            start = monotonic()
            empty = await check(
                client,
                "wait_8s",
                "/api/v1/events",
                params={**params, "after_id": response["next_cursor"], "wait_seconds": 8},
            )
            if (
                monotonic() - start < 7.9
                or empty["events"] != []
                or empty["next_cursor"] != 1
                or empty["status"] != "ACTIVE"
            ):
                raise ValueError("Unexpected wait response")
        action, previous = make_action(sid, n, event, result_id, history, previous)
        receipt = await check(client, f"action_{n}", "/api/v1/actions", body=action)
        if receipt["next_cursor"] != n + 1 or receipt["status"] != (
            "COMPLETED" if n == 5 else "ACCEPTED"
        ):
            raise ValueError("Invalid receipt")
        result_id = str(UUID(receipt["result_id"]))
        summary["p1" if n else "p0"] += 1
    left = await check(
        client,
        "leave",
        "/api/v1/sessions/leave",
        body={"session_id": sid, "last_cursor": 6, "reason": "edge check complete"},
    )
    if left["status"] != "LEFT":
        raise ValueError("Unexpected leave response")
    summary["left"] = True


async def run_check(quick_url: str | None):
    if quick_url is not None and not QUICK.fullmatch(quick_url):
        raise ValueError("Invalid Quick Tunnel address")
    target = "quick" if quick_url else "gateway"
    summary = {
        "target": target,
        "mode": "SIMULATED",
        "p0": 0,
        "p1": 0,
        "left": False,
        "completed": False,
        "closed": False,
    }
    headers = {} if quick_url else {"X-Forwarded-Proto": "https"}
    async with httpx.AsyncClient(
        base_url=quick_url or GATEWAY,
        headers=headers,
        timeout=12,
        follow_redirects=False,
        verify=True,
        trust_env=False,
    ) as client:
        progress(target=target, mode="SIMULATED")
        await check(client, "health_blocked", "/health", status=404, error="NOT_FOUND")
        query = {"session_id": str(uuid4()), "after_id": 0, "wait_seconds": 0}
        await check(
            client, "no_token", "/api/v1/events", params=query, status=401, error="INVALID_TOKEN"
        )
        await check(
            client,
            "bad_token",
            "/api/v1/events",
            params=query,
            status=401,
            error="INVALID_TOKEN",
            headers={"Authorization": "Bearer invalid"},
        )
        session = create("SIMULATED")
        sid = session["session_id"]
        summary["session_id"] = sid
        try:
            progress(session_id=sid, mode="SIMULATED")
            await exercise(client, session, summary)
            summary["completed"] = True
        finally:
            try:
                summary["closed"] = close(sid)["status"] == "CLOSED"
            except ConfigurationError, SQLAlchemyError, Rejected:
                summary["closed"] = False
            if not summary["closed"]:
                summary["manual_close"] = f"/srv/.venv/bin/python -m app.poc close --session {sid}"
            progress(**summary)
            if not summary["closed"]:
                raise ValueError("Session cleanup required")
