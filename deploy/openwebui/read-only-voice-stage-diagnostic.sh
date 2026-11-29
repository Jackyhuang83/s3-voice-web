#!/usr/bin/env bash
# Open WebUI v0.13.5: one-shot read-only voice/STT vs chat/TTS triage.
# Outputs only fixed safe state labels, counts and HTTP status codes.
# No audio uploads, network calls, searches, restarts, configuration edits, model initialization or log text printing.
set -Eeuo pipefail
NAME="${OPENWEBUI_CONTAINER:-s3-voice-openwebui-pilot-open-webui-1}"

if ! docker inspect --format '{{.State.Running}}' "$NAME" 2>/dev/null | grep -qx 'true'; then
  echo VOICE_DIAG_CONTAINER_NOT_FOUND_OR_STOPPED
  exit 1
fi
echo VOICE_DIAG_CONTAINER_RUNNING_PASS
docker exec -i "$NAME" python3 - <<'PY'
import json
import os
import sqlite3
from pathlib import Path

fields = (
  ('audio.stt.engine', 'AUDIO_STT_ENGINE', '', {'', 'openai', 'azure', 'deepgram', 'mistral', 'web'}),
  ('audio.stt.whisper_model', 'WHISPER_MODEL', 'base', {'tiny', 'base', 'small', 'medium', 'large', 'large-v2', 'large-v3', 'turbo'}),
  ('audio.tts.engine', 'AUDIO_TTS_ENGINE', '', {'', 'openai', 'openai-realtime', 'elevenlabs', 'azure', 'mistral', 'transformers'}),
)
values={}
database = Path('/app/backend/data/webui.db')
if database.is_file():
    try:
        con = sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=3)
        con.execute('PRAGMA query_only=ON')
        for key, _, _, _ in fields:
            row = con.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
            if row is not None:
                raw = row[0]
                try:
                    values[key] = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
                except (TypeError, ValueError):
                    print('VOICE_DIAG_DB_VALUE_INVALID')
        con.close()
        print('VOICE_DIAG_DB_READ_PASS')
    except Exception as e:
        print('VOICE_DIAG_DB_READ_'+type(e).__name__.upper())
else:
    print('VOICE_DIAG_DB_PATH_NOT_FOUND')
for key, env, default, allowed in fields:
    value=values.get(key, os.getenv(env, default))
    if value is None:
        value=''
    label=str(value).strip().lower()
    label = 'local-whisper' if key=='audio.stt.engine' and label=='' else ('browser-tts' if key=='audio.tts.engine' and label=='' else label)
    original_label='' if label in {'local-whisper','browser-tts'} else label
    valid=allowed | ({'local-whisper'} if key=='audio.stt.engine' else ({'browser-tts'} if key=='audio.tts.engine' else set()))
    if label not in valid:
        label='OTHER_OR_UNEXPECTED'
    ident=key.upper().replace('.','_')
    print('VOICE_DIAG_'+ident+'='+label)
    print('VOICE_DIAG_'+ident+'_SOURCE='+('DB' if key in values else 'ENV_DEFAULT'))

cache=Path('/app/backend/data/cache/whisper/models')
if cache.is_dir():
    try:
        files=sum(1 for p in cache.iterdir() if p.is_file())
        print('VOICE_DIAG_LOCAL_WHISPER_CACHE_FILES='+str(min(files,999)))
    except OSError:
        print('VOICE_DIAG_LOCAL_WHISPER_CACHE_UNREADABLE')
else:
    print('VOICE_DIAG_LOCAL_WHISPER_CACHE_DIR_ABSENT')
PY

python3 - "$NAME" <<'PY'
import collections
import re
import subprocess
import sys

name=sys.argv[1]
try:
    p=subprocess.run(['docker','logs','--since','12h','--tail','6000',name],
                     capture_output=True,text=True,errors='replace',timeout=35)
except (subprocess.TimeoutExpired, OSError) as e:
    print('VOICE_DIAG_LOGS_'+type(e).__name__.upper())
    sys.exit(0)
if p.returncode:
    print('VOICE_DIAG_LOGS_UNAVAILABLE')
    sys.exit(0)
logs=(p.stdout+'\n'+p.stderr).splitlines()
paths={'STT':'/api/v1/audio/transcriptions',
       'TTS':'/api/v1/audio/speech',
       'CHAT':'/api/chat/completions',
       'RESPONSES':'/openai/responses'}
counts={n:collections.Counter() for n in paths}
for line in logs:
    for name,path in paths.items():
        if 'POST' not in line or path not in line:
            continue
        m=re.search(r'\bPOST\s+'+re.escape(path)+r'(?:\?[^ ]*)?\s+HTTP/\d(?:\.\d+)?["\s]+(\d{3})',line)
        if m:
            counts[name][m.group(1)]+=1
for name,c in counts.items():
    print('VOICE_DIAG_'+name+'_HTTP_RESULTS='+(','.join(k+':'+str(c[k]) for k in sorted(c)) if c else 'NONE_SEEN'))
# Never echo log lines or the exception message; they may contain audio paths, model IDs, user details.
markers={
    'STT_ENTERED':r'(?:^|[\s])transcribe: ',
    'STT_INITIALIZING_WHISPER':r'WhisperModel initialization failed|faster.whisper|Downloading.*whisper',
    'STT_AUDIO_CONVERSION_FAILURE':r'Audio conversion failed|Invalid data found when processing input|could not find codec parameters|Error processing audio file',
    'STT_AUDIO_UNSUPPORTED':r'File type not supported|Invalid audio file extension|FILE_NOT_SUPPORTED',
    'STT_API_FAILURE':r'Transcription failed|Error transcribing chunk',
    'STT_NETWORK_FAILURE':r'(?:STT|Transcri\w*).*(?:Timeout|ConnectionError|HTTP 5\d\d|HTTP 4\d\d)',
    'STT_MODEL_DOWNLOAD_FAILURE':r'(?:WhisperModel|huggingface|faster.whisper).*(?:download|connection|unreachable|resolve|error)',
    'TTS_API_FAILURE':r'Error.*(?:synthesi\w*|TTS|audio/speech)',
}
for name,regex in markers.items():
    hits=sum(bool(re.search(regex,line,re.I)) for line in logs)
    print('VOICE_DIAG_'+name+'_MARKERS='+str(min(hits,999)))
print('VOICE_DIAG_LOG_WINDOW=12H')
print('VOICE_DIAG_COMPLETE_READ_ONLY_PASS')
PY
