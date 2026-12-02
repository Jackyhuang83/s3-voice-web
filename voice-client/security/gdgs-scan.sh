#!/usr/bin/env bash
# GDGS fail-closed official scanner. Never emit raw findings or reports.
set -euo pipefail
umask 077
base="$(mktemp -d)"
trap 'rm -rf "$base"' EXIT
archive="$base/gitleaks.tar.gz"
curl -fsSL --retry 3 https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz -o "$archive"
printf '%s  %s\n' 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb "$archive" | sha256sum -c >/dev/null
tar -xzf "$archive" -C "$base" gitleaks
scan="$base/gitleaks"
"$scan" version >/dev/null
# GDGS reviewed false positives: public Git blob IDs and non-auth WS nonces.
# Exact value AND exact path AND generic-api-key only; all defaults retained.
cat > "$base/reviewed.toml" <<'GDGS_REVIEWED'
[extend]
useDefault = true

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Verified Git blob object IDs"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/prepare-reasoning-candidate\.py$''']
regexes = ['''^be95da21e26ea685cf65e05c945abca340ad95d6$''', '''^6fbe982409e3cf1fefc4221304817d8ae7f7762b$''']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Verified original Git blob object ID"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/read-only-deployed-voice-gates\.sh$''']
regexes = ['''^6fbe982409e3cf1fefc4221304817d8ae7f7762b$''']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "RFC 6455 example handshake nonce"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/test-isolated-voice-ws-gate\.py$''']
regexes = ['''^dGhlIHNhbXBsZSBub25jZQ==$''']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Fixed non-authentication WebSocket handshake nonce"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/publish-unified-webui\.py$''']
regexes = ['''^MDEyMzQ1Njc4OWFiY2RlZg==$''']

