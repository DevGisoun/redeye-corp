"""Local session management and the shared session/participant lock order."""

import hashlib
import secrets
from uuid import uuid4

from sqlalchemy import text

from app.db import get_engine

AGENTS = ("Pickle", "Cue", "Vooy", "Muse")


class Rejected(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create(mode="REAL"):
    session = {"session_id": str(uuid4()), "room_id": str(uuid4())}
    with get_engine().begin() as db:
        db.execute(
            text("INSERT INTO sessions(id,room_id,mode) VALUES (:session_id,:room_id,:mode)"),
            {**session, "mode": mode},
        )
    return session


def active_session(db, session_id):
    session = db.execute(
        text("SELECT * FROM sessions WHERE id=:id FOR SHARE"), {"id": session_id}
    ).one_or_none()
    if not session:
        raise Rejected(404, "UNKNOWN_SESSION")
    if session.closed_at:
        raise Rejected(410, "SESSION_CLOSED")
    return session


def invite(session_id, agent):
    code = "inv." + secrets.token_urlsafe(32)
    with get_engine().begin() as db:
        session = active_session(db, session_id)
        if agent not in (AGENTS if session.mode == "REAL" else ("SIMULATED",)):
            raise Rejected(403, "INVALID_AGENT")
        expires = db.scalar(
            text("""
            INSERT INTO participants(id,session_id,agent,invite_hash,invite_expires)
            VALUES (:id,:session,:agent,:hash,clock_timestamp()+interval '10 minutes')
            ON CONFLICT(session_id,agent) DO UPDATE
            SET invite_hash=excluded.invite_hash,invite_expires=excluded.invite_expires
            WHERE participants.joined_at IS NULL AND participants.revoked_at IS NULL
            RETURNING invite_expires
        """),
            {"id": uuid4(), "session": session.id, "agent": agent, "hash": digest(code)},
        )
        if not expires:
            raise Rejected(409, "ALREADY_JOINED")
    return {"invite_code": code, "expires_at": expires.isoformat()}


def close(session_id):
    with get_engine().begin() as db:
        closed = db.scalar(
            text("""
            UPDATE sessions SET closed_at=coalesce(closed_at,clock_timestamp())
            WHERE id=:id RETURNING closed_at
        """),
            {"id": session_id},
        )
        if not closed:
            raise Rejected(404, "UNKNOWN_SESSION")
        db.execute(
            text("""
            UPDATE participants SET revoked_at=:closed
            WHERE session_id=:id AND revoked_at IS NULL
        """),
            {"id": session_id, "closed": closed},
        )
    return {"status": "CLOSED", "closed_at": closed.isoformat()}
