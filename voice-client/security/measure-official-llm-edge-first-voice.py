#!/usr/bin/env python3
"""Isolated official XiaoZhi v0.9.8 latency profiler.

--audit: only read active on-disk YAML, no outbound provider requests.
--measure: one bounded short LLM API call (may incur charges) and one
          short EdgeTTS request through unchanged official provider APIs.
Never prints provider, model ID, prompts, audio, URLs, tokens or secrets.
No container restarts, production config writes or browser modifications.
"""
import argparse
import json
import re
import subprocess
import sys

SERVER = 's3-voice-ai-server'
TIMEOUT = 85
CONTAINER_PROGRAM = r'''
import asyncio
import contextlib
import io
import signal
import sys
import time

def show(key, value):
    allowed = {"PASS", "YES", "NO", "UNAVAILABLE", "SKIPPED", "UNSUPPORTED",
               "OPENAI_COMPAT", "EDGE_TTS", "NON_EDGE_TTS", "OTHER_LLM",
               "MANAGER_CONFIG", "LOCAL_CONFIG", "NO_CONTENT", "ERROR",
               "TIMEOUT", "UNKNOWN", "ON", "OFF", "SLOW_LLM", "SLOW_TTS",
               "BOTH_SLOW", "MIXED_OR_OTHER", "PROVIDER_READY",
               "SYNTHETIC_SINGLE_PROMPT_NOT_SAME_AS_REAL_SESSION"}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = f"{value:.3f}" if isinstance(value, float) else str(value)
    if value not in allowed and not value.replace('.', '', 1).isdigit():
        value = "UNKNOWN"
    print("VOICE_PROFILE_" + key + "=" + str(value), flush=True)

def merge(a, b):
    # Same pure config mapping as official config_loader.merge_configs.
    # Do NOT call load_config(), which can create directories.
    if not isinstance(a, dict) or not isinstance(b, dict):
        return b
    merged = a.copy()
    for key, value in b.items():
        merged[key] = merge(merged[key], value) if key in merged else value
    return merged

def config():
    import yaml
    with open('config.yaml', encoding='utf8') as f:
        base = yaml.safe_load(f)
    with open('data/.config.yaml', encoding='utf8') as f:
        custom = yaml.safe_load(f)
    if not isinstance(base, dict) or not isinstance(custom, dict):
        raise ValueError('invalid config')
    if (custom.get('manager-api') or {}).get('url') or custom.get('read_config_from_api'):
        show('CONFIG_SCOPE', 'MANAGER_CONFIG')
        return None
    show('CONFIG_SCOPE', 'LOCAL_CONFIG')
    return merge(base, custom)

def audit(c):
    selection = c.get('selected_module') or {}
    llm = selection.get('LLM')
    tts = selection.get('TTS')
    lcfg = (c.get('LLM') or {}).get(llm) or {}
    tcfg = (c.get('TTS') or {}).get(tts) or {}
    llm_ok = isinstance(lcfg, dict) and str(lcfg.get('type', '')).lower() == 'openai'
    tts_ok = tts == 'EdgeTTS' and isinstance(tcfg, dict) and bool(tcfg.get('voice'))
    show('LLM_ADAPTER', 'OPENAI_COMPAT' if llm_ok else 'OTHER_LLM')
    show('TTS_ADAPTER', 'EDGE_TTS' if tts_ok else 'NON_EDGE_TTS')
    show('INTENT_TOOLS', 'OFF' if selection.get('Intent') in ('nointent', None) else 'ON')
    val = lcfg.get('max_tokens')
    show('MODEL_CONFIG_MAX_TOKENS', val if llm_ok and isinstance(val, int) and 0 < val < 10000 else 'UNKNOWN')
    show('OFFICIAL_OPENAI_STREAM_TRUE', 'YES' if llm_ok else 'UNAVAILABLE')
    show('EDGE_SYNTHESIS_WHOLE_SENTENCE', 'YES' if tts_ok else 'UNAVAILABLE')
    show('CONFIG_AUDIT', 'PASS')
    return llm_ok, tts_ok, lcfg, tcfg

def bounded_alarm():
    def handle(signum, frame):
        raise TimeoutError('profile call deadline')
    signal.signal(signal.SIGALRM, handle)
    signal.alarm(38)

def llm_probe_capture(lcfg):
    # Unchanged official OpenAI-compatible provider, one request, no retries.
    from core.providers.llm.openai.openai import LLMProvider
    provider = LLMProvider({**lcfg, 'max_tokens': 64, 'timeout': 18})
    provider.client = provider.client.with_options(max_retries=0)
    started = time.monotonic()
    out = provider.response('voice-profiler', [
        {'role':'system', 'content':'简要回答，不要使用工具。'},
        {'role':'user', 'content':'用一句简短中文说声你好。'}], max_tokens=64)
    first = None
    first_clause = None
    count = 0
    try:
        for chunk in out:
            if not isinstance(chunk, str) or not chunk.strip():
                continue
            elapsed = time.monotonic() - started
            if first is None:
                first = elapsed
            count += len(chunk)
            if any(p in chunk for p in '，。？！,.!?；;'):
                first_clause = elapsed
                break
            if count >= 100:
                break
    finally:
        out.close()
    return ('PASS' if first is not None else 'NO_CONTENT', first, first_clause)

async def tts_probe_capture(tcfg):
    # Exact official Edge TTS adapter: full segment bytes before conversion.
    from core.providers.tts.edge import TTSProvider
    provider = TTSProvider(dict(tcfg), delete_audio_file=True)
    b = await asyncio.wait_for(provider.text_to_speak('你好，欢迎使用语音助手。', None),
                               timeout=25)
    return isinstance(b, (bytes, bytearray)) and len(b) > 0

def main():
    mode = sys.argv[1]
    c = config()
    if c is None:
        show('PROFILE_SCOPE', 'UNSUPPORTED')
        return
    llm_ok, tts_ok, lcfg, tcfg = audit(c)
    if mode == '--audit':
        show('API_REQUESTS', 0)
        return
    if mode != '--measure':
        return
    if not llm_ok or not tts_ok:
        show('MEASURE_STATUS', 'UNSUPPORTED')
        return
    show('MEASURE_STATUS', 'PROVIDER_READY')
    bounded_alarm()
    llm, tts = None, None
    try:
        # All library stdout/stderr suppressed, even on vendor errors.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            llm = llm_probe_capture(lcfg)
        if llm[1] is not None:
            show('LLM_FIRST_CONTENT_S', round(llm[1], 3))
        if llm[2] is not None:
            show('LLM_FIRST_CLAUSE_S', round(llm[2], 3))
        show('LLM_PROBE_STATUS', llm[0])
    except TimeoutError:
        show('LLM_PROBE_STATUS', 'TIMEOUT')
    except Exception:
        show('LLM_PROBE_STATUS', 'ERROR')
    finally:
        signal.alarm(0)
    bounded_alarm()
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            started = time.monotonic()
            success = asyncio.run(tts_probe_capture(tcfg))
            tts = time.monotonic() - started if success else None
        if tts is not None:
            show('TTS_FULL_SEGMENT_S', round(tts, 3))
            show('TTS_PROBE_STATUS', 'PASS')
        else:
            show('TTS_PROBE_STATUS', 'NO_CONTENT')
    except TimeoutError:
        show('TTS_PROBE_STATUS', 'TIMEOUT')
    except Exception:
        show('TTS_PROBE_STATUS', 'ERROR')
    finally:
        signal.alarm(0)
    if llm and llm[1] is not None and tts is not None:
        if llm[1] >= 8 and tts >= 5: category = 'BOTH_SLOW'
        elif llm[1] >= 8: category = 'SLOW_LLM'
        elif tts >= 5: category = 'SLOW_TTS'
        else: category = 'MIXED_OR_OTHER'
        show('CANDIDATE', category)
    show('SCOPE', 'SYNTHETIC_SINGLE_PROMPT_NOT_SAME_AS_REAL_SESSION')
    show('FINISHED', 'PASS')

if __name__ == '__main__':
    try:
        main()
    except Exception:
        show('DIAG_STATUS', 'ERROR')
'''
REPORT_RE = re.compile(r'^VOICE_PROFILE_([A-Z0-9_]+)=([A-Z0-9_.:-]{1,80})$')
REPORT_KEYS = {
    'CONFIG_SCOPE', 'LLM_ADAPTER', 'TTS_ADAPTER', 'INTENT_TOOLS',
    'MODEL_CONFIG_MAX_TOKENS', 'OFFICIAL_OPENAI_STREAM_TRUE',
    'EDGE_SYNTHESIS_WHOLE_SENTENCE', 'CONFIG_AUDIT', 'API_REQUESTS',
    'PROFILE_SCOPE', 'MEASURE_STATUS', 'LLM_FIRST_CONTENT_S',
    'LLM_FIRST_CLAUSE_S', 'LLM_PROBE_STATUS', 'TTS_FULL_SEGMENT_S',
    'TTS_PROBE_STATUS', 'CANDIDATE', 'SCOPE', 'FINISHED', 'DIAG_STATUS'
}