# Gitleaks v8.30.1 recursively decodes Base64 by default. The same
# audited 16-byte public handshake nonce is also detected in decoded form.
# Exact non-sensitive value and exact path only, never skip decoder passes.
[[allowlists]]
targetRules = ["generic-api-key"]
description = "Decoded public upgrade nonce"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/publish-unified-webui\.py$''']
regexes = ['''^0123456789abcdef$''']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Historical public nonce in reviewed config"
condition = "AND"
regexTarget = "secret"
commits = ["b713a5de0159727ff685a6dee76f0ca0158f737e"]
paths = ['''(?:^|/)voice-client/security/gdgs-scan\.sh$''']
regexes = ['''^MDEyMzQ1Njc4OWFiY2RlZg==$''', '''^0123456789abcdef$''']

GDGS_REVIEWED
verify_reviewed_config() {
  local fixture="$base/gate-fixture" report="$base/gate-test.json" rc=0
  mkdir -p "$fixture/voice-client/security"
  python3 - "$fixture" <<'PY'
import hashlib,pathlib,sys
root=pathlib.Path(sys.argv[1])/"voice-client"/"security"
for name in ["prepare-reasoning-candidate.py","read-only-deployed-voice-gates.sh","test-isolated-voice-ws-gate.py","publish-unified-webui.py","gdgs-scan.sh"]:
    value=hashlib.sha256(("gdgs-synthetic-canary-"+name).encode()).hexdigest()
    (root/name).write_text('api_'+'key = "'+value+'"\n')
PY
  "$scan" dir "$fixture" --config "$base/reviewed.toml" --redact=100 --exit-code=23 --report-format=json --report-path="$report" >/dev/null 2>&1 || rc=$?
  if [[ "$rc" != 23 || ! -s "$report" ]]; then
    echo GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_BLOCKED
    return 1
  fi
  python3 - "$report" <<'PY'
import json,pathlib,sys
expected=set(["prepare-reasoning-candidate.py","read-only-deployed-voice-gates.sh","test-isolated-voice-ws-gate.py","publish-unified-webui.py","gdgs-scan.sh"])
rows=json.load(open(sys.argv[1],encoding="utf8"))
found={pathlib.Path(r["File"]).name for r in rows if r.get("RuleID")=="generic-api-key"}
if not expected.issubset(found):
    print("GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_BLOCKED")
    sys.exit(1)
print("GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_PASS")
PY
}
# Candidate-specific verification of public Git integrity metadata. No source
# files are excluded; only exact independently reproduced object IDs in
# the root manifest are eligible. All other rules and decoder passes remain.
prepare_reasoning_scan_config() {
  python3 - "$1" "$base/reasoning.toml" <<'PY'
import hashlib,json,pathlib,re,runpy,sys
root=pathlib.Path(sys.argv[1]).resolve()
manifest=root/"manifest.json"
if not manifest.is_file() or manifest.is_symlink():
    raise SystemExit("GDGS_REASONING_MANIFEST_BLOCKED")
m=json.loads(manifest.read_text(encoding="utf8"))
g=runpy.run_path("voice-client/security/prepare-reasoning-candidate.py")
blob=g["blob"]
official=g["OFFICIAL"]
web=g["WEB"]
original={name:g["checked"]((g["ROOT"]/"reuse-route"/name).read_bytes(),sha)
          for name,sha in web.items()}
baseline,app_blob=g["unified_browser_baseline"](original)
paths={"server/"+p for p in official}|{"web/"+p for p in web}|{
    "auth/webui_auth.py","auth/s3voice_reasoning_native_auth.py"}
actual={str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
if actual!=paths|{"manifest.json"} or any(p.is_symlink() for p in root.rglob("*")):
    raise SystemExit("GDGS_REASONING_MANIFEST_FILE_SET_BLOCKED")
expected={
    "upstream_commit":g["UPSTREAM"],
    "official_original_blobs":official,
    "browser_original_blobs":{k:blob(v.encode()) for k,v in baseline.items()},
    "unchanged_unified_login_app_blob":app_blob,
    "original_legacy_browser_blobs":web,
    "candidate_blobs":{p:blob((root/p).read_bytes()) for p in sorted(paths)},
    "native_auth_manager_blob":official[g["AUTH_MANAGER"]],
}
if any(m.get(k)!=v for k,v in expected.items()):
    raise SystemExit("GDGS_REASONING_MANIFEST_INTEGRITY_BLOCKED")
# Exact audited Git object IDs only, not arbitrary manifest values.
values=set()
for v in expected.values():
    values.update(v.values() if isinstance(v,dict) else [v])
if not all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{40}",v) for v in values):
    raise SystemExit("GDGS_REASONING_MANIFEST_FORMAT_BLOCKED")
config='[extend]\nuseDefault = true\n\n[[allowlists]]\n'
config+='targetRules = ["generic-api-key"]\ncondition = "AND"\nregexTarget = "secret"\n'
config+="paths = ['''(?:^|/)manifest[.]json$''']\n"
config+="regexes = ["+", ".join("'''^"+v+"$'''" for v in sorted(values))+"]\n"
pathlib.Path(sys.argv[2]).write_text(config,encoding="utf8")
print("GDGS_REASONING_MANIFEST_INDEPENDENT_BLOB_CHECK_PASS")
PY
}
run_scan() {
  local scope="$1"
  shift
  local rc=0 report="$base/report.json"
  rm -f "$report"
  "$scan" "$@" --redact=100 --exit-code=23 --report-format=json --report-path="$report" >/dev/null 2>&1 || rc=$?
  if [[ "$rc" == 0 ]]; then
    echo "GDGS_GITLEAKS_${scope}_PASS"
    return
  fi
  if [[ "$rc" == 23 && -s "$report" ]]; then
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" GDGS_CANDIDATE_ROOT="${GDGS_CANDIDATE_ROOT:-}" python3 - "$report" <<'PY'
import collections,hashlib,json,os,re,sys
# Only aggregate rule identifiers/counts and opaque source locations.
# Never emit file names, matches, secrets, fingerprint strings or reports.
try:
    rows=json.load(open(sys.argv[1],encoding="utf8"))
    if not isinstance(rows,list) or not rows:
        raise ValueError()
    counts=collections.Counter()
    for row in rows:
        rule=row.get("RuleID","unknown")
        if not isinstance(rule,str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}",rule):
            rule="unknown"
        counts[rule]+=1
        # Hash the repository-relative path, never the secret itself.
        path=row.get("File")
        if isinstance(path,str) and path:
            if os.environ["GDGS_SCOPE"]=="TRACKED_SOURCE":
                root=os.environ["GDGS_TRACKED_ROOT"]
                if os.path.isabs(path):
                    path=os.path.relpath(path,root)
            path=path.removeprefix("./")
            if os.environ["GDGS_SCOPE"]=="CANDIDATE":
                candidate=os.environ["GDGS_CANDIDATE_ROOT"]
                if candidate and os.path.isabs(path):
                    path=os.path.relpath(path,candidate)
                # Only identify known public build paths; arbitrary names
                # and source text are never emitted.
                if path in ("manifest.json","source-manifest.json","SHA256SUMS"):
                    print("GDGS_CANDIDATE_PUBLIC_FILE="+path)
                elif re.fullmatch(r"build/_app/immutable/(?:chunks|nodes|entry)/[A-Za-z0-9_.-]{1,100}[.]js",path):
                    print("GDGS_CANDIDATE_PUBLIC_FILE="+path)
                else:
                    ext=os.path.splitext(path)[1].lower()
                    if ext in (".js",".mjs",".json",".html",".css",".wasm",".py",".map",".txt"):
                        print("GDGS_CANDIDATE_FILE_TYPE="+ext)
                # Compare copied public upstream static files byte-for-byte.
                # No source contents, paths from arbitrary files, or keys logged.
                if candidate and path.startswith("build/") and ".." not in path.split("/"):
                    src=os.path.join("official-openwebui","static",path[6:])
                    dest=os.path.join(candidate,path)
                    if os.path.isfile(src) and os.path.isfile(dest):
                        import filecmp
                        print("GDGS_CANDIDATE_UPSTREAM_STATIC_IDENTICAL="+str(filecmp.cmp(src,dest,shallow=False)).lower())
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        columns=[]
        for name in ("StartColumn","EndColumn","EndLine"):
            v=row.get(name)
            columns.append(str(v) if type(v) is int and 0<=v<=100000000 else "0")
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line)+" start_col="+columns[0]+" end_col="+columns[1]+" end_line="+columns[2])
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    if [[ "$scope" == CANDIDATE && "${GDGS_CANDIDATE_ROOT:-}" == */unified-frontend && -d official-openwebui/node_modules ]]; then
      # The redacted report stays in the private temporary directory.
      node voice-client/security/diagnose-frontend-source-map.cjs "$report" "$GDGS_CANDIDATE_ROOT" official-openwebui || echo GDGS_FRONTEND_SOURCE_DIAGNOSTIC_BLOCKED
    fi
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    verify_reviewed_config
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --config "$base/reviewed.toml" --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir --config "$base/reviewed.toml" "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --reasoning-directory)
    [[ $# == 2 && -d "$2" ]]
    prepare_reasoning_scan_config "$2"
    # Independently exercise the new exact-value config against a fictitious
    # key in the same manifest path; failure is always blocking.
    mkdir "$base/reasoning-canary"
    python3 - "$base/reasoning-canary/manifest.json" <<'PY'
import hashlib,pathlib,sys
value=hashlib.sha256(b"gdgs-manifest-canary-not-a-credential").hexdigest()
pathlib.Path(sys.argv[1]).write_text('api_'+'key = "'+value+'"\n')
PY
    canary_rc=0
    "$scan" dir "$base/reasoning-canary" --config "$base/reasoning.toml" --redact=100 --exit-code=23 --report-format=json --report-path="$base/reasoning-canary-report.json" >/dev/null 2>&1 || canary_rc=$?
    [[ "$canary_rc" == 23 && -s "$base/reasoning-canary-report.json" ]]
    echo GDGS_REASONING_MANIFEST_CANARY_PASS
    GDGS_CANDIDATE_ROOT="$(realpath "$2")" run_scan CANDIDATE dir --config "$base/reasoning.toml" "$2"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    GDGS_CANDIDATE_ROOT="$(realpath "$2")" run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
