#!/usr/bin/env bash
# P3-2 post-failed-cutover READ-ONLY diagnostics. No route writes, signals,
# docker network connect/disconnect, container restarts, or Caddyfile output.
set -Eeuo pipefail
D=/opt/s3-voice-openwebui-pilot
G=s3-voice-webui-gateway
T=s3-voice-ai-tunnel
P=s3-voice-openwebui-pilot-open-webui-1
H=webvoice.cncloudx.com
[ -d "$D" ] || { echo P3_DIAG_PILOT_DIR_MISSING; exit 1; }
for c in "$G" "$T" "$P"; do
  x="$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null || true)"
  [ "$x" = true ] || { echo "P3_DIAG_CONTAINER_NOT_RUNNING_$(printf %s "$c" | tr -c 'A-Za-z0-9' '_')"; exit 1; }
done

SOURCE="$(docker inspect "$G" --format '{{json .Mounts}}' |
  python3 -c 'import json,sys; m=[x["Source"] for x in json.load(sys.stdin) if x.get("Type")=="bind" and x.get("Destination")=="/etc/caddy/Caddyfile"]; assert len(m)==1; print(m[0])')" || {
  echo P3_DIAG_CADDY_BIND_MOUNT_UNKNOWN; exit 1;
}
[ -f "$SOURCE" ] || { echo P3_DIAG_CADDY_SOURCE_MISSING; exit 1; }

python3 - "$D" "$SOURCE" <<'PY'
import hashlib,pathlib,sys
root,source=map(pathlib.Path,sys.argv[1:])
snapshots=[p for p in root.glob('p3-2-rollback.*') if p.is_dir() and (p/'original.Caddyfile').is_file()]
if not snapshots:
    print('P3_DIAG_SNAPSHOT_MISSING')
    raise SystemExit(0)
snapshot=max(snapshots,key=lambda p:p.stat().st_mtime)
def digest(p):
    return hashlib.sha256(p.read_bytes()).digest()
orig=snapshot/'original.Caddyfile'
candidate=snapshot/'candidate.Caddyfile'
if digest(source)==digest(orig):
    print('P3_DIAG_HOST_CADDYFILE_RESTORED_ORIGINAL_PASS')
elif candidate.is_file() and digest(source)==digest(candidate):
    print('P3_DIAG_HOST_CADDYFILE_STILL_CANDIDATE_WARNING')
else:
    print('P3_DIAG_HOST_CADDYFILE_UNKNOWN_DIFFERENCE_WARNING')
failed_html=snapshot/'new-root.html'
if failed_html.is_file():
    body=failed_html.read_bytes()[:1024*1024].lower()
    kind=('OPENWEBUI' if b'open webui' in body or b'/_app/immutable/' in body
          else 'BAD_GATEWAY' if b'bad gateway' in body or b'upstream' in body
          else 'EMPTY' if not body else 'OTHER')
    print('P3_DIAG_FAILED_ROOT_BODY_CLASS_'+kind)
else:
    print('P3_DIAG_FAILED_ROOT_BODY_ABSENT')
print('P3_DIAG_ROLLBACK_SNAPSHOT_PRESENT_PASS')
PY

# Caddy official logger distinguishes SIGUSR1 success/ignored/failure.
# No raw Caddy logs, headers, cookies, URLs, or secrets are output.
(docker logs --tail 800 "$G" 2>&1 || true) | python3 -c '
import sys
events=[]
for line in sys.stdin:
    if "ignored SIGUSR1" in line: events.append("IGNORED")
    elif "failed to reload config from file" in line: events.append("FAILED")
    elif "successfully reloaded config from file" in line: events.append("SUCCESS")
    elif "reloading config from last-known source" in line: events.append("STARTED")
if events:
    print("P3_DIAG_CADDY_SIGNAL_EVENTS_" + "_".join(events[-12:]))
else:
    print("P3_DIAG_CADDY_SIGNAL_EVENTS_NOT_IN_LAST_800_LINES")
'

docker inspect "$P" --format '{{json .NetworkSettings.Networks}}' |
python3 -c 'import json,sys; d=json.load(sys.stdin); print("P3_DIAG_PILOT_EDGE_"+("ATTACHED" if "s3-voice-ai-edge_front" in d else "DETACHED")); print("P3_DIAG_PILOT_PRIVATE_NETWORK_"+("PASS" if "s3-voice-openwebui-pilot_pilot" in d else "MISSING"))'

IP="$(docker inspect "$G" --format '{{(index .NetworkSettings.Networks "s3-voice-ai-edge_front").IPAddress}}')"
if [ -n "$IP" ]; then
  for path in / /webui/; do
    if [ "$path" = / ]; then label=ROOT; else label=LEGACY_WEBUI; fi
    status="$(curl --noproxy '*' --silent --max-time 12 --output /dev/null \
      -w '%{http_code}' -H "Host: $H" "http://$IP:8080$path" || true)"
    case "$status" in
      200|201|301|302|303|307|308|401|403|404|502|503) ;;
      *) status=UNEXPECTED ;;
    esac
    echo "P3_DIAG_GATEWAY_$label""_HTTP_$status"
  done
else
  echo P3_DIAG_GATEWAY_EDGE_IP_MISSING
fi
status="$(curl --noproxy '*' -sS --max-time 12 --output /dev/null -w '%{http_code}' http://127.0.0.1:18081/health 2>/dev/null || true)"
echo "P3_DIAG_PILOT_LOCAL_HEALTH_HTTP_$status"
echo P3_DIAG_READ_ONLY_NO_CLOUDFLARE_OR_DOCKER_CHANGES_PASS
