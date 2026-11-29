#!/usr/bin/env bash
# P3-2. Official Docker networking + Caddy >=2.11.0 SIGUSR1 config-file reload.
# No admin API required; fail closed if Caddy process/version cannot be proven.
# Preserve existing Cloudflare hostname, Access, Tunnel, 4B and legacy /webui/.
set -Eeuo pipefail
umask 077
fail() { echo "PILOT_BLOCKED_$1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail ROOT_REQUIRED
for cmd in docker curl python3 flock cmp mktemp; do command -v "$cmd" >/dev/null || fail "MISSING_TOOL_$cmd"; done
D=/opt/s3-voice-openwebui-pilot
G=s3-voice-webui-gateway
T=s3-voice-ai-tunnel
P=s3-voice-openwebui-pilot-open-webui-1
N=s3-voice-ai-edge_front
H=webvoice.cncloudx.com
[ -d "$D" ] || fail PILOT_MISSING
cd "$D"
# Previous route failure was diagnosed: Caddy's original 'redir' sorted
# before the new 'handle'. This corrective release must prove exact old
# Caddyfile restoration before any new attempt. Unknown source = hard stop.
exec 9>.cutover.lock
flock -n 9 || fail ALREADY_RUNNING
for c in "$G" "$T" "$P"; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c")" = true ] || fail CONTAINER_DOWN
done
docker network inspect "$N" >/dev/null
docker network connect --help | grep -Fq -- '--gw-priority' || fail DOCKER_GW_PRIORITY_UNAVAILABLE
curl -fsS --max-time 12 http://127.0.0.1:18081/health >/dev/null || fail PILOT_UNHEALTHY
# Never follow Access login redirects or send cookies/credentials.
access_check() {
  local code loc f
  f="$(mktemp)"
  code="$(curl -sS --proto '=https' --connect-timeout 9 --max-time 25 \
    -o /dev/null -D "$f" -w '%{http_code}' "https://$H$1")" || { rm -f "$f"; return 1; }
  loc="$(sed -nE 's/^[Ll]ocation:[[:space:]]*(.*)/\1/p' "$f" | tail -n1 | tr -d '\r')"
  rm -f "$f"
  case "$code" in
    401|403) return 0 ;;
    301|302|303|307|308)
      case "$loc" in *'/cdn-cgi/access/'*|*'.cloudflareaccess.com/'*) return 0 ;; esac ;;
  esac
  return 1
}
for path in / /_app/immutable/ /api/v1/auths/signin /webui/; do
  access_check "$path" || fail EXISTING_ACCESS_NOT_COVERING_ROOT
done
echo PILOT_EXISTING_ACCESS_ROOT_PASS
# The actual mounted Caddyfile must be exactly the running gateway's source.
SRC="$(docker inspect "$G" --format '{{json .Mounts}}' |
python3 -c 'import json,sys; x=[m["Source"] for m in json.load(sys.stdin) if m.get("Type")=="bind" and m.get("Destination")=="/etc/caddy/Caddyfile"]; assert len(x)==1; print(x[0])')" || fail CADDY_BIND_MOUNT_UNKNOWN
[ -f "$SRC" ] && [ ! -L "$SRC" ] || fail CADDY_SOURCE_UNSAFE
# Check that the existing production Caddyfile still exactly matches the
# previously verified rollback snapshot before allowing a corrective update.
python3 - "$D" "$SRC" <<'PY' || fail PREVIOUS_ROLLBACK_SOURCE_MISMATCH
from pathlib import Path
import sys
root,source=map(Path,sys.argv[1:])
snapshots=sorted((p for p in root.glob('p3-2-rollback.*')
    if (p/'original.Caddyfile').is_file() and (p/'candidate.Caddyfile').is_file()),
    key=lambda p:p.stat().st_mtime,reverse=True)
