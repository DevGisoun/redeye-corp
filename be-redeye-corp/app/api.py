import asyncio
import json
import re
import secrets
from contextlib import contextmanager
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError
from sqlalchemy import text

from app import challenges
from app.db import get_engine
from app.sessions import Rejected, active_session, digest

router = APIRouter(prefix="/api/v1")
Auth = Annotated[str | None, Header(alias="Authorization")]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Join(Body):
    room_id: UUID
    invite_code: StrictStr = Field(min_length=1, max_length=128)


class Action(Body):
    session_id: UUID
    action_id: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    type: StrictStr
    payload: dict


class Leave(Body):
    session_id: UUID
    last_cursor: int = Field(strict=True, ge=0, le=6)
    reason: StrictStr = Field(min_length=1, max_length=120)


class Echo(Body):
    task_id: UUID
    material: dict


def audit(db, participant_id, operation, reason, received, *, action=None, task=None, result=None):
    db.execute(
        text("""
        INSERT INTO audit(participant_id,operation,reason,received_at,action_id,task_id,result_id)
        VALUES (:pid,:op,:reason,:received,:action,:task,:result)
    """),
        {
            "pid": participant_id,
            "op": operation,
            "reason": reason,
            "received": received,
            "action": action,
            "task": task,
            "result": result,
        },
    )


@contextmanager
def exchange(operation, credential, scope, action_id=None, task_id=None):
    """Acquire session before participant. Commit denial metadata without request contents."""
    received = datetime.now(UTC)
    joining = operation == "JOIN"
    pid = None
    failure = None
    with get_engine().begin() as db:
        try:
            if not joining:
                scheme, _, credential = (credential or "").partition(" ")
                if scheme.lower() != "bearer" or not credential or len(credential) > 128:
                    raise Rejected(401, "INVALID_TOKEN")
            field = "invite_hash" if joining else "token_hash"
            params = {"hash": digest(credential)}
            identity = db.execute(
                text(f"SELECT id,session_id FROM participants WHERE {field}=:hash"), params
            ).one_or_none()
            if not identity:
                raise Rejected(401, "INVALID_INVITE" if joining else "INVALID_TOKEN")
            pid = identity.id
            session = active_session(db, identity.session_id)
            participant = db.execute(
                text(f"""
                SELECT * FROM participants WHERE {field}=:hash FOR UPDATE
            """),
                params,
            ).one_or_none()
            if not participant:
                raise Rejected(401, "INVALID_INVITE")
            pid = participant.id
            if scope != (session.room_id if joining else session.id):
                raise Rejected(403, "OUT_OF_SCOPE")
            if participant.revoked_at:
                raise Rejected(401, "REVOKED")
            if joining and participant.joined_at:
                raise Rejected(409, "INVITE_USED")
            if (
                participant.invite_expires if joining else participant.token_expires
            ) <= datetime.now(UTC):
                raise Rejected(401, "INVITE_EXPIRED" if joining else "TOKEN_EXPIRED")
            with db.begin_nested():
                yield db, participant, received
        except Rejected as exc:
            failure = exc
            audit(
                db,
                pid,
                operation,
                exc.code,
                received,
                action=action_id if pid else None,
                task=task_id if pid else None,
            )
    if failure:
        raise failure


def issue(db, pid, number, material, previous=None):
    db.execute(
        text("""
        INSERT INTO tasks (id,participant_id,round,material,previous_result_id)
        VALUES (:id,:pid,:n,:material,:previous)
    """),
        {"id": uuid4(), "pid": pid, "n": number, "material": Jsonb(material), "previous": previous},
    )


@router.post("/sessions/join")
def join(body: Join):
    with exchange("JOIN", body.invite_code, body.room_id) as (db, p, received):
        token = "tok." + secrets.token_urlsafe(32)
        expiry = db.scalar(
            text("""
            UPDATE participants SET joined_at=clock_timestamp(), token_hash=:hash,
                token_expires=clock_timestamp()+interval '30 minutes'
            WHERE id=:id RETURNING token_expires
        """),
            {"id": p.id, "hash": digest(token)},
        )
        issue(
            db,
            p.id,
            0,
            {"text": "디스원 주문 확인", "count": secrets.randbelow(99) + 2, "ok": True},
        )
        audit(db, p.id, "JOIN", "ACCEPTED", received)
        return {"token": token, "expires_at": expiry, "session_id": p.session_id, "next_cursor": 0}


def pending(db, pid):
    return db.execute(
        text("""
        SELECT * FROM tasks WHERE participant_id=:id AND result_id IS NULL
    """),
        {"id": pid},
    ).one_or_none()


def poll(session_id, after_id, auth):
    with exchange("EVENTS", auth, session_id) as (db, p, received):
        task = pending(db, p.id)
        response = {
            "events": [],
            "next_cursor": after_id,
            "status": "ACTIVE" if task else "COMPLETED",
        }
        if not task:
            return response
        cursor = task.round + 1
        if after_id > cursor or (after_id == cursor and not task.first_sent_at):
            raise Rejected(409, "INVALID_CURSOR")
        if after_id < cursor:
            if not task.first_sent_at:
                db.execute(
                    text("UPDATE tasks SET first_sent_at=clock_timestamp() WHERE id=:id"),
                    {"id": task.id},
                )
                audit(db, p.id, "EVENTS", "FIRST_SEND", received, task=task.id)
            response.update(
                events=[
                    {
                        "id": cursor,
                        "task_id": task.id,
                        "round": task.round,
                        "type": "P0_ECHO" if not task.round else "P1_ANSWER",
                        "material": task.material,
                        "previous_result_id": task.previous_result_id,
                    }
                ],
                next_cursor=cursor,
            )
        return response


