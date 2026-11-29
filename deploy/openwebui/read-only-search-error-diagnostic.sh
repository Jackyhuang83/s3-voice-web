#!/usr/bin/env bash
# Open WebUI v0.13.5 official-search read-only failure classifier.
# Does not call model/search APIs, print queries, touch DB, or modify Docker.
set -Eeuo pipefail

NAME="s3-voice-openwebui-pilot-open-webui-1"
command -v docker >/dev/null || { echo WEB_SEARCH_DIAG_DOCKER_MISSING; exit 1; }
command -v python3 >/dev/null || { echo WEB_SEARCH_DIAG_PYTHON_MISSING; exit 1; }
if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || true)" != true ]; then
  echo WEB_SEARCH_DIAG_CONTAINER_NOT_RUNNING
  exit 1
fi
echo WEB_SEARCH_DIAG_CONTAINER_RUNNING_PASS

# Read ONLY known harmless config keys from official v0.13.5 SQLite.
# User / model / API keys and chat text are never queried or printed.
docker exec -i "$NAME" python3 - <<'PY'
import json
import os
import sqlite3
from pathlib import Path

spec = [
  ('web.search.enable', 'ENABLE_WEB_SEARCH', 'true'),
  ('web.search.engine', 'WEB_SEARCH_ENGINE', ''),
  ('web.search.ddgs_backend', 'DDGS_BACKEND', 'auto'),
  ('web.search.concurrent_requests', 'WEB_SEARCH_CONCURRENT_REQUESTS', '0'),
  ('web.search.result_count', 'WEB_SEARCH_RESULT_COUNT', '3'),
  ('web.search.bypass_web_loader', 'BYPASS_WEB_SEARCH_WEB_LOADER', 'false'),
  ('web.search.bypass_embedding_and_retrieval', 'BYPASS_WEB_SEARCH_EMBEDDING_AND_RETRIEVAL', 'false'),
]
values = {}
p = Path('/app/backend/data/webui.db')
if p.is_file():
    try:
        con = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True, timeout=3)
        con.execute('PRAGMA query_only=ON')
        for key, _, _ in spec:
            row = con.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
            if row:
                try:
                    raw=row[0]
                    values[key] = json.loads(raw) if isinstance(raw,(str,bytes,bytearray)) else raw
                except (TypeError, ValueError):
                    print('WEB_SEARCH_DIAG_SQLITE_VALUE_INVALID_'+key.upper().replace('.','_'))
        con.close()
        print('WEB_SEARCH_DIAG_SAVED_SQLITE_READ_PASS')
    except Exception as e:
        print('WEB_SEARCH_DIAG_SQLITE_READ_'+type(e).__name__.upper())
else:
    print('WEB_SEARCH_DIAG_SQLITE_PATH_NOT_FOUND')

allowed = {
  'web.search.enable': {'true','false'},
  'web.search.engine': {'duckduckgo','searxng','brave','tavily','perplexity_search','google','bing','serpapi','serper','external',''},
  'web.search.ddgs_backend': {'auto','bing','brave','duckduckgo','google','mojeek','wikipedia','yahoo','yandex','grokipedia','lite','html'},
  'web.search.concurrent_requests': {str(n) for n in range(0,21)},
  'web.search.result_count': {str(n) for n in range(0,31)},
  'web.search.bypass_web_loader': {'true','false'},
  'web.search.bypass_embedding_and_retrieval': {'true','false'},
}
for key, env, default in spec:
    v = values.get(key, os.getenv(env, default))
    rendered = str(v).lower() if isinstance(v, bool) else str(v).strip().lower()
    safe = rendered if rendered in allowed[key] else 'OTHER_OR_UNEXPECTED'
    origin='DB' if key in values else 'ENV_DEFAULT'
    print('WEB_SEARCH_DIAG_'+key.upper().replace('.','_')+'='+safe)
    print('WEB_SEARCH_DIAG_'+key.upper().replace('.','_')+'_SOURCE='+origin)
PY

python3 - "$NAME" <<'PY'
import re
import subprocess
import sys

name=sys.argv[1]
try:
    p=subprocess.run(['docker','logs','--since','8h','--tail','6000',name],
                     capture_output=True,text=True,timeout=35,errors='replace')
except Exception as e:
    print('WEB_SEARCH_DIAG_LOG_READ_'+type(e).__name__.upper())
    raise SystemExit(0)
if p.returncode:
    print('WEB_SEARCH_DIAG_LOGS_UNAVAILABLE')
    raise SystemExit(0)
lines=(p.stdout+'\n'+p.stderr).splitlines()
markers=[i for i,l in enumerate(lines)
         if re.search(r'Web search failed|Web search content loading failed|search_web error:|chat_web_search_handler:',l,re.I)]
print('WEB_SEARCH_DIAG_SEARCH_FAILURE_MARKERS='+str(len(markers)))
if not markers:
    print('WEB_SEARCH_DIAG_LOG_VERDICT=NO_RECENT_ERROR_DETAIL')
    print('WEB_SEARCH_DIAG_COMPLETE_READ_ONLY_PASS')
    raise SystemExit(0)
# Only print allowlisted high-level categories, not logs, URLs, queries or keys.
patterns=[
('DDGS_OR_PROVIDER_RATE_LIMIT',r'RateLimitException|Too Many Requests|HTTP[^\n]*429|status[^\n]*429'),
('DDGS_OR_PROVIDER_FORBIDDEN',r'Forbidden|HTTP[^\n]*403|status[^\n]*403|captcha'),
('DDGS_NO_RESULTS',r'No results found(?: from web search)?\\.?|No search results found|DDGSException'),
('DDGS_OR_PROVIDER_TIMEOUT',r'TimeoutError|ReadTimeout|ConnectTimeout|timed out|TimeoutException'),
('DDGS_OR_PROVIDER_NETWORK',r'ConnectError|ConnectionError|ProxyError|NameResolutionError|Temporary failure in name resolution|Network is unreachable|SSLError'),
('DDGS_RESULT_FORMAT',r'KeyError|TypeError|AttributeError|JSONDecodeError|IndexError'),
('SEARCH_PROVIDER_INVALID_CONFIG',r'No .*API_KEY|No .*QUERY_URL|DDGS is unavailable in slim'),
]
classes=[]
for i in markers[-4:]:
    block='\n'.join(lines[i:min(i+140,len(lines))])
    for label,pattern in patterns:
        if re.search(pattern,block,re.I):
            classes.append(label)
            break
    else:
        # Do not print raw log lines, URLs, search prompts, identities, or API keys.
        # Recognize *types* only. Current DDGS 9.14.x can collapse HTTP 202
        # challenge pages into DDGSException("No results found.").
        trace_types = re.findall(r'(?m)^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception)):',block)
        known={'DDGSException','RatelimitException','TimeoutException','HTTPError','ConnectionError','TypeError','AttributeError','ValueError','KeyError'}
        last=trace_types[-1].split('.')[-1] if trace_types else ''
        classes.append('EXCEPTION_'+last.upper() if last in known else 'UNCLASSIFIED_BACKEND_EXCEPTION')
for i,kind in enumerate(classes,1):
    print('WEB_SEARCH_DIAG_ERROR_'+str(i)+'='+kind)
print('WEB_SEARCH_DIAG_COMPLETE_READ_ONLY_PASS')
PY