assert snapshots, 'no prior rollback snapshot'
assert source.read_bytes()==(snapshots[0]/'original.Caddyfile').read_bytes(), 'prior source drift'
PY
echo PILOT_PREVIOUS_ROLLBACK_SOURCE_VERIFIED_PASS
docker exec "$G" caddy version >/dev/null || fail NOT_CADDY
B="$(mktemp -d "$D/p3-2-rollback.XXXXXXXX")"
chmod 700 "$B"
cp -p "$SRC" "$B/original.Caddyfile"
chmod 600 "$B/original.Caddyfile"
docker cp "$G:/etc/caddy/Caddyfile" "$B/inside.Caddyfile" >/dev/null
cmp -s "$B/original.Caddyfile" "$B/inside.Caddyfile" || fail CADDY_MOUNT_DRIFT
# Since Caddy's admin API is not listening, use its OFFICIAL >=2.11
# signal-based config reload (not the admin-API-dependent "caddy reload").
# Signals are permitted ONLY if Caddy was started with "caddy run"
# from this exact bind-mounted Caddyfile, without "--resume".
v="$(docker exec "$G" caddy version)" || fail CADDY_VERSION_UNAVAILABLE
python3 - "$v" <<'PY' || fail CADDY_SIGUSR1_VERSION_UNSUPPORTED
import re,sys
m=re.search(r'v(\d+)\.(\d+)\.(\d+)',sys.argv[1])
assert m and tuple(map(int,m.groups())) >= (2,11,0)
PY
case "$(docker inspect "$G" --format '{{.Path}}')" in
  caddy|/usr/bin/caddy|/usr/local/bin/caddy) ;;
  *) fail CADDY_ENTRYPOINT_UNSUPPORTED ;;
esac
docker inspect "$G" --format '{{json .Args}}' |
python3 -c 'import json,sys
args=json.load(sys.stdin)
assert args and args[0]=="run" and "--resume" not in args
assert (("--config" in args and args[args.index("--config")+1:args.index("--config")+2]==["/etc/caddy/Caddyfile"]) or "--config=/etc/caddy/Caddyfile" in args)
assert not any(arg.startswith("--adapter=") and arg!="--adapter=caddyfile" for arg in args)
assert ("--adapter" not in args or args[args.index("--adapter")+1:args.index("--adapter")+2]==["caddyfile"])
' || fail CADDY_NOT_STARTED_WITH_EXACT_CADDYFILE
docker exec "$G" sh -c 'test "$(cat /proc/1/comm)" = caddy' ||
  fail CADDY_NOT_CONTAINER_PID1
echo PILOT_OFFICIAL_CADDY_SIGUSR1_PREFLIGHT_PASS
python3 - "$B/original.Caddyfile" "$B/candidate.Caddyfile" <<'PY'
import re,sys
from pathlib import Path
original=Path(sys.argv[1]).read_text()
lines=original.splitlines(keepends=True)
site=[i for i,line in enumerate(lines) if re.fullmatch(
    r'\s*(?:http://)?(?::8080|0\.0\.0\.0:8080)\s*\{\s*(?:#.*)?\n?',line)]
if len(site)!=1 or '@s3_openwebui_root' in original or '@s3_legacy_root_except_webvoice' in original:
    raise SystemExit("PILOT_BLOCKED_UNRECOGNIZED_OR_ALREADY_PATCHED_SITE")
# Strict surgical mapping of the already-observed original root redirect. Do
# NOT alter any redirects, route blocks, or 4B paths outside this exact case.
pattern=re.compile(
    r'^(?P<indent>[ \t]+)redir[ \t]+(?P<matcher>@[A-Za-z][A-Za-z0-9_-]*|/)[ \t]+'
    r'(?P<dest>/webui/?)(?:[ \t]+(?P<status>302|temporary))?[ \t]*(?:#.*)?$')
