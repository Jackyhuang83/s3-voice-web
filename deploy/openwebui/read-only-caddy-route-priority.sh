#!/usr/bin/env bash
# Read-only Caddy redirect precedence from real saved root+candidate Caddyfiles.
set -Eeuo pipefail
D=/opt/s3-voice-openwebui-pilot
G=s3-voice-webui-gateway
[ -d "$D" ] || { echo ROUTE_DIAG_PILOT_DIR_MISSING; exit 1; }
[ "$(docker inspect -f '{{.State.Running}}' "$G")" = true ] ||
  { echo ROUTE_DIAG_GATEWAY_NOT_RUNNING; exit 1; }
SRC="$(docker inspect "$G" --format '{{json .Mounts}}' |
  python3 -c 'import json,sys;a=[m["Source"] for m in json.load(sys.stdin) if m.get("Type")=="bind" and m.get("Destination")=="/etc/caddy/Caddyfile"];assert len(a)==1;print(a[0])')" ||
  { echo ROUTE_DIAG_BIND_MOUNT_UNEXPECTED; exit 1; }
[ -f "$SRC" ] || { echo ROUTE_DIAG_CADDYFILE_NOT_FOUND; exit 1; }
SNAP="$(python3 - "$D" "$SRC" <<'PY'
from pathlib import Path
import sys
root,src=map(Path,sys.argv[1:])
items=sorted((p for p in root.glob("p3-2-rollback.*") if (p/"original.Caddyfile").is_file() and (p/"candidate.Caddyfile").is_file()),key=lambda p:p.stat().st_mtime,reverse=True)
if not items:
    print("ROUTE_DIAG_NO_FAILED_CANDIDATE",file=sys.stderr)
    raise SystemExit(1)
p=items[0]
if src.read_bytes()!=(p/"original.Caddyfile").read_bytes():
    print("ROUTE_DIAG_SOURCE_DIFFERS_FROM_ORIGINAL_BLOCKED",file=sys.stderr)
    raise SystemExit(1)
print(p)
PY
)" || exit 1
echo ROUTE_DIAG_HOST_ORIGINAL_RESTORED_PASS
echo ROUTE_DIAG_FAILED_CANDIDATE_AVAILABLE_PASS
PYTHON_ANALYZE="$(cat <<'PY'
import json,sys
label=sys.argv[1]
try:
    data=json.load(sys.stdin)
except (ValueError,TypeError):
    print('ROUTE_DIAG_'+label+'_ADAPT_OUTPUT_INVALID')
    raise SystemExit(1)
http=data.get('apps',{}).get('http',{})
servers=http.get('servers',{})
events=[]
def scan_routes(routes,prefix=()):
    for idx,route in enumerate(routes):
        here=prefix+(idx,)
        matches=route.get('match') or []
        paths=[]
        for m in matches:
            for p in m.get('path',[]):
                if p=='/': paths.append('ROOT')
                elif p in ('/webui','/webui/','/webui/*'): paths.append('LEGACY')
                else: paths.append('OTHER')
        for handler in route.get('handle') or []:
            name=handler.get('handler','?')
            if name=='static_response':
                status=str(handler.get('status_code',''))
                hdr=handler.get('headers',{})
                vals=sum((v if isinstance(v,list) else [v] for k,v in hdr.items() if k.lower()=='location'),[])
                legacy=any(isinstance(v,str) and v.startswith('/webui/') for v in vals)
                if status.startswith('30') and legacy:
                    events.append((here,'LEGACY_REDIRECT',paths))
            elif name=='reverse_proxy':
                ups=handler.get('upstreams') or []
                pilot=any('s3-voice-openwebui-pilot:8080' in str(u.get('dial','')) for u in ups)
                if pilot: events.append((here,'NEW_PILOT_PROXY',paths))
            if 'routes' in handler and isinstance(handler['routes'],list):
                scan_routes(handler['routes'],here)
for name,server in servers.items():
    scan_routes(server.get('routes') or [])
redirects=[e for e in events if e[1]=='LEGACY_REDIRECT']
pilots=[e for e in events if e[1]=='NEW_PILOT_PROXY']
print('ROUTE_DIAG_'+label+'_LEGACY_REDIRECT_'+('PRESENT' if redirects else 'NOT_DETECTED'))
print('ROUTE_DIAG_'+label+'_PILOT_PROXY_'+('PRESENT' if pilots else 'NOT_DETECTED'))
if redirects and pilots:
    before=any(a[0]<b[0] for a in redirects for b in pilots)
    print('ROUTE_DIAG_'+label+'_REDIRECT_ORDER_'+('BEFORE_PILOT' if before else 'AFTER_PILOT'))
PY
)"
for label in ORIGINAL CANDIDATE; do
  if [ "$label" = ORIGINAL ]; then FILE="$SNAP/original.Caddyfile"; else FILE="$SNAP/candidate.Caddyfile"; fi
  docker exec -i -w /etc/caddy "$G" caddy adapt --config - --adapter caddyfile \
     < "$FILE" 2>/dev/null | python3 -c "$PYTHON_ANALYZE" "$label" ||
     { echo "ROUTE_DIAG_"$label"_ADAPT_FAILED"; exit 1; }
done
echo ROUTE_DIAG_READ_ONLY_COMPLETE_PASS
