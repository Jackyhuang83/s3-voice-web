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
# GDGS reviewed false positives (2026-12-02): public Git object IDs verified
# against pinned upstream trees, RFC 6455 example, and non-auth WS nonce.
# Scope: exact value AND exact repository path AND generic-api-key only.
# Keep default rules, scan all history and all tracked files; no directory,
# commit, entropy, or rule-wide exclusions. Candidate artifacts use defaults.
cat > "$base/reviewed.toml" <<'GDGS_REVIEWED'
[extend]
useDefault = true

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Verified Git blob object IDs"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/prepare-reasoning-candidate\.py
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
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
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']
regexes = ['''^be95da21e26ea685cf65e05c945abca340ad95d6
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'', '''^6fbe982409e3cf1fefc4221304817d8ae7f7762b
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Verified original Git blob object ID"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/read-only-deployed-voice-gates\.sh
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']
regexes = ['''^6fbe982409e3cf1fefc4221304817d8ae7f7762b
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "RFC 6455 example handshake nonce"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/test-isolated-voice-ws-gate\.py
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']
regexes = ['''^dGhlIHNhbXBsZSBub25jZQ==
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']

[[allowlists]]
targetRules = ["generic-api-key"]
description = "Fixed non-authentication WebSocket handshake nonce"
condition = "AND"
regexTarget = "secret"
paths = ['''(?:^|/)voice-client/security/publish-unified-webui\.py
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']
regexes = ['''^MDEyMzQ1Njc4OWFiY2RlZg==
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
'']

GDGS_REVIEWED
# Fail closed if the reviewed config permits a new key in any affected path.
verify_reviewed_config() {
  local fixture="$base/gate-fixture" report="$base/gate-test.json" rc=0
  mkdir -p "$fixture/voice-client/security"
  python3 - "$fixture" <<'PY'
import hashlib,pathlib,sys
root=pathlib.Path(sys.argv[1])/"voice-client"/"security"
# Deterministic fictitious canary; never stored in Git or printed.
for name in ["prepare-reasoning-candidate.py","read-only-deployed-voice-gates.sh","test-isolated-voice-ws-gate.py","publish-unified-webui.py"]:
    value=hashlib.sha256(("gdgs-synthetic-canary-"+name).encode()).hexdigest()
    (root/name).write_text('api_'+'key = "'+value+'"\\n')
PY
  "$scan" dir "$fixture" --config "$base/reviewed.toml" --redact=100 --exit-code=23 --report-format=json --report-path="$report" >/dev/null 2>&1 || rc=$?
  if [[ "$rc" != 23 || ! -s "$report" ]]; then
    echo GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_BLOCKED
    return 1
  fi
  python3 - "$report" <<'PY'
import json,pathlib,sys
expected=set(["prepare-reasoning-candidate.py","read-only-deployed-voice-gates.sh","test-isolated-voice-ws-gate.py","publish-unified-webui.py"])
rows=json.load(open(sys.argv[1],encoding="utf8"))
found={pathlib.Path(r["File"]).name for r in rows if r.get("RuleID")=="generic-api-key"}
if not expected.issubset(found):
    print("GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_BLOCKED")
    sys.exit(1)
print("GDGS_GITLEAKS_REVIEWED_CONFIG_CANARY_PASS")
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
    GDGS_SCOPE="$scope" GDGS_TRACKED_ROOT="$base/tracked" python3 - "$report" <<'PY'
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
            path_id=hashlib.sha256(path.encode("utf8")).hexdigest()
        else:
            path_id="unknown"
        commit=row.get("Commit","")
        if not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40,64}",commit):
            commit="unknown"
        line=row.get("StartLine")
        if type(line) is not int or not 0<line<=100000000:
            line=0
        print("GDGS_GITLEAKS_LOCATION scope="+os.environ["GDGS_SCOPE"]+" rule="+rule+" path_sha256="+path_id+" commit="+commit+" line="+str(line))
    prefix="GDGS_GITLEAKS_"+os.environ["GDGS_SCOPE"]
    print(prefix+"_FINDINGS_COUNT="+str(len(rows)))
    for rule,count in sorted(counts.items()):
        print(prefix+"_RULE_"+rule+"="+str(count))
except Exception:
    print("GDGS_GITLEAKS_REDACTED_SUMMARY_UNAVAILABLE")
PY
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_FINDINGS_REQUIRE_REVIEW"
  else
    echo "GDGS_GITLEAKS_${scope}_BLOCKED_SCANNER_ERROR"
  fi
  return 1
}
case "${1:-}" in
  --repository)
    test "$(git rev-parse --is-shallow-repository)" = false
    mkdir "$base/tracked"
    git archive HEAD | tar -x -C "$base/tracked"
    rc=0
    run_scan HISTORY git --log-opts="--all" . || rc=1
    run_scan TRACKED_SOURCE dir "$base/tracked" || rc=1
    exit "$rc"
    ;;
  --directory)
    [[ $# == 2 && -d "$2" ]]
    run_scan CANDIDATE dir "$2"
    ;;
  *)
    echo GDGS_GITLEAKS_BLOCKED_INVALID_SCOPE
    exit 2
    ;;
esac