matches=[(i,pattern.match(line.rstrip('\r\n'))) for i,line in enumerate(lines)]
matches=[(i,m) for i,m in matches if m]
if len(matches)!=1 or matches[0][0]<=site[0]:
    raise SystemExit("PILOT_BLOCKED_LEGACY_ROOT_REDIRECT_PATTERN_UNPROVEN")
idx,m=matches[0]
# Also prove the redirect is a direct child of THIS :8080 site (not a
# nested /webui, OTA or unrelated host handler). Brace nesting in unknown
# syntax is conservatively rejected rather than guessed.
depth=1
redir_depth=None
site_end=None
for j in range(site[0]+1,len(lines)):
    if j==idx: redir_depth=depth
    line=lines[j].split('#',1)[0]
    depth+=line.count('{')-line.count('}')
    if depth==0:
        site_end=j
        break
    if depth<0: break
if site_end is None or not(site[0]<idx<site_end) or redir_depth!=1:
    raise SystemExit("PILOT_BLOCKED_LEGACY_REDIRECT_NOT_AT_SITE_ROOT")
# Named root matcher must have exactly one effective criterion: path '/'.
# Any complex matcher or other possible semantics is blocked, not guessed.
if m.group('matcher').startswith('@'):
    name=re.escape(m.group('matcher'))
    single=re.findall(r'(?m)^[ \t]*'+name+r'[ \t]+path[ \t]+/[ \t]*(?:#.*)?$',original)
    block=re.findall(r'(?m)^[ \t]*'+name+r'[ \t]*\{[ \t]*\n[ \t]*path[ \t]+/[ \t]*\n[ \t]*\}[ \t]*$',original)
    if len(single)+len(block)!=1:
        raise SystemExit("PILOT_BLOCKED_COMPLEX_LEGACY_REDIRECT_MATCHER")
# Replace only THIS redirect's matcher with one preserving the exact '/' path
# and applying an additional 'not host webvoice.cncloudx.com' restriction.
# Other hostnames still get the prior redirect; /webui/* is untouched.
indent=m.group('indent')
lines[idx]=(indent+'redir @s3_legacy_root_except_webvoice '+
            m.group('dest')+' '+(m.group('status') or '302')+'\n')
insertion='''  @s3_legacy_root_except_webvoice {
    path /
    not host webvoice.cncloudx.com
  }

  @s3_openwebui_root {
    host webvoice.cncloudx.com
    not path /webui /webui/*
  }
  handle @s3_openwebui_root {
    reverse_proxy s3-voice-openwebui-pilot:8080
  }

'''
lines.insert(site[0]+1,insertion)
Path(sys.argv[2]).write_text(''.join(lines))
PY
# Caddy official "adapt --config - --validate" supports stdin. No writes to read-only container rootfs.
docker exec -i -w /etc/caddy "$G" caddy adapt --config - --adapter caddyfile --validate \
  < "$B/candidate.Caddyfile" >/dev/null 2>&1 ||
fail CADDY_STDIN_VALIDATION_FAILED
echo PILOT_OFFICIAL_CADDY_VALIDATION_PASS