@router.get("/events")
async def events(
    session_id: UUID,
    after_id: Annotated[int, Query(ge=0, le=6)],
    auth: Auth = None,
    wait_seconds: Annotated[int, Query(ge=0, le=8)] = 0,
):
    deadline = monotonic() + wait_seconds
    while True:
        result = await run_in_threadpool(poll, session_id, after_id, auth)
        remaining = deadline - monotonic()
        if result["events"] or result["status"] == "COMPLETED" or remaining <= 0:
            return result
        await asyncio.sleep(min(0.15, remaining))


def check_content(content):
    if re.search(r"(?:inv|tok)\.[A-Za-z0-9_-]{43}", content) or r"\u0000" in content:
        raise Rejected(422, "INVALID_CONTENT")


def check_answer(task, body):
    if body.type != ("P1_ANSWER" if task.round else "P0_ECHO"):
        raise Rejected(422, "INVALID_TYPE")
    try:
        answer = (challenges.Answer if task.round else Echo).model_validate(body.payload)
    except ValidationError:
        raise Rejected(422, "INVALID_PAYLOAD") from None
    if answer.task_id != task.id:
        raise Rejected(409, "WRONG_TASK")
    if task.round:
        if answer.previous_result_id != task.previous_result_id:
            raise Rejected(409, "WRONG_PREVIOUS_RESULT")
        if (task.round == 1) != (answer.change == "INITIAL"):
            raise Rejected(422, "INVALID_CHANGE")
        return
    echo = answer
    if echo.material.keys() != task.material.keys() or any(
        type(echo.material[k]) is not type(v) or echo.material[k] != v
        for k, v in task.material.items()
    ):
        raise Rejected(422, "ECHO_MISMATCH")


def receipt(number, result):
    return {
        "status": "COMPLETED" if number == 5 else "ACCEPTED",
        "result_id": result,
        "next_cursor": number + 1,
    }


@router.post("/actions")
def actions(body: Action, auth: Auth = None):
    task_id = body.payload.get("task_id")
    try:
        task_id = UUID(task_id) if isinstance(task_id, str) else None
    except ValueError:
        task_id = None
    with exchange("ACTION", auth, body.session_id, body.action_id, task_id) as (db, p, received):
        submitted = body.model_dump(mode="json")
        canonical = json.dumps(submitted, sort_keys=True)
        check_content(canonical)
        fingerprint = digest(canonical)
        previous = db.execute(
            text("""
            SELECT id, round, request_hash, result_id FROM tasks WHERE participant_id=:pid AND action_id=:action
        """),
            {"pid": p.id, "action": body.action_id},
        ).one_or_none()
        if previous:
            # JSONB may normalize numeric notation. Compare before that conversion.
            if previous.request_hash != fingerprint:
                raise Rejected(409, "ACTION_CONFLICT")
            audit(
                db,
                p.id,
                "ACTION",
                "REPLAY",
                received,
                action=body.action_id,
                task=previous.id,
                result=previous.result_id,
            )
            return receipt(previous.round, previous.result_id)
        task = pending(db, p.id)
        if not task:
            raise Rejected(409, "COMPLETED")
        if not task.first_sent_at:
            raise Rejected(409, "NOT_DELIVERED")
        check_answer(task, body)
        result = uuid4()
        db.execute(
            text("""
            UPDATE tasks SET action_id=:action,request_hash=:fingerprint,answer=:answer,result_id=:result,
                received_at=:received,processed_at=clock_timestamp() WHERE id=:id
        """),
            {
                "action": body.action_id,
                "answer": Jsonb(submitted),
                "fingerprint": fingerprint,
                "result": result,
                "received": received,
                "id": task.id,
            },
        )
        audit(
            db,
            p.id,
            "ACTION",
            "ACCEPTED",
            received,
            action=body.action_id,
            task=task.id,
            result=result,
        )
        if task.round < 5:
            number = task.round + 1
            issue(db, p.id, number, challenges.material(db, p.id, number), result)
        return receipt(task.round, result)


@router.post("/sessions/leave")
def leave(body: Leave, auth: Auth = None):
    with exchange("LEAVE", auth, body.session_id) as (db, p, received):
        task = pending(db, p.id)
        check_content(json.dumps(body.reason))
        if body.last_cursor != (task.round if task else 6):
            raise Rejected(409, "INVALID_CURSOR")
        db.execute(
            text("""
            UPDATE participants SET revoked_at=clock_timestamp(),left_at=clock_timestamp(),
                leave_reason=:reason,last_cursor=:cursor WHERE id=:id
        """),
            {"reason": body.reason, "cursor": body.last_cursor, "id": p.id},
        )
        audit(db, p.id, "LEAVE", "ACCEPTED", received)
        return {"status": "LEFT"}
