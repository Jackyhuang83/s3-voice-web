#!/usr/bin/env python3
"""CI ONLY: original WebUI Auth + official Caddy + synthetic WS 101/403.
Never connects to a production endpoint. No private credentials or audio.
This is test infrastructure, not an auth service or product WS server.
"""
import base64
import hashlib
import http.client
import http.cookies
import importlib.util
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

source_dir = pathlib.Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location("pinned_legacy_auth", source_dir / "webui_auth.py")
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)

ORIGIN = "https://voice.example.test"
GATE = "CI_ONLY_FAKE_EDGE_KEY_" + "s" * 40
DEVICE = "02:00:00:00:00:01"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
TOKEN = "CI_ONLY_FAKE_OTA_TOKEN"
AUTH_CODE = "Bearer " + TOKEN
UPSTREAM_PATH = "/xiaozhi/v1/"
IMAGE = "caddy:2.11.7-alpine"

class OTAResponse:
    status = 200
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, n):
        assert n <= 32769
        return json.dumps({"websocket": {"token": TOKEN}}).encode("utf-8")

class FakeOTAOpener:
    calls = 0
    def open(self, request, timeout=0):
        assert request.full_url == "http://127.0.0.1:18003/xiaozhi/ota/"
        assert request.get_method() == "POST"
        self.calls += 1
        return OTAResponse()

class DummyWS(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *_):
        pass
    def do_GET(self):
        self.server.requests += 1
        h = self.headers
        # Only CI-owned synthetic paths are logged; no real URLs, tokens or requests.
        self.server.observed_synthetic_path = self.path[:95]
        conditions = {
            "path": self.path == UPSTREAM_PATH,
            "authorization": h.get("Authorization") == AUTH_CODE,
            "device": h.get("Device-Id") == DEVICE,
            "client": h.get("Client-Id") == CLIENT,
            "privileged_headers_stripped": not any(h.get(k) for k in (
                "Cookie", "Origin", "X-S3-WS-Authorization", "X-S3-WS-Device",
                "X-S3-WS-Client", "X-S3-Gateway-Secret", "X-Forwarded-Uri",
            )),
        }
        trusted = all(conditions.values())
        self.server.failed_checks = sorted(k for k, ok in conditions.items() if not ok)
        if not trusted:
            self.server.denied += 1
            self.send_error(403)
            return
        key = h.get("Sec-WebSocket-Key")
        if h.get("Upgrade", "").lower() != "websocket" or not key:
            self.send_error(403)
            return
        self.server.upgrades += 1
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
        ).digest()).decode("ascii")
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        # A single small synthetic RFC6455 server frame proves 101 routing.
        msg = b'{"type":"hello","session_id":"CI_SYNTHETIC_ONLY"}'
        self.wfile.write(bytes((0x81, len(msg))) + msg)
        self.wfile.flush()
        time.sleep(0.25)

def listen_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def probe(port, *, path="/voice/ws", method="GET", cookie=None, origin=ORIGIN, extra=None):
    headers = {
        "Host": f"127.0.0.1:{port}",
        "Upgrade": "websocket",
        "Connection": "Upgrade",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
    }
    if origin is not None:
        headers["Origin"] = origin
    if cookie is not None:
        headers["Cookie"] = legacy.COOKIE_NAME + "=" + cookie
    headers.update(extra or {})
    raw = (f"{method} {path} HTTP/1.1\r\n" +
           "".join(f"{k}: {v}\r\n" for k, v in headers.items()) +
           "\r\n").encode("ascii")
    with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
        sock.settimeout(4)
        sock.sendall(raw)
        buf = b""
        while b"\r\n\r\n" not in buf:
            part = sock.recv(4096)
            if not part or len(buf) + len(part) > 16384:
                raise AssertionError("invalid HTTP upgrade response")
            buf += part
        head, tail = buf.split(b"\r\n\r\n", 1)
        status = int(head.split(b"\r\n", 1)[0].split()[1])
        if status == 101:
            while b"CI_SYNTHETIC_ONLY" not in tail and len(tail) < 2048:
                part = sock.recv(512)
                if not part:
                    break
                tail += part
            assert b"CI_SYNTHETIC_ONLY" in tail, "missing synthetic WS hello"
        return status

