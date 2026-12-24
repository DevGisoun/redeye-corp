import runpy
import subprocess
from pathlib import Path

import pytest


def test_env_file_preservation(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[1] / "db/local_env.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        subprocess, "check_output", lambda *args, **kwargs: "redeye-corp_postgres_data\n"
    )
    path = tmp_path / ".env"
    with pytest.raises(SystemExit, match="Existing volume"):
        runpy.run_path(str(script))
    assert not path.exists()
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: "")
    runpy.run_path(str(script))
    fresh = path.read_bytes()
    assert {line.partition(b"=")[0] for line in fresh.splitlines()} == {
        b"POSTGRES_USER",
        b"POSTGRES_DB",
        b"POSTGRES_PASSWORD",
        b"DB_PASSWORD",
    }
    assert path.stat().st_mode & 0o077 == 0
    original = b"# keep\r\n" + fresh.split(b"DB_PASSWORD=")[0]
    path.write_bytes(original)
    runpy.run_path(str(script))
    updated = path.read_bytes()
    assert updated.startswith(original) and updated.count(b"DB_PASSWORD=") == 1
    runpy.run_path(str(script))
    assert path.read_bytes() == updated
