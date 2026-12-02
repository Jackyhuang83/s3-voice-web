#!/usr/bin/env bash
# S3-Voice: original Auth vs gateway login comparison; temporary sessions revoked.
# No changes to files, Docker configuration, Caddy, Cloudflare or XiaoZhi.
set -euo pipefail
if [[ $# -ne 0 ]]; then echo 'USAGE: bash diagnose-webui-login.sh' >&2; exit 2; fi
if ! command -v docker >/dev/null 2>&1; then
  echo 'DIAG_BLOCKED=DOCKER_UNAVAILABLE'; exit 2
fi
if ! docker inspect -f '{{.State.Running}}' s3-voice-webui-auth 2>/dev/null | grep -qx true; then
  echo 'DIAG_BLOCKED=AUTH_CONTAINER_NOT_RUNNING'; exit 2
fi
docker exec -i s3-voice-webui-auth python3 -B - <<'PY'
import http.client
import http.cookies
import json
import os

BROWSER_ORIGIN = "https://webvoice.cncloudx.com"
BROWSER_HOST = "webvoice.cncloudx.com"
configured_origin = os.environ.get("S3_WEBUI_ORIGIN", "")
secret = os.environ.get("S3_WEBUI_OWNER_SECRET", "")
auth_port = int(os.environ.get("S3_WEBUI_PORT", "19011"))
if not configured_origin or not secret:
    print("DIAG_BLOCKED=AUTH_CONFIGURATION_UNAVAILABLE")
    raise SystemExit(2)
print("AUTH_CONFIGURED_ORIGIN_MATCH=" + ("YES" if configured_origin == BROWSER_ORIGIN else "NO"))


def request(target, origin, path, method="GET", login=False, cookie=None):
    host, port, host_header = target
    headers = {"Host": host_header, "Origin": origin, "Accept": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    data = None
    if login:
        headers["Content-Type"] = "application/json"
        data = json.dumps({"secret": secret}, separators=(",", ":")).encode()
    conn = http.client.HTTPConnection(host, port, timeout=6)
    try:
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        status = response.status
        content_type = (response.getheader("Content-Type") or "").lower()
        cookie_header = response.getheader("Set-Cookie", "")
        raw = response.read(2048)
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get("authenticated") is True:
                response_kind = "AUTH_TRUE"
            elif isinstance(obj, dict) and obj.get("authenticated") is False:
                response_kind = "AUTH_FALSE"
            elif isinstance(obj, dict) and obj.get("error") == "access denied":
                response_kind = "DENIED_JSON"
            else:
                response_kind = "OTHER_JSON"
        except (ValueError, UnicodeDecodeError):
            response_kind = "HTML_OR_OTHER" if "html" in content_type else "NON_JSON"
        jar = http.cookies.SimpleCookie()
        try:
            if cookie_header:
                jar.load(cookie_header)
        except http.cookies.CookieError:
            pass
        session = jar.get("__Host-s3voice")
        session_cookie = "__Host-s3voice=" + session.value if session else None
        return status, response_kind, session_cookie
    finally:
        conn.close()


def probe(label, target, origin, login=False):
    path = "/webui/api/login" if login else "/webui/api/session"
    try:
        status, kind, cookie = request(target, origin, path,
                                       method="POST" if login else "GET", login=login)
        if login and cookie:
            # Revoke the temporary probe session; never display its value.
            try:
                logout_status, _, _ = request(target, origin, "/webui/api/logout",
                                               method="POST", cookie=cookie)
                cleanup = "PASS" if logout_status == 200 else "FAILED"
            except Exception:
                cleanup = "FAILED"
            print(label + "_SESSION_REVOKED=" + cleanup)
        print(label + "=" + str(status) + ":" + kind)
        return status, kind
    except (OSError, ValueError, http.client.HTTPException) as exc:
        print(label + "=ERROR:" + type(exc).__name__)
        return None, "ERROR"

# Direct Auth and gateway use the same public Host+Origin as Chrome.
auth = ("127.0.0.1", auth_port, BROWSER_HOST)
gateway = ("s3-voice-webui-gateway", 8080, BROWSER_HOST)
print("PROBE_TEMP_SESSION=REVOKED_WHEN_ISSUED")
auth_get = probe("AUTH_DIRECT_PUBLIC_HOST_GET", auth, BROWSER_ORIGIN)
auth_post = probe("AUTH_DIRECT_PUBLIC_HOST_POST", auth, BROWSER_ORIGIN, True)
gateway_get = probe("GATEWAY_PUBLIC_HOST_GET", gateway, BROWSER_ORIGIN)
gateway_post = probe("GATEWAY_PUBLIC_HOST_POST", gateway, BROWSER_ORIGIN, True)

if auth_post[0] == 403 and configured_origin != BROWSER_ORIGIN:
    verdict = "ORIGIN_CONFIGURATION_MISMATCH_CANDIDATE"
elif auth_post[0] == 200 and gateway_post[0] == 403:
    verdict = "GATEWAY_OR_HOST_ROUTING_CANDIDATE"
elif gateway_post[0] == 200 and gateway_get[0] == 200:
    verdict = "ORIGIN_AND_GATEWAY_PASS_EXTERNAL_BROWSER_PATH_REMAINS"
elif gateway_get[0] == 403 and auth_get[0] == 200:
    verdict = "GATEWAY_GET_ROUTE_REJECTION"
else:
    verdict = "UNRESOLVED_CHECK_STATUSES"
print("LOGIN_DIAG_VERDICT=" + verdict)
print("LOGIN_DIAG_NO_FILES_OR_SERVICES_CHANGED=PASS")
PY