def http_probe(port, path):
    req = ("GET " + path + f" HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n").encode("ascii")
    with socket.create_connection(("127.0.0.1", port), timeout=4) as sock:
        sock.settimeout(4)
        sock.sendall(req)
        result = b""
        while len(result) < 65536:
            try:
                part = sock.recv(4096)
            except socket.timeout:
                break
            if not part:
                break
            result += part
        assert b"\r\n\r\n" in result, "missing HTTP headers"
        head, body = result.split(b"\r\n\r\n", 1)
        status = int(head.split(b"\r\n", 1)[0].split()[1])
        return status, body, head


def auth_api_probe(port, path, *, method="GET", cookie=None,
                   origin=ORIGIN, secret=None):
    # Test the existing original AuthHandler via the EXACT Caddy path alias.
    # Test-only fixed owner credential is never logged or echoed to output.
    headers = {"Accept": "application/json", "Connection": "close"}
    if origin is not None:
        headers["Origin"] = origin
    if cookie is not None:
        headers["Cookie"] = legacy.COOKIE_NAME + "=" + cookie
    body = None
    if secret is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps({"secret": secret}).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        status = r.status
        raw = r.read(8192)
        cookie_header = r.getheader("Set-Cookie", "")
        return status, raw, cookie_header
    finally:
        conn.close()