def docker(args, **opts):
    return subprocess.run(['docker', *args], capture_output=True, text=True,
                          encoding='utf-8', errors='replace',
                          timeout=opts.pop('timeout', 30), **opts)

def run(mode):
    try:
        before = docker(['inspect', SERVER])
        if before.returncode:
            print('VOICE_PROFILE_BLOCKED=CONTAINER_NOT_FOUND')
            return 1
        doc = json.loads(before.stdout)[0]
        if not doc['State']['Running']:
            print('VOICE_PROFILE_BLOCKED=CONTAINER_STOPPED')
            return 1
        identity = (doc['Id'], doc['State']['StartedAt'])
        command = ['exec', '-i', '-e', 'PYTHONPATH=/opt/xiaozhi-esp32-server',
                   '-w', '/opt/xiaozhi-esp32-server', SERVER, 'python3', '-B', '-', mode]
        result = docker(command, input=CONTAINER_PROGRAM, timeout=85)
        output = [line for line in result.stdout.splitlines()
                  if (m := REPORT_RE.fullmatch(line)) and m.group(1) in REPORT_KEYS]
        for line in output:
            print(line)
        if result.returncode:
            print('VOICE_PROFILE_BLOCKED=CONTAINER_PROBE_FAILED')
        after = docker(['inspect', SERVER])
        after_doc = json.loads(after.stdout)[0] if after.returncode == 0 else None
        if after_doc and (after_doc['Id'], after_doc['State']['StartedAt']) == identity:
            print('VOICE_PROFILE_EXISTING_CONTAINER_UNCHANGED=PASS')
        else:
            print('VOICE_PROFILE_EXISTING_CONTAINER_UNCHANGED=UNVERIFIED')
        print('VOICE_PROFILE_SECRETS_AND_PROMPTS_REDACTED=PASS')
        return 0 if result.returncode == 0 and output else 2
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError, IndexError):
        print('VOICE_PROFILE_BLOCKED=NONDESTRUCTIVE_PROBE_ERROR')
        return 2

