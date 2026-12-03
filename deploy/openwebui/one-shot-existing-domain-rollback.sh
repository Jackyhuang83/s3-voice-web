#!/usr/bin/env bash
# P3-2 rollback: return EXACT old Caddyfile, no Cloudflare or container restart.
set -Eeuo pipefail
umask 077
fail() { echo "PILOT_ROLLBACK_BLOCKED_$1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail ROOT_REQUIRED
D=/opt/s3-voice-openwebui-pilot
G=s3-voice-webui-gateway
P=s3-voice-openwebui-pilot-open-webui-1
N=s3-voice-ai-edge_front
cd "$D" || fail PILOT_DIR_MISSING
exec 9>.cutover.lock
flock -n 9 || fail ANOTHER_CUTOVER_IN_PROGRESS
[ "$(docker inspect -f '{{.State.Running}}' "$G")" = true ] || fail GATEWAY_DOWN
SRC="$(docker inspect "$G" --format '{{json .Mounts}}' |
python3 -c 'import json,sys;x=[m["Source"] for m in json.load(sys.stdin) if m.get("Type")=="bind" and m.get("Destination")=="/etc/caddy/Caddyfile"];assert len(x)==1;print(x[0])')" ||
fail CADDY_MOUNT_UNKNOWN
[ -f "$SRC" ] && [ ! -L "$SRC" ] || fail CADDY_CONFIG_UNSAFE
B=""
for dir in "$D"/p3-2-rollback.*; do
  if [ -f "$dir/original.Caddyfile" ] && [ -f "$dir/candidate.Caddyfile" ] &&
     cmp -s "$SRC" "$dir/candidate.Caddyfile"; then B="$dir"; break; fi
done
[ -n "$B" ] || fail NO_MATCHING_SAFE_BACKUP
# Official Caddy v2.11+ supports SIGUSR1 file reload with no admin API.
v="$(docker exec "$G" caddy version)" || fail CADDY_VERSION
python3 - "$v" <<'PY' || fail SIGUSR1_UNSUPPORTED
import sys,re
m=re.search(r'v(\d+)\.(\d+)\.(\d+)',sys.argv[1])
assert m and tuple(map(int,m.groups())) >= (2,11,0)
PY
case "$(docker inspect "$G" --format '{{.Path}}')" in
 caddy|/usr/bin/caddy|/usr/local/bin/caddy) ;;
 *) fail CADDY_ENTRYPOINT_UNKNOWN ;;
esac
docker inspect "$G" --format '{{json .Args}}' | python3 -c 'import sys,json
a=json.load(sys.stdin)
assert a and a[0]=="run" and "--resume" not in a
assert (("--config" in a and a[a.index("--config")+1:a.index("--config")+2]==["/etc/caddy/Caddyfile"]) or "--config=/etc/caddy/Caddyfile" in a)
' || fail CADDYFILE_ORIGINAL_CONFIG_UNCONFIRMED
docker exec "$G" sh -c 'test "$(cat /proc/1/comm)" = caddy' || fail NOT_CADDY_PID1

# Validate the mounted original with the official Caddy binary before writing.
# Verify via official stdin-capable Caddy adapter; read-only rootfs is intentional.
docker exec -i -w /etc/caddy "$G" caddy adapt --config - --adapter caddyfile --validate \
  < "$B/original.Caddyfile" >/dev/null 2>&1 ||
fail ORIGINAL_CADDYFILE_INVALID
# Verify the current OLD and NEW routes before changing the gateway.
IP="$(docker inspect "$G" --format '{{(index .NetworkSettings.Networks "s3-voice-ai-edge_front").IPAddress}}')"
[ -n "$IP" ] || fail GATEWAY_IP_UNKNOWN
original_path_status="$(curl -sS --max-time 15 -H "Host: webvoice.cncloudx.com" -o /dev/null -w '%{http_code}' "http://$IP:8080/webui/")" ||
fail LEGACY_PATH_UNREACHABLE
case "$original_path_status" in 200|301|302|303|307|308) ;; *) fail LEGACY_PATH_UNHEALTHY ;; esac
python3 - "$SRC" "$B/original.Caddyfile" <<'PY'
import os,sys
data=open(sys.argv[2],"rb").read()
with open(sys.argv[1],"r+b",buffering=0) as f:
    f.seek(0);f.write(data);f.truncate();os.fsync(f.fileno())
PY
if ! docker kill --signal=SIGUSR1 "$G" >/dev/null; then
  echo PILOT_ROLLBACK_SIGNAL_FAILED >&2
  exit 1
fi
# Since admin API is disabled, verify real legacy behavior before cutting
# the pilot network. Never leave Caddy with a dangling upstream route.
verified=0
for i in $(seq 1 15); do
  root_code="$(curl -sS --max-time 5 -H "Host: webvoice.cncloudx.com" \
    -o /tmp/p3-2-rollback-check.html -w '%{http_code}' "http://$IP:8080/" 2>/dev/null || true)"
  legacy_code="$(curl -sS --max-time 5 -H "Host: webvoice.cncloudx.com" \
    -o /dev/null -w '%{http_code}' "http://$IP:8080/webui/" 2>/dev/null || true)"
  if [ "$legacy_code" = "$original_path_status" ] &&
     ! grep -Eiq 'Open WebUI|/_app/immutable/' /tmp/p3-2-rollback-check.html 2>/dev/null; then
    verified=1; break
  fi
  sleep 1
done
rm -f /tmp/p3-2-rollback-check.html
[ "$verified" = 1 ] || fail SIGNAL_RELOAD_ROLLBACK_UNCONFIRMED_KEEP_PILOT_CONNECTED
if docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
  python3 -c 'import json,sys;d=json.load(sys.stdin);sys.exit(0 if "s3-voice-ai-edge_front" in d else 1)'; then
  docker network disconnect "$N" "$P" || fail PILOT_EDGE_DISCONNECT_FAILED
fi
echo PILOT_LEGACY_CADDYFILE_RESTORED_PASS
echo PILOT_NO_CLOUDFLARE_CHANGE_NO_GATEWAY_RESTART_PASS
