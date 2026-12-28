"""Run via python - in an isolated network with aliases api (here) and gateway."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from time import monotonic, sleep

ROOT = "/api/v1"
JOIN = ROOT + "/sessions/join"
EVENTS = ROOT + "/events"
ACTIONS = ROOT + "/actions"
LEAVE = ROOT + "/sessions/leave"
AUTH = "Bearer REDEYE_CANARY_TOKEN"
JSON = "application/json; charset=utf-8"
INVALID = b'{"error":"INVALID_TOKEN"}'
APP_TOKENS = [f"{AUTH}_{i}" for i in range(4)]
EMPTY = b'{"events":[],"next_cursor":1}'
EARLY = b'{"events":[{"id":2}],"next_cursor":2}'
received = []
release = Event()


class MockAPI(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Do not emit raw requests, even on errors.

    def handle_request(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        received.append((self.command, self.path, self.headers, body))
        token = self.headers.get("Authorization")
        invalid = self.path != JOIN and token not in [AUTH, *APP_TOKENS]
        response = INVALID if invalid else b'{"ok":true}'
        if "REDEYE_CANARY_EMPTY" in self.path:
            sleep(8)
            response = EMPTY
        elif "REDEYE_CANARY_EARLY" in self.path:
            sleep(0.25)
            response = EARLY
        elif "REDEYE_CANARY_TIMEOUT" in self.path:
            sleep(11)
            return
        elif "REDEYE_CANARY_HOLD" in self.path:
            release.wait(timeout=6)
        elif token in APP_TOKENS:
            response = f'{{"agent":{APP_TOKENS.index(token)}}}'.encode()
        self.send_response(401 if invalid else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    do_GET = do_POST = do_HEAD = do_OPTIONS = do_PUT = do_DELETE = handle_request


def send(method, path, body=b"", *, proto="https", auth=AUTH, content_type=JSON):
    headers = {"X-Agent-Id": "REDEYE_CANARY_AGENT"}
    if proto:
        headers["X-Forwarded-Proto"] = proto
    if auth:
        headers["Authorization"] = auth
    if body and content_type:
        headers["Content-Type"] = content_type
    client = HTTPConnection("gateway", 8080, timeout=12)
    try:
        client.request(method, path, body=body, headers=headers)
        response = client.getresponse()
        data = response.read()
        assert response.headers.get("Cache-Control") == "no-store", ("cache", response.status)
        return response.status, response.headers, data
    finally:
        client.close()


def allowlist():
    routes = [
        ("POST", JOIN, b'{"room_id":"mock","invite_code":"REDEYE_CANARY_JOIN"}'),
        ("GET", EVENTS + "?session_id=REDEYE_CANARY_QUERY&after_id=1&wait_seconds=0", b""),
        ("POST", ACTIONS, '{"action_id":"REDEYE_CANARY_BODY","text":"한글"}'.encode()),
        ("POST", LEAVE, b'{"last_cursor":6,"reason":"done"}'),
    ]
    for method, path, body in routes:
        auth = None if path == JOIN else AUTH
        status, _, data = send(method, path, body, auth=auth)
        assert status == 200 and data == b'{"ok":true}', ("forward", status)
        forwarded_method, forwarded_path, headers, forwarded_body = received[-1]
        assert (forwarded_method, forwarded_path, forwarded_body) == (method, path, body)
        assert headers.get("Authorization") == auth and "X-Agent-Id" not in headers
        if body:
            assert headers.get("Content-Type") == JSON
    for token in (None, "Bearer REDEYE_CANARY_BAD"):
        status, _, data = send("GET", EVENTS, auth=token)
        assert status == 401 and data == INVALID
    assert len(received) == 6

    denied = 0
    for method, path, _ in routes:
        path = path.partition("?")[0]
        for wrong in ("HEAD", "OPTIONS", "GET" if method == "POST" else "POST"):
            assert send(wrong, path)[0] == 404, ("method", wrong, path)
            denied += 1
        for suffix in ("/", "/extra"):
            assert send(method, path + suffix)[0] == 404, ("suffix", path, suffix)
            denied += 1
    for path in (
        "/",
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/admin",
        ROOT + "/sessions",
        ROOT + "/unknown?session_id=REDEYE_CANARY_BLOCKED",
        ROOT + "//events",
        ROOT + "/./events",
        ROOT + "/%65vents",
        ROOT + "/extra/../events",
        ROOT + "%2Fevents",
        ROOT + "/Events",
    ):
        assert send("GET", path)[0] == 404, ("path", path)
        denied += 1
    for proto in (None, "http", "https,http"):
        assert send("GET", EVENTS, proto=proto)[0] == 403
        denied += 1
    assert len(received) == 6, "blocked request reached mock API"
    print(f"Gateway allowlist OK: 4 routes, 2 API auth errors, {denied} blocked")


def body_limits():
    for path, limit in [(JOIN, 8192), (LEAVE, 8192), (ACTIONS, 65536)]:
        before = len(received)
        payload = b'{"value":"REDEYE_CANARY_BODY"}'.ljust(limit)
        assert send("POST", path, payload, content_type="application/json")[0] == 200
        assert received[-1][3] == payload
        assert send("POST", path, payload + b" ")[0] == 413
        for media in ("text/plain", None, "application/jsonp"):
            assert send("POST", path, payload, content_type=media)[0] == 415
        assert len(received) == before + 1, "rejected body reached mock API"
    print("Body limits OK: exact limits forwarded, oversize 413, wrong media 415")


def polls():
    before = len(received)
    path = EVENTS + "?session_id=REDEYE_CANARY_EMPTY&after_id=1&wait_seconds=8"
    start = monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(send, "GET", path) for _ in range(4)]
        for future in pending:
            status, _, data = future.result()
            assert status == 200 and data == EMPTY
    elapsed = monotonic() - start
    assert 8 <= elapsed < 12
    start = monotonic()
    status, _, data = send("GET", path.replace("EMPTY", "EARLY"))
    early = monotonic() - start
    assert status == 200 and data == EARLY and early < 8
    assert len(received) == before + 5
    print(f"Polling OK: 4 empty in {elapsed:.2f}s, early event in {early:.2f}s")


def four_apps():
    def flow(index):
        token = APP_TOKENS[index]
        expected = f'{{"agent":{index}}}'.encode()
        assert send("POST", JOIN, b'{"invite_code":"REDEYE_CANARY_APP"}', auth=None)[0] == 200
        for cursor in range(6):
            path = EVENTS + f"?session_id=REDEYE_CANARY_APP&after_id={cursor}"
            status, _, data = send("GET", path, auth=token)
            assert status == 200 and data == expected
            payload = f'{{"action_id":"REDEYE_CANARY_APP_{index}_{cursor}"}}'.encode()
            status, _, data = send("POST", ACTIONS, payload, auth=token)
            assert status == 200 and data == expected
        assert send("POST", LEAVE, b'{"last_cursor":6}', auth=token)[0] == 200

    before = len(received)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(flow, range(4)))
    assert len(received) == before + 56
    print("Proxy mock exchange OK: 4 clients, 56 upstream requests")


def timeout():
    before = len(received)
    start = monotonic()
    status, _, _ = send("GET", EVENTS + "?session_id=REDEYE_CANARY_TIMEOUT")
    elapsed = monotonic() - start
    assert status == 504 and 9.9 <= elapsed < 12
    assert len(received) == before + 1
    print(f"Read timeout OK: 504 in {elapsed:.2f}s, no upstream retry")


def concurrency():
    before = len(received)
    with ThreadPoolExecutor(max_workers=12) as pool:
        try:
            pending = [
                pool.submit(send, "GET", EVENTS + "?session_id=REDEYE_CANARY_HOLD")
                for _ in range(12)
            ]
            deadline = monotonic() + 4
            while len(received) < before + 12:
                assert monotonic() < deadline, "12 active requests not admitted"
                sleep(0.01)
            assert send("GET", EVENTS + "?session_id=REDEYE_CANARY_OVER")[0] == 429
        finally:
            release.set()
        assert all(f.result()[0] == 200 for f in pending)
    assert len(received) == before + 12
    print("Concurrency OK: 12 held, 13th blocked")


def rate_limits():
    for method, path, payload, burst, rate in [
        ("POST", JOIN, b'{"invite_code":"REDEYE_CANARY_RATE"}', 8, 1),
        ("GET", EVENTS + "?session_id=REDEYE_CANARY_RATE", b"", 64, 12),
    ]:
        before = len(received)
        start = monotonic()
        statuses = [send(method, path, payload)[0] for _ in range(burst * 3 // 2)]
        elapsed = monotonic() - start
        assert set(statuses) == {200, 429}, ("rate statuses", burst, set(statuses))
        assert statuses.index(429) >= burst + 1
        assert statuses.count(200) <= burst + 1 + int(elapsed * rate + 0.05)
        assert len(received) == before + statuses.count(200)
        sleep(1.1)
        assert send(method, path, payload)[0] == 200
        print(f"Rate limit OK: {rate}/s, burst {burst}, 429 and recovery")
        sleep(0.25)  # The successful join also used the global rate bucket.


if __name__ == "__main__":
    ThreadingHTTPServer.request_queue_size = 32
    with ThreadingHTTPServer(("0.0.0.0", 8000), MockAPI) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            allowlist()
            body_limits()
            polls()
            four_apps()
            timeout()  # Refill the request buckets before testing concurrent connections.
            concurrency()
            sleep(1.2)
            rate_limits()
        finally:
            server.shutdown()
