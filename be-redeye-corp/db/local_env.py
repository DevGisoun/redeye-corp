"""Run from the BE root. Only add missing local credentials, never rotate keys."""

import os
import re
import secrets
import subprocess
from pathlib import Path

path = Path(".env")
subprocess.run(["git", "check-ignore", "-q", ".env"], check=True)
if path.is_symlink():
    raise SystemExit("Refusing .env symlink")
if path.exists():
    data = path.read_bytes()
    for key in (b"POSTGRES_USER", b"POSTGRES_DB", b"POSTGRES_PASSWORD"):
        if not re.search(rb"(?m)^\s*(?:export\s+)?" + key + rb"\s*=", data):
            raise SystemExit("Restore the original .env before proceeding")
    if not re.search(rb"(?m)^\s*(?:export\s+)?DB_PASSWORD\s*=", data):
        with path.open("ab") as f:
            f.write(b"\nDB_PASSWORD=" + secrets.token_hex(32).encode() + b"\n")
else:
    volumes = subprocess.check_output(["docker", "volume", "ls", "-q"], text=True)
    if "redeye-corp_postgres_data" in volumes.splitlines():
        raise SystemExit("Existing volume detected. Restore the original .env")
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"
    ) as f:
        f.write(f"POSTGRES_USER=u_{secrets.token_hex(6)}\n")
        f.write(f"POSTGRES_DB=db_{secrets.token_hex(6)}\n")
        f.write(f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n")
        f.write(f"DB_PASSWORD={secrets.token_hex(32)}\n")
