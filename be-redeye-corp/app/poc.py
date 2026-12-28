"""Local-only operator commands. No management routes are registered in FastAPI."""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import ConfigurationError, get_engine
from app.demo import run_demo
from app.edge import run_check
from app.sessions import AGENTS, Rejected, close, create, invite

KST = timezone(timedelta(hours=9))


def report(session_id):
    with get_engine().connect().execution_options(isolation_level="REPEATABLE READ") as db:
        params = {"sid": session_id}
        session = (
            db.execute(
                text("""
            SELECT id AS session_id,room_id,mode,started_at,closed_at,
                   CASE WHEN closed_at IS NULL THEN 'ACTIVE' ELSE 'CLOSED' END AS status
            FROM sessions WHERE id=:sid
        """),
                params,
            )
            .mappings()
            .one_or_none()
        )
        if not session:
            raise Rejected(404, "UNKNOWN_SESSION")
        participants = []
        for person in db.execute(
            text("""
            SELECT id,agent,joined_at,invite_expires,token_expires,revoked_at,left_at,last_cursor,leave_reason
            FROM participants WHERE session_id=:sid ORDER BY agent
        """),
            params,
        ).mappings():
            tasks = [
                dict(t)
                for t in db.execute(
                    text("""
                SELECT round,round+1 AS event_id,id AS task_id,previous_result_id,material,
                       issued_at,first_sent_at,action_id,answer,result_id,received_at,processed_at
                FROM tasks WHERE participant_id=:pid ORDER BY round
            """),
                    {"pid": person["id"]},
                ).mappings()
            ]
            accepted = [t for t in tasks if t["result_id"]]
            participants.append(
                {
                    **person,
                    "p0": sum(t["round"] == 0 for t in accepted),
                    "p1": sum(t["round"] > 0 for t in accepted),
                    "pending": len(tasks) - len(accepted),
                    "tasks": tasks,
                }
            )
        timeline = [
            dict(row)
            for row in db.execute(
                text("""
            SELECT a.seq,p.agent,a.operation,a.reason,a.action_id,a.task_id,a.result_id,
                   a.received_at,a.recorded_at
            FROM audit a JOIN participants p ON p.id=a.participant_id
            WHERE p.session_id=:sid ORDER BY a.received_at,a.seq
        """),
                params,
            ).mappings()
        ]
    return {
        **session,
        "timezone": "KST",
        "participants": participants,
        "timeline": timeline,
        "unverified": ["자료 실제 열람", "판단 근거의 타당성", "최초 참여 이후 수동 조작 횟수"],
        "notice": "서버 접수 건수만 집계. 모의 실행은 실제 앱 성과 집계 제외",
    }


def serialize(value):
    if isinstance(value, datetime):
        return value.astimezone(KST).isoformat()
    return str(value)


def main():
    parser = argparse.ArgumentParser(description="RedEye P0/P1")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create")
    commands.add_parser("demo")
    edge = commands.add_parser("edge-check", allow_abbrev=False)
    targets = edge.add_mutually_exclusive_group(required=True)
    targets.add_argument("--gateway", action="store_true")
    targets.add_argument("--quick-url", metavar="HTTPS_ORIGIN")
    for name in ("invite", "report", "close"):
        sub = commands.add_parser(name)
        sub.add_argument("--session", type=UUID, required=True)
        if name == "invite":
            sub.add_argument("--agent", choices=AGENTS, required=True)
    args = parser.parse_args()
    try:
        match args.command:
            case "create":
                result = create()
            case "invite":
                result = invite(args.session, args.agent)
            case "report":
                result = report(args.session)
            case "close":
                result = close(args.session)
            case "edge-check":
                asyncio.run(run_check(args.quick_url))
                return
            case "demo":
                result = run_demo()
    except Rejected as exc:
        parser.exit(1, exc.code + "\n")
    except ConfigurationError, SQLAlchemyError:
        parser.exit(1, "Check DB configuration, application role and migration.\n")
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
    ):
        parser.exit(1, "Check failed. Verify the target, HTTP status and response format.\n")
    json.dump(result, sys.stdout, default=serialize, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