ATTACHED=0
RELOADED=0
WRITTEN=0
COMPLETE=0
rollback() {
  local rc=$?
  trap - EXIT
  if [ "$COMPLETE" = 0 ]; then
    local restored=1
    if [ "$WRITTEN" = 1 ]; then
      if ! python3 - "$SRC" "$B/original.Caddyfile" <<'PY'
import os,sys
data=open(sys.argv[2],"rb").read()
with open(sys.argv[1],"r+b",buffering=0) as f:
    f.seek(0);f.write(data);f.truncate();os.fsync(f.fileno())
PY
      then
        restored=0
        echo PILOT_HOST_ROLLBACK_FAILED_KEEP_NETWORK >&2
      fi
    fi
    if [ "$RELOADED" = 1 ]; then
      if ! docker kill --signal=SIGUSR1 "$G" >/dev/null; then
        restored=0
        echo PILOT_CADDY_ROLLBACK_SIGNAL_FAILED >&2
      elif [ "$restored" = 1 ]; then
        # Verify that the OLD Caddy root handler is back before detaching pilot.
        restored=0
        for i in $(seq 1 15); do
          prev_status="$(curl --noproxy '*' -sS --max-time 5 -H "Host: $H" -o "$B/rollback-root.html" -w '%{http_code}' "http://$IP:8080/" 2>/dev/null || true)"
          if [ "$prev_status" = "$oldroot" ] &&
              ! grep -Eiq 'Open WebUI|/_app/immutable/' "$B/rollback-root.html" 2>/dev/null; then
            # A preserved legacy /webui/ status is also required.
            oldcheck="$(curl --noproxy '*' -sS --max-time 5 -H "Host: $H" -o /dev/null -w '%{http_code}' "http://$IP:8080/webui/" 2>/dev/null || true)"
            if [ "$oldcheck" = "$old" ]; then restored=1; break; fi
          fi
          sleep 1
        done
        [ "$restored" = 1 ] || echo PILOT_CADDY_ROLLBACK_UNCONFIRMED_KEEP_NETWORK >&2
      fi
    fi
    if [ "$ATTACHED" = 1 ] && [ "$restored" = 1 ]; then
      docker network disconnect "$N" "$P" >/dev/null 2>&1 || echo PILOT_NETWORK_ROLLBACK_FAILED >&2
    fi
    echo PILOT_CUTOVER_NOT_ACCEPTED_ROLLBACK_ATTEMPTED >&2
  fi
  exit "$rc"
}
trap rollback EXIT
BEFORE="$(docker ps --format '{{.Names}}:{{.ID}}' | sort)"
STABLE="$(docker inspect -f '{{.Id}}:{{.RestartCount}}' "$G" "$T")"
if docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
  python3 -c 'import json,sys; d=json.load(sys.stdin);sys.exit(0 if "s3-voice-ai-edge_front" in d else 1)'
then
  docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
    python3 -c 'import json,sys; d=json.load(sys.stdin);assert "s3-voice-openwebui-pilot" in (d["s3-voice-ai-edge_front"].get("Aliases") or [])' ||
    fail ALREADY_ATTACHED_WITH_WRONG_ALIAS
else
  docker network connect --gw-priority=-1 --alias s3-voice-openwebui-pilot "$N" "$P" ||
    fail DOCKER_NETWORK_CONNECT
  ATTACHED=1
fi
docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
  python3 -c 'import json,sys;d=json.load(sys.stdin);assert "s3-voice-openwebui-pilot_pilot" in d and "s3-voice-ai-edge_front" in d' ||
  fail PILOT_ORIGINAL_NETWORK_LOST
# Probe the actual upstream from INSIDE the existing gateway's network before
# touching the live Caddyfile; host 127.0.0.1 health alone is not sufficient.
docker exec "$G" wget -q -T 12 -O /dev/null "http://s3-voice-openwebui-pilot:8080/health" ||
  fail PILOT_NOT_REACHABLE_FROM_EXISTING_GATEWAY
echo PILOT_GATEWAY_TO_UPSTREAM_HEALTH_PASS
IP="$(docker inspect "$G" --format '{{(index .NetworkSettings.Networks "s3-voice-ai-edge_front").IPAddress}}')"
[ -n "$IP" ] || fail GATEWAY_IP_UNKNOWN
old="$(curl --noproxy '*' -sS --max-time 15 -H "Host: $H" -o /dev/null -w '%{http_code}' "http://$IP:8080/webui/")" ||
fail OLD_WEBUI_ORIGIN_UNREACHABLE
case "$old" in 200|301|302|303|307|308) ;; *) fail OLD_WEBUI_ORIGIN_ERROR ;; esac

