import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("profile", "optional"),
    [
        (None, set()),
        ("edge", {"gateway"}),
        ("quick", {"cloudflared"}),
        ("*", {"gateway", "cloudflared"}),
    ],
)
def test_profiles(profile, optional):
    command = ["docker", "compose", "--env-file", "/dev/null", "-f", "docker-compose.yml"]
    if profile:
        command += ["--profile", profile]
    env = os.environ.copy()
    env.pop("COMPOSE_PROFILES", None)
    for key in ("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD", "DB_PASSWORD"):
        env[key] = "test-only"
    rendered = subprocess.check_output(command + ["config", "--format", "json"], env=env, cwd=ROOT)
    config = json.loads(rendered)
    services = config["services"]
    assert set(services) == {"db", "api"} | optional
    assert set(services["db"]["networks"]) == {"default"} and not services["db"].get("ports")
    assert services["db"]["volumes"][0]["source"] == "postgres_data"
    assert set(services["api"]["networks"]) == {"default", "poc_upstream"}
    assert config["networks"]["poc_upstream"]["internal"]
    (port,) = services["api"]["ports"]
    assert (port["host_ip"], str(port["published"]), port["target"]) == ("127.0.0.1", "18080", 8000)
    for name in optional:
        service = services[name]
        assert service["restart"] == "no" and service["read_only"]
        assert not any(service.get(k) for k in ("ports", "volumes", "privileged", "network_mode"))
        assert not set(service.get("environment", {})) - {"NO_AUTOUPDATE", "TUNNEL_METRICS"}
        assert not config["networks"]["poc_edge"].get("internal")
    if "gateway" in optional:
        assert set(services["gateway"]["networks"]) == {"poc_edge", "poc_upstream"}
    if "cloudflared" in optional:
        connector = services["cloudflared"]
        assert connector["command"] == ["version"] and connector.get("entrypoint") is None
        assert set(connector["networks"]) == {"poc_edge"}
        assert connector["image"].startswith("cloudflare/cloudflared@sha256:")
        assert connector["logging"]["driver"] == "none"


def test_connector_output_filter():
    url = "https://" + "example-only.trycloudflare.com"
    for banner in ("", f"INF | {url}    |\n"):
        data = f"ERR REDEYE_CANARY before\n{banner}ERR {url}/?q=REDEYE_CANARY\n"
        result = subprocess.run(
            [sys.executable, "gateway/quick_url.py"],
            input=data,
            text=True,
            capture_output=True,
            cwd=ROOT,
            check=False,
        )
        assert "REDEYE_CANARY" not in result.stdout + result.stderr
        assert (result.returncode == 0) == bool(banner)
        assert (url in result.stdout) == bool(banner)