def self_test():
    assert REPORT_RE.fullmatch('VOICE_PROFILE_LLM_FIRST_CONTENT_S=0.318')
    assert not REPORT_RE.fullmatch('VOICE_PROFILE_API_KEY=my-private-api-key')
    assert not REPORT_RE.fullmatch('VOICE_PROFILE_CONTENT=你好')
    assert 'docker restart' not in CONTAINER_PROGRAM
    assert 'docker compose' not in CONTAINER_PROGRAM
    assert 'max_retries=0' in CONTAINER_PROGRAM
    assert "'--audit'" in CONTAINER_PROGRAM
    assert "'--measure'" in CONTAINER_PROGRAM
    compile(CONTAINER_PROGRAM, 'isolated-in-container-profile', 'exec')
    # Test real execution protocol with mock providers: no network, keys or files.
    import io
    import contextlib
    env = {'__name__': 'unit-test'}
    exec(CONTAINER_PROGRAM, env)
    env['config'] = lambda: {
        'selected_module': {'LLM':'GenericGPTLLM','TTS':'EdgeTTS','Intent':'nointent'},
        'LLM': {'GenericGPTLLM':{'type':'openai','max_tokens':256}},
        'TTS': {'EdgeTTS':{'voice':'CI_ONLY_FAKE_VOICE'}}}
    env['llm_probe_capture'] = lambda cfg: ('PASS', 0.7, 1.1)
    async def fake_tts(cfg):
        return True
    env['tts_probe_capture'] = fake_tts
    argv = sys.argv
    try:
        for mode in ('--audit', '--measure'):
            sys.argv = ['ci', mode]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                env['main']()
            result = buf.getvalue()
            assert 'VOICE_PROFILE_CONFIG_AUDIT=PASS' in result
            if mode == '--audit':
                assert 'VOICE_PROFILE_API_REQUESTS=0' in result
                assert 'VOICE_PROFILE_LLM_FIRST_CONTENT_S=' not in result
            else:
                assert 'VOICE_PROFILE_LLM_FIRST_CONTENT_S=0.700' in result
                assert 'VOICE_PROFILE_LLM_FIRST_CLAUSE_S=1.100' in result
                assert 'VOICE_PROFILE_TTS_PROBE_STATUS=PASS' in result
                assert 'VOICE_PROFILE_FINISHED=PASS' in result
    finally:
        sys.argv = argv
    print('VOICE_PROFILE_SYNTHETIC_SECURITY_AND_SYNTAX_PASS')

def main():
    p = argparse.ArgumentParser()
    x = p.add_mutually_exclusive_group(required=True)
    x.add_argument('--audit', action='store_true', help='Read-only config inventory, no provider calls')
    x.add_argument('--measure', action='store_true', help='One short LLM API request (may charge) + one EdgeTTS request')
    x.add_argument('--self-test', action='store_true')
    args = p.parse_args()
    if args.self_test:
        self_test()
    else:
        raise SystemExit(run('--measure' if args.measure else '--audit'))

if __name__ == '__main__':
    main()
