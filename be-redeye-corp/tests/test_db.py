import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db import ConfigurationError, get_engine
from app.main import app


def test_unconfigured(monkeypatch):
    get_engine.cache_clear()
    monkeypatch.setenv("DB_PASSWORD", "never-echo-this")
    monkeypatch.delenv("DB_NAME", raising=False)
    with pytest.raises(ConfigurationError, match="^Invalid application DB configuration$"):
        get_engine()

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            health = await client.get("/health")
            assert health.status_code == 200 and health.json() == {"status": "ok"}

    asyncio.run(check())


def test_storage(database):
    engine = get_engine()
    session = uuid4()
    with engine.begin() as db:
        assert db.execute(text("SELECT current_user, current_schema()")).one() == (
            "redeye_app",
            "poc",
        )
        assert not db.scalar(
            text(
                "SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user"
            )
        )
        db.execute(
            text("INSERT INTO sessions (id,room_id,mode) VALUES (:id,gen_random_uuid(),'REAL')"),
            {"id": session},
        )
        pid = db.scalar(text("SELECT pg_backend_pid()"))
    engine.dispose()
    with engine.connect() as db:
        assert db.scalar(text("SELECT pg_backend_pid()")) != pid
        assert db.scalar(text("SELECT mode FROM sessions WHERE id=:id"), {"id": session}) == "REAL"


def test_sql_authentication(database, monkeypatch):
    get_engine.cache_clear()
    monkeypatch.setenv("DB_PASSWORD", "wrong-password")
    try:
        with pytest.raises(OperationalError):
            get_engine().connect()
    finally:
        get_engine.cache_clear()


def test_api_storage_errors(database, monkeypatch):
    from app import api

    async def check(code):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/sessions/join", json={"room_id": str(uuid4()), "invite_code": "sensitive"}
            )
            assert resp.status_code == 503 and resp.json() == {"error": code}
            assert (await client.get("/health")).json() == {"status": "ok"}

    with get_engine().connect() as conn:
        conn.execute(text("SET LOCAL search_path TO pg_catalog"))
        from contextlib import nullcontext
        from types import SimpleNamespace

        with monkeypatch.context() as patch:
            patch.setattr(
                api, "get_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(conn))
            )
            asyncio.run(check("SCHEMA_NOT_READY"))
    get_engine.cache_clear()
    try:
        monkeypatch.setenv("DB_PASSWORD", "invalid")
        asyncio.run(check("DB_UNAVAILABLE"))
        get_engine.cache_clear()
        monkeypatch.delenv("DB_PASSWORD")
        asyncio.run(check("DB_CONFIG"))
    finally:
        get_engine.cache_clear()