def main():
    original = pathlib.Path(__file__).with_name("voice-sidecar-candidate.Caddyfile").read_text()
    cfg = legacy.Config({
        "S3_WEBUI_ORIGIN": ORIGIN,
        "S3_WEBUI_OWNER_SECRET": "CI_OWNER_" + "z" * 40,
        "S3_WEBUI_GATE_SECRET": GATE,
        "S3_WEBUI_DEVICE_ID": DEVICE,
        "S3_WEBUI_CLIENT_ID": CLIENT,
        "S3_WEBUI_UPSTREAM_OTA": "http://127.0.0.1:18003/xiaozhi/ota/",
        "S3_WEBUI_BIND": "127.0.0.1",
        "S3_WEBUI_PORT": "19011",
    })
    ota = FakeOTAOpener()
    with patch.object(legacy.urllib.request, "build_opener", return_value=ota):
        with legacy.AuthServer(("127.0.0.1", 0), cfg) as auth, \
             ThreadingHTTPServer(("127.0.0.1", 0), DummyWS) as ws:
            ws.upgrades = 0
            ws.requests = 0
            ws.denied = 0
            ws.failed_checks = []
            ws.observed_synthetic_path = ""
            at = threading.Thread(target=auth.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            wt = threading.Thread(target=ws.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            at.start()
            wt.start()
            edge_port = listen_port()
            # Test the EXACT same Caddyfile bytes as the opt-in sidecar.
            # Caddy's native env substitution supplies only synthetic data.
            candidate = original
            assert all(marker in candidate for marker in (
                "{$VOICE_LISTEN_ADDR}", "{$VOICE_AUTH_UPSTREAM}",
                "{$VOICE_WS_UPSTREAM}", "{$S3_WEBUI_GATE_SECRET}",
                "{$VOICE_STATIC_ROOT}"))
            proc = None
            try:
                with tempfile.TemporaryDirectory(prefix="ci-caddy-") as scratch:
                    root = pathlib.Path(scratch)
                    root.chmod(0o755)
                    conf = root / "Caddyfile"
                    conf.write_text(candidate)
                    conf.chmod(0o644)
                    static_root = root / "static"
                    static_root.mkdir(mode=0o755)
                    # run-isolated-voice-ws-gate.sh uses umask 077, so mkdir's
                    # requested mode is masked to 0700 unless fixed explicitly.
                    # These are synthetic PUBLIC test assets; Caddy runs nonroot.
                    static_root.chmod(0o755)
                    (static_root / "index.html").write_text("CI_PUBLIC_VOICE_STATIC_ONLY", encoding="utf-8")
                    (static_root / "style.css").write_text("/* CI_PUBLIC_ONLY */", encoding="utf-8")
                    for file in static_root.iterdir():
                        file.chmod(0o644)
                    common = [
                        "docker", "run", "--rm", "--network=host", "--read-only",
                        # Official caddy binary includes a file capability for ports <1024.
                        # cap-drop=ALL/no-new-privileges makes even high-port exec fail (EPERM).
                        # Match opt-in Compose capability bounding set, nonroot UID and read-only mount.
                        "--user=1000:1000",
                        "--cap-drop=ALL", "--cap-add=NET_BIND_SERVICE",
                        "--security-opt=no-new-privileges",
                        "--tmpfs=/tmp:rw,nosuid,size=8m",
                        "-e", "XDG_DATA_HOME=/tmp", "-e", "XDG_CONFIG_HOME=/tmp",
                        "-e", f"VOICE_LISTEN_ADDR=http://127.0.0.1:{edge_port}",
                        "-e", f"VOICE_AUTH_UPSTREAM=127.0.0.1:{auth.server_port}",
                        "-e", f"VOICE_WS_UPSTREAM=127.0.0.1:{ws.server_port}",
                        "-e", f"S3_WEBUI_GATE_SECRET={GATE}",
                        "-e", "VOICE_STATIC_ROOT=/srv/voice",
                        "--mount", f"type=bind,source={conf},target=/etc/caddy/Caddyfile,readonly",
                        "--mount", f"type=bind,source={static_root},target=/srv/voice,readonly",
                        IMAGE, "caddy",
                    ]
                    # Validate the original synthetic mounted files as the
                    # same unprivileged UID used by the actual Caddy test.
                    readable = subprocess.run([
                        "docker", "run", "--rm", "--read-only",
                        "--user=1000:1000",
                        "--cap-drop=ALL", "--cap-add=NET_BIND_SERVICE",
                        "--security-opt=no-new-privileges",
                        "--mount", f"type=bind,source={static_root},target=/srv/voice,readonly",
                        "--entrypoint", "/bin/sh", IMAGE, "-c",
                        "id; ls -ld /srv /srv/voice; ls -la /srv/voice; test -r /srv/voice/index.html && test -r /srv/voice/style.css"
                    ], check=False, capture_output=True, text=True, timeout=20)
                    assert readable.returncode == 0, ("CI fixture mount inaccessible to Caddy UID; exit=" + str(readable.returncode) + " stderr=" + repr(readable.stderr[-500:]) + " stdout=" + repr(readable.stdout[-800:]))
                    adapted = subprocess.run(
                        common + ["adapt", "--config", "/etc/caddy/Caddyfile",
                                  "--adapter", "caddyfile"],
                        check=False, capture_output=True, text=True, timeout=20)
                    assert adapted.returncode == 0, "candidate adapt failed"
                    adapted_data = json.loads(adapted.stdout)
                    adapted_json = json.dumps(adapted_data)
                    assert "/srv/voice" in adapted_json and "file_server" in adapted_json, (
                        "candidate config does not resolve explicit file root")
                    ver = subprocess.run(["docker", "run", "--rm", IMAGE, "caddy", "version"],
                                         check=False, text=True, capture_output=True, timeout=30)
                    if ver.returncode:
                        # Logs contain synthetic CI image/runtime diagnostics only.
                        raise AssertionError("official Caddy version smoke failed: " + ver.stderr[-900:])
                    assert "2.11.7" in ver.stdout, "unexpected Caddy image version"
                    validation = subprocess.run(common + [
                        "validate", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile",
                    ], text=True, capture_output=True, timeout=35)
                    assert validation.returncode == 0, "isolated Caddyfile validation failed: " + validation.stderr[-900:]
                    with (root / "caddy-runtime.log").open("wb") as private_log:
                        proc = subprocess.Popen(common + [
                            "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile",
                        ], stdout=private_log, stderr=subprocess.STDOUT)
                        for _ in range(100):
                            if proc.poll() is not None:
                                raise AssertionError("isolated Caddy candidate failed to start")
                            try:
                                with socket.create_connection(("127.0.0.1", edge_port), timeout=0.1):
                                    break
                            except (ConnectionRefusedError, TimeoutError, OSError):
                                time.sleep(0.08)
                        else:
                            raise AssertionError("isolated Caddy candidate did not listen")
                        session_a = auth.state.issue()
                        session_b = auth.state.issue()
                        assert session_a and session_b and session_a != session_b
                        negative = [
                            dict(),  # no Cookie
                            dict(cookie="CI_NOT_AN_ACTIVE_SESSION"),
                            # Open WebUI's native login cookie is NOT the
                            # existing legacy __Host-s3voice session.
                            dict(extra={"Cookie": "token=CI_FAKE_OPENWEBUI_JWT"}),
                            dict(extra={"Cookie": "owui-session=CI_FAKE_OPENWEBUI_SESSION"}),
                            # Cloudflare Access cookies/headers alone also
                            # do not satisfy the existing owner Auth service.
                            dict(extra={"Cookie": "CF_Authorization=CI_FAKE_ACCESS_JWT"}),
                            dict(extra={"Cf-Access-Jwt-Assertion": "CI_FAKE_ACCESS_JWT"}),
                            dict(cookie=session_a, origin=None),
                            dict(cookie=session_a, origin="https://hostile.example.test"),
                            dict(cookie=session_a, method="POST"),
                            dict(cookie=session_a, path="/webui/ws"),
                            # /voice/ws/ is never a WebSocket path; file_server
                            # returns a 404, NOT a 101 nor an OTA request.

                            dict(cookie="CI_NOT_AN_ACTIVE_SESSION", extra={
                                "Authorization": "Bearer attacker",
                                "Device-Id": "ff:ff:ff:ff:ff:ff",
                                "Client-Id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
                                "X-S3-Gateway-Secret": GATE,
                                "X-Forwarded-Uri": "/webui/ws",
                            }),
                        ]
                        for params in negative:
                            assert probe(edge_port, **params) == 403, "expected pre-101 HTTP 403"
                        # Wrong trailing slash is outside exact WS match:
                        assert probe(edge_port, cookie=session_a, path="/voice/ws/") in (403, 404)
                        assert ota.calls == 0 and ws.upgrades == 0, "denied requests reached upstream"
                        static_response = http_probe(edge_port, "/voice/")
                        indexed_response = http_probe(edge_port, "/voice/index.html")
                        css_response = http_probe(edge_port, "/voice/style.css")
                        assert static_response[0] == 200, (
                            "synthetic static directory status=" + str(static_response[0]) +
                            " index_file_status=" + str(indexed_response[0]) +
                            " css_file_status=" + str(css_response[0]) +
                            " response_head=" + repr(static_response[2][:300]))
                        assert b"CI_PUBLIC_VOICE_STATIC_ONLY" in static_response[1], (
                            "synthetic static fixture unexpected: status=" + str(static_response[0]) +
                            " payload=" + repr(static_response[1][:250]) + " synthetic_headers=" + repr(static_response[2][:300]))
                        assert http_probe(edge_port, "/voice/style.css")[0] == 200
                        assert http_probe(edge_port, "/webui/")[0] == 403
                        assert http_probe(edge_port, "/")[0] == 403
                        assert http_probe(edge_port, "/xiaozhi/v1/")[0] == 403
                        assert http_probe(edge_port, "/voice/ws/")[0] in (403, 404)
                        assert ota.calls == 0 and ws.upgrades == 0, "static assets must never reach OTA/WS"
                        injected = {
                            "Authorization": "Bearer INJECTED_FROM_CLIENT",
                            "Device-Id": "cc:cc:cc:cc:cc:cc",
                            "Client-Id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
                            "X-S3-WS-Authorization": "Bearer SPOOFED",
                            "X-S3-WS-Device": "dd:dd:dd:dd:dd:dd",
                            "X-S3-WS-Client": "cccccccc-cccc-cccc-cccc-cccccccccccc",
                            "X-S3-Gateway-Secret": "untrusted-client-key",
                            "X-Forwarded-Uri": "/already-authorized",
                        }
                        good_status = probe(edge_port, cookie=session_a, extra=injected)
                        assert good_status == 101, (
                            "authorized synthetic 101 not proven: HTTP=" + str(good_status) +
                            " OTA_calls=" + str(ota.calls) +
                            " WS_requests=" + str(ws.requests) +
                            " WS_denied=" + str(ws.denied) +
                            " WS_upgrades=" + str(ws.upgrades) +
                            " failed_checks=" + ",".join(ws.failed_checks) +
                            " synthetic_upstream_path=" + ws.observed_synthetic_path
                        )
                        assert ota.calls == 1 and ws.upgrades == 1
                        # A separate valid session works, without claiming cross-browser identity binding.
                        assert probe(edge_port, cookie=session_b) == 101
                        auth.state.revoke(session_a)
                        assert probe(edge_port, cookie=session_a) == 403
                        auth.state.revoke(session_b)
                        assert probe(edge_port, cookie=session_b) == 403
                        assert ota.calls == 2 and ws.upgrades == 2
                        # Complete owner login round-trip through NEW /voice/api
                        # aliases into the UNMODIFIED old Auth. No new server.
                        status, raw, _ = auth_api_probe(edge_port, "/voice/api/session")
                        assert status == 200 and json.loads(raw) == {"authenticated": False}
                        status, _, _ = auth_api_probe(
                            edge_port, "/voice/api/login", method="POST",
                            origin=None, secret=cfg.owner_secret)
                        assert status == 403, "missing Origin must fail before login"
                        status, _, _ = auth_api_probe(
                            edge_port, "/voice/api/login", method="POST",
                            secret="CI_WRONG_OWNER_CREDENTIAL")
                        assert status == 401, "incorrect legacy owner secret must fail"
                        status, raw, set_cookie = auth_api_probe(
                            edge_port, "/voice/api/login", method="POST",
                            secret=cfg.owner_secret)
                        assert status == 200 and json.loads(raw) == {"authenticated": True}
                        jar = http.cookies.SimpleCookie()
                        jar.load(set_cookie)
                        assert legacy.COOKIE_NAME in jar, "original owner Secure cookie missing"
                        assert "Secure" in set_cookie and "HttpOnly" in set_cookie
                        owner_cookie = jar[legacy.COOKIE_NAME].value
                        status, raw, _ = auth_api_probe(
                            edge_port, "/voice/api/session", cookie=owner_cookie)
                        assert status == 200 and json.loads(raw) == {"authenticated": True}
                        assert probe(edge_port, cookie=owner_cookie) == 101
                        status, raw, _ = auth_api_probe(
                            edge_port, "/voice/api/logout", method="POST",
                            cookie=owner_cookie)
                        assert status == 200 and json.loads(raw) == {"authenticated": False}
                        assert probe(edge_port, cookie=owner_cookie) == 403
                        status, raw, _ = auth_api_probe(
                            edge_port, "/voice/api/session", cookie=owner_cookie)
                        assert status == 200 and json.loads(raw) == {"authenticated": False}
                        assert ota.calls == 3 and ws.upgrades == 3
                        assert proc.poll() is None, "Caddy candidate terminated unexpectedly"
                        print("VOICE_P2_1_ISOLATED_CADDY_V2_11_7_CONFIG_VALID_PASS")
                        print("VOICE_P2_1_EXACT_DELIVERABLE_CANDIDATE_STATIC_AND_PATH_DENY_PASS")
                        print("VOICE_P2_1_PRE_101_ANONYMOUS_WRONG_ORIGIN_PATH_METHOD_403_PASS")
                        print("VOICE_P2_1_HEADER_SPOOFING_DROPPED_BEFORE_UPSTREAM_PASS")
                        print("VOICE_P2_1_LEGACY_AUTH_TO_SYNTHETIC_WS_101_HELLO_PASS")
                        print("VOICE_P2_1_LOGOUT_RECONNECT_403_PASS")
                        print("VOICE_P2_1_EXISTING_OWNER_LOGIN_SESSION_COOKIE_LOGOUT_ROUNDTRIP_PASS")
                        print("VOICE_P2_1_NATIVE_OPENWEBUI_AND_ACCESS_COOKIE_NOT_LEGACY_AUTH_PASS")
                        print("VOICE_P2_1_CROSS_BROWSER_COOKIE_BINDING_NOT_PROVEN")
                        print("VOICE_P2_1_LIVE_CADDY_AUTH_CLOUDFLARE_UNVERIFIED")
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                auth.shutdown()
                ws.shutdown()
                at.join(timeout=3)
                wt.join(timeout=3)

if __name__ == "__main__":
    main()