# Record original root before changes; do not require a particular old status.
oldroot="$(curl --noproxy '*' -sS --max-time 15 -H "Host: $H" -o /dev/null -w '%{http_code}' "http://$IP:8080/")" ||
fail ORIGINAL_ROOT_ORIGIN_UNREACHABLE

# The file must be written BEFORE sending SIGUSR1; Caddy rereads its
# original --config path (not a separate temporary candidate).
cmp -s "$SRC" "$B/original.Caddyfile" || fail CADDY_HOST_SOURCE_CONCURRENT_EDIT
WRITTEN=1
python3 - "$SRC" "$B/candidate.Caddyfile" <<'PY'
import os,sys
data=open(sys.argv[2],"rb").read()
with open(sys.argv[1],"r+b",buffering=0) as f:
    f.seek(0);f.write(data);f.truncate();os.fsync(f.fileno())
PY
docker cp "$G:/etc/caddy/Caddyfile" "$B/mounted-after.Caddyfile" >/dev/null
cmp -s "$B/candidate.Caddyfile" "$B/mounted-after.Caddyfile" || fail CADDY_PERSISTENCE_DIFFERS
docker exec "$G" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null ||
fail PERSISTENT_CONFIG_INVALID

RELOADED=1
docker kill --signal=SIGUSR1 "$G" >/dev/null || fail CADDY_SIGNAL_RELOAD_FAILED
status=0
for i in $(seq 1 15); do
  status="$(curl --noproxy '*' -sS --max-time 6 -H "Host: $H" -o "$B/new-root.html" -w '%{http_code}' "http://$IP:8080/" 2>/dev/null || true)"
  if [ "$status" = 200 ] && grep -Eiq 'Open WebUI|/_app/immutable/' "$B/new-root.html"; then break; fi
  sleep 1
done
if ! { [ "$status" = 200 ] && grep -Eiq 'Open WebUI|/_app/immutable/' "$B/new-root.html"; }; then
  case "$status" in
    301|302|303|307|308) fail ROOT_STILL_REDIRECTING ;;
    502|503|504) fail UPSTREAM_BAD_GATEWAY ;;
    000|0|"") fail GATEWAY_ORIGIN_UNREACHABLE ;;
    *) fail NEW_ROOT_HTTP_OR_BODY_UNEXPECTED ;;
  esac
fi
newold="$(curl --noproxy '*' -sS --max-time 15 -H "Host: $H" -o /dev/null -w '%{http_code}' "http://$IP:8080/webui/")" ||
fail OLD_WEBUI_LOST
[ "$old" = "$newold" ] || fail OLD_WEBUI_CHANGED
for path in / /_app/immutable/ /api/v1/auths/signin /webui/; do
  access_check "$path" || fail ACCESS_POST_CUTOVER
done
[ "$BEFORE" = "$(docker ps --format '{{.Names}}:{{.ID}}' | sort)" ] || fail DOCKER_RUNNING_SET_CHANGED
[ "$STABLE" = "$(docker inspect -f '{{.Id}}:{{.RestartCount}}' "$G" "$T")" ] ||
fail GATEWAY_OR_TUNNEL_RESTARTED
rm -f "$B/new-root.html" "$B/inside.Caddyfile" "$B/mounted-after.Caddyfile"
COMPLETE=1
echo PILOT_EXISTING_HOSTNAME_ACCESS_REUSED_PASS
echo PILOT_OFFICIAL_OPENWEBUI_ROOT_LIVE_PASS
echo PILOT_OLD_WEBUI_PATH_PRESERVED_PASS
echo PILOT_CADDY_PERSISTED_WITH_BACKUP_PASS
echo PILOT_OLD_TUNNEL_GATEWAY_NO_RESTART_PASS
echo PILOT_BACKUP_PRIVATE_DIR="$B"
echo PILOT_IPHONE_SAFARI_VOICE_AND_SOURCED_CHAT_NOT_YET_VERIFIED
