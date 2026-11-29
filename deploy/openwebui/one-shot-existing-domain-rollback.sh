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
python3 - "$SRC" "$B/original.Caddyfile" <<'PY'
import os,sys
data=open(sys.argv[2],"rb").read()
with open(sys.argv[1],"r+b",buffering=0) as f:
    f.seek(0);f.write(data);f.truncate();os.fsync(f.fileno())
PY
if ! docker exec "$G" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null ||
   ! docker exec "$G" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null; then
  python3 - "$SRC" "$B/candidate.Caddyfile" <<'PY'
import os,sys
data=open(sys.argv[2],"rb").read()
with open(sys.argv[1],"r+b",buffering=0) as f:
    f.seek(0);f.write(data);f.truncate();os.fsync(f.fileno())
PY
  fail CADDY_RELOAD_FAILED_CANDIDATE_FILE_RESTORED
fi
if docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
  python3 -c 'import json,sys;d=json.load(sys.stdin);sys.exit(0 if "s3-voice-ai-edge_front" in d else 1)'; then
  docker network disconnect "$N" "$P" || fail PILOT_EDGE_DISCONNECT_FAILED
fi
echo PILOT_LEGACY_CADDYFILE_RESTORED_PASS
echo PILOT_NO_CLOUDFLARE_CHANGE_NO_GATEWAY_RESTART_PASS
