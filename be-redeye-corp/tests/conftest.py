"""PostgreSQL on an isolated Unix socket. Never reuse the development database."""

import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def postgres():
    from app.db import get_engine

    with (
        TemporaryDirectory(prefix="redeye-") as private,
        pytest.MonkeyPatch.context() as env,
    ):
        # Only the child directory is shared with the container's postgres UID.
        sock = Path(private) / "socket"
        sock.mkdir()
        sock.chmod(0o777)
        started = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-d",
                "--network",
                "none",
                "--tmpfs",
                "/var/lib/postgresql",
                "--mount",
                f"type=bind,source={sock},target=/socket",
                "-e",
                "POSTGRES_PASSWORD",
                "-e",
                "POSTGRES_DB=redeye_test",
                "-e",
                "POSTGRES_INITDB_ARGS=--auth=scram-sha-256",
                "postgres:18.7-bookworm",
                "-k",
                "/socket,/var/run/postgresql",
                "-c",
                "listen_addresses=",
            ],
            check=False,
            env={**os.environ, "POSTGRES_PASSWORD": secrets.token_hex(32)},
            text=True,
            capture_output=True,
        )
        if started.returncode:
            pytest.fail(
                "Isolated PostgreSQL requires Docker with a shared Linux temp directory "
                f"for Unix sockets. No development DB fallback. {started.stderr}"
            )
        container = started.stdout.strip()
        try:
            # Ignore the temporary server used by the official image during initdb.
            subprocess.run(
                [
                    "docker",
                    "exec",
                    container,
                    "sh",
                    "-ec",
                    (
                        'until [ "$(cat /proc/1/comm)" = postgres ] && '
                        "pg_isready -q -h /socket -U postgres -d redeye_test; do sleep .1; done"
                    ),
                ],
                timeout=45,
                check=True,
            )
            if not (sock / ".s.PGSQL.5432").is_socket():
                pytest.fail("Docker and the test runner must share the Unix socket directory")
            env.setenv("DB_HOST", str(sock))
            env.setenv("DB_PORT", "5432")
            env.setenv("DB_NAME", "redeye_test")
            env.setenv("DB_USER", "redeye_app")
            env.setenv("DB_PASSWORD", secrets.token_hex(32))
            subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    "-e",
                    "DB_PASSWORD",
                    container,
                    "sh",
                    "-ec",
                    (
                        'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 '
                        "-h /socket -U postgres -d redeye_test"
                    ),
                ],
                input=((ROOT / "db/prepare.sql").read_bytes() + b"\n") * 2,
                check=True,
            )
            get_engine.cache_clear()
            yield
        finally:
            get_engine.cache_clear()
            subprocess.run(["docker", "stop", "--timeout", "3", container], check=True)


@pytest.fixture(scope="session")
def database(postgres):
    for _ in range(2):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)
