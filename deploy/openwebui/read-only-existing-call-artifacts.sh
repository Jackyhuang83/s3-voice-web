#!/usr/bin/env bash
# Read-only: count preexisting transcription artifacts from the upstream Open WebUI v0.13.5.
# Does NOT upload audio, transcribe, print speech, read secrets, change settings or restart.
set -Eeuo pipefail
NAME="s3-voice-openwebui-pilot-open-webui-1"
if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || true)" != true ]; then
  echo CALL_FORENSIC_CONTAINER_UNAVAILABLE
  exit 1
fi
echo CALL_FORENSIC_CONTAINER_RUNNING_PASS
docker exec -i "$NAME" python3 - <<'PY'
import collections
import json
import os
import time
from pathlib import Path

# Exact upstream config.py: CACHE_DIR=DATA_DIR/'cache'; default Docker DATA_DIR.
p=Path(os.getenv('DATA_DIR','/app/backend/data'))/'cache'/'audio'/'transcriptions'
if not p.is_dir():
    print('CALL_FORENSIC_AUDIO_CACHE_ABSENT')
    print('CALL_FORENSIC_READ_ONLY_PASS')
    raise SystemExit(0)
now=time.time()
try:
    entries=[x for x in p.iterdir() if x.is_file() and not x.is_symlink() and x.suffix.lower() in ('.wav','.mp4','.webm','.ogg','.m4a')]
except OSError as exc:
    print('CALL_FORENSIC_LIST_'+type(exc).__name__.upper())
    raise SystemExit(0)
windows={'2H':7200,'12H':43200}
for label,seconds in windows.items():
    stats=collections.Counter()
    recent=[]
    for audio in entries:
        try:
            age=now-audio.stat().st_mtime
        except OSError:
            continue
        if age < -300 or age > seconds:
            continue
        recent.append(audio)
        stats['audio_file_count']+=1
        suffix=audio.suffix.lower()
        stats['suffix_'+suffix.lstrip('.')]+=1
        # Match official Whisper-created <uuid>.json to the uploaded audio.
        # We never print or preserve recognized text, only an empty/nonempty flag.
        transcript=audio.with_suffix('.json')
        if transcript.is_file() and not transcript.is_symlink():
            try:
                data=json.loads(transcript.read_bytes())
                text=data.get('text','') if isinstance(data,dict) else ''
                if isinstance(text,str) and text.strip():
                    stats['transcript_nonempty']+=1
                    if suffix=='.wav':stats['wav_transcript_nonempty']+=1
                else:
                    stats['transcript_empty']+=1
                    if suffix=='.wav':stats['wav_transcript_empty']+=1
            except (OSError,ValueError,TypeError):
                stats['transcript_unreadable']+=1
        else:
            stats['transcript_absent']+=1
            if suffix=='.wav':stats['wav_transcript_absent']+=1
        # Detect only container-signature mismatch; no decoding or content logging.
        if suffix=='.wav':
            try:
                with audio.open('rb') as fp: magic=fp.read(16)
                if magic.startswith(b'RIFF') and magic[8:12]==b'WAVE':
                    stats['wav_container_riff_wave']+=1
                elif len(magic)>=8 and magic[4:8]==b'ftyp':
                    stats['wav_container_mp4_mismatch']+=1
                elif magic[:4]==bytes.fromhex('1a45dfa3'):
                    stats['wav_container_webm_mismatch']+=1
                elif magic.startswith(b'OggS'):
                    stats['wav_container_ogg_mismatch']+=1
                else:
                    stats['wav_container_other']+=1
            except OSError:
                stats['wav_container_unreadable']+=1
    print('CALL_FORENSIC_'+label+'_FILES='+str(stats['audio_file_count']))
    for key in ('suffix_wav','suffix_mp4','suffix_webm','suffix_ogg','suffix_m4a',
                'transcript_nonempty','transcript_empty','transcript_unreadable','transcript_absent',
                'wav_transcript_nonempty','wav_transcript_empty','wav_transcript_absent',
                'wav_container_riff_wave','wav_container_mp4_mismatch','wav_container_webm_mismatch',
                'wav_container_ogg_mismatch','wav_container_other','wav_container_unreadable'):
        print('CALL_FORENSIC_'+label+'_'+key.upper()+'='+str(stats[key]))
print('CALL_FORENSIC_INTERPRETATION=AGGREGATED_ONLY_NOT_PER_SESSION')
print('CALL_FORENSIC_READ_ONLY_PASS')
PY
