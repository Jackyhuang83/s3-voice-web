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
import re
from urllib.parse import urlsplit

def show(key, value):
    allowed = {"PASS", "YES", "NO", "UNAVAILABLE", "SKIPPED", "UNSUPPORTED",
               "OPENAI_COMPAT", "EDGE_TTS", "NON_EDGE_TTS", "OTHER_LLM",
               "MANAGER_CONFIG", "LOCAL_CONFIG", "NO_CONTENT", "ERROR",
               "TIMEOUT", "UNKNOWN", "ON", "OFF", "SLOW_LLM", "SLOW_TTS",
               "BOTH_SLOW", "MIXED_OR_OTHER", "PROVIDER_READY",
               "SYNTHETIC_SINGLE_PROMPT_NOT_SAME_AS_REAL_SESSION",
               "NO_STREAM_EVENTS", "LATE_FIRST_SSE_EVENT",
               "EARLY_REASONING_LATE_TEXT", "NO_VISIBLE_TEXT",
               "EARLY_EVENT_LATE_TEXT", "FIRST_TEXT_UNDER_8S",
               "ONE_SYNTHETIC_SHORT_REQUEST", "PRESENT", "ABSENT",
               "PROVIDER_INIT", "REQUEST_BUILD", "THINKING_POLICY",
               "STREAM_OPEN", "STREAM_READ", "STREAM_CLOSE",
               "SDK_API_ERROR", "SDK_TIMEOUT", "SDK_CONNECTION",
               "SDK_INVALID_REQUEST", "SDK_ACCESS_DENIED",
               "SDK_RATE_LIMITED", "SDK_SERVER_ERROR",
               "SDK_RESPONSE_INVALID", "MISSING_UPSTREAM_HELPER",
               "LOCAL_COMPAT_ERROR", "UNCLASSIFIED",
               "OPENAI_LOW", "QWEN_NO_THINK", "DEEPSEEK_NO_THINK",
               "OFFICIAL_DIRECT", "RELAY_UNVERIFIED", "ALLOWLIST_MATCH",
               "BLOCKED_UNSUPPORTED_MODEL", "BLOCKED_ALREADY_APPLIED",
               "PRELIMINARY_FASTER", "NOT_FASTER", "INSUFFICIENT_DATA",
               "PROVIDER_ERROR", "ONE_PER_VARIANT"}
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

def examine_raw_chunks(stream, started, clock=time.monotonic):
    """Observe only response timing and presence of fields, never their values."""
    first_event = first_reasoning = first_content = first_plain = first_clause = None
    events = reasoning_events = text_events = 0
    think_seen = False
    in_think = False
    for chunk in stream:
        elapsed = max(0.0, clock() - started)
        events += 1
        if first_event is None:
            first_event = elapsed
        choices = getattr(chunk, 'choices', None)
        delta = getattr(choices[0], 'delta', None) if choices else None
        if delta is None:
            if events >= 256:
                break
            continue
        extras = getattr(delta, 'model_extra', None)
        if not isinstance(extras, dict):
            extras = {}
        reasoning = any(
            getattr(delta, field, None) or extras.get(field)
            for field in ('reasoning_content', 'reasoning', 'thinking')
        )
        if reasoning:
            reasoning_events += 1
            if first_reasoning is None:
                first_reasoning = elapsed
        content = getattr(delta, 'content', None)
        if isinstance(content, str) and content:
            text_events += 1
            if first_content is None:
                first_content = elapsed
            # Detect common <think> markup without retaining the text.
            # A split XML tag or provider-private reasoning field might remain
            # invisible, so absence of marker is NOT proof of no reasoning.
            low = content.lower()
            if '<think>' in low:
                in_think = True
                think_seen = True
            if '</think>' in low:
                in_think = False
                think_seen = True
                low = low.split('</think>', 1)[1]
            if not in_think and low.strip():
                if first_plain is None:
                    first_plain = elapsed
                if any(c in low for c in '，。？！,.!?；;') and first_clause is None:
                    first_clause = elapsed
        if first_plain is not None and first_clause is not None:
            break
        if events >= 256:
            break
    if first_event is None:
        verdict = 'NO_STREAM_EVENTS'
    elif first_event >= 8:
        # Can mean model prefill/reasoning BEFORE emitting any SSE chunk,
        # or an upstream buffering proxy; cannot distinguish these here.
        verdict = 'LATE_FIRST_SSE_EVENT'
    elif first_reasoning is not None and (first_plain is None or first_plain >= 8):
        verdict = 'EARLY_REASONING_LATE_TEXT'
    elif first_plain is None:
        verdict = 'NO_VISIBLE_TEXT'
    elif first_plain >= 8:
        verdict = 'EARLY_EVENT_LATE_TEXT'
    else:
        verdict = 'FIRST_TEXT_UNDER_8S'
    return {
        'first_event': first_event,
        'first_reasoning': first_reasoning,
        'first_content': first_content,
        'first_plain': first_plain,
        'first_clause': first_clause,
        'events': events,
        'reasoning_events': reasoning_events,
        'text_events': text_events,
        'think_seen': think_seen,
        'verdict': verdict,
    }

class SafeStreamFailure(Exception):
    """Fixed-vocabulary problem classification; never expose error messages."""
    def __init__(self, phase, category, http_status=None):
        super().__init__("redacted")
        self.phase, self.category, self.http_status = phase, category, http_status

def classify_stream_exception(exc):
    name = type(exc).__name__
    if name in ('APITimeoutError', 'TimeoutError'):
        return 'SDK_TIMEOUT'
    if name in ('APIConnectionError', 'ConnectError', 'ReadError'):
        return 'SDK_CONNECTION'
    if name in ('RateLimitError',):
        return 'SDK_RATE_LIMITED'
    if name in ('BadRequestError', 'UnprocessableEntityError'):
        return 'SDK_INVALID_REQUEST'
    if name in ('AuthenticationError', 'PermissionDeniedError'):
        return 'SDK_ACCESS_DENIED'
    if name in ('InternalServerError',):
        return 'SDK_SERVER_ERROR'
    if name in ('APIResponseValidationError',):
        return 'SDK_RESPONSE_INVALID'
    if name in ('AttributeError', 'TypeError', 'ValueError', 'KeyError', 'ImportError'):
        return 'LOCAL_COMPAT_ERROR'
    if name in ('APIStatusError', 'OpenAIError', 'APIError'):
        return 'SDK_API_ERROR'
    return 'UNCLASSIFIED'

def trace_official_raw_stream(lcfg, request_options=None):
    # Use the exact upstream SDK object and model/provider configuration,
    # preserving existing supported thinking policy when available. Older
    # official images can lack _apply_thinking_disabled despite same tag name.
    phase = 'PROVIDER_INIT'
    try:
        from core.providers.llm.openai.openai import LLMProvider
        provider = LLMProvider({**lcfg, 'max_tokens': 64, 'timeout': 26})
        client = provider.client.with_options(max_retries=0)
        phase = 'REQUEST_BUILD'
        params = {
            'model': provider.model_name,
            'messages': [
                {'role':'system', 'content':'请用简短的中文回答，不要使用工具。'},
                {'role':'user', 'content':'用一句简短中文说声你好。'},
            ],
            'stream': True,
            'max_tokens': 64,
        }
        phase = 'THINKING_POLICY'
        policy = getattr(provider, '_apply_thinking_disabled', None)
        if policy is None:
            # If the pinned running server lacks this newer upstream helper,
            # omit extra_body just like its regular legacy response() path.
            policy_status = 'ABSENT'
        elif callable(policy):
            policy(params)
            policy_status = 'PRESENT'
        else:
            raise AttributeError('incompatible official provider policy')
        if request_options:
            for key, value in request_options.items():
                if key == 'extra_body':
                    prior = params.get('extra_body') or {}
                    params['extra_body'] = {**prior, **value}
                else:
                    params[key] = value
        phase = 'STREAM_OPEN'
        started = time.monotonic()
        stream = client.chat.completions.create(**params)
        phase = 'STREAM_READ'
        try:
            metrics = examine_raw_chunks(stream, started)
        except Exception:
            # Preserve STREAM_READ as the failing stage rather than
            # accidentally attributing it to close() in finally.
            try:
                stream.close()
            except Exception:
                pass
            raise
        phase = 'STREAM_CLOSE'
        stream.close()
        return metrics, policy_status
    except Exception as exc:
        http_status = getattr(exc, 'status_code', None)
        if type(http_status) is not int or http_status not in (
            400, 401, 403, 404, 408, 409, 422, 429, 500, 502, 503, 504
        ):
            http_status = None
        raise SafeStreamFailure(
            phase, classify_stream_exception(exc), http_status
        ) from None



def choose_official_low_policy(lcfg):
    """Exact documented model-ID allowlist. No guessing on opaque aliases."""
    model = str(lcfg.get('model_name') or '').lower().strip()
    base = str(lcfg.get('base_url') or lcfg.get('url') or '')
    try:
        host = (urlsplit(base).hostname or '').lower()
    except ValueError:
        host = ''
    openai_ids = {
        'gpt-5.5', 'gpt-5.6', 'gpt-6-sol', 'gpt-6-astra',
        'gpt-6-luna', 'gpt-6.1-sol', 'gpt-6.2-sol',
        'gpt-6.2-astra',
    }
    qwen_ids = {
        'qwen3.6-plus', 'qwen3.6-plus-2026-04-02',
        'qwen3.6-flash', 'qwen3.6-flash-2026-04-16',
        'qwen3.7-plus', 'qwen3.7-plus-2026-05-26',
        'qwen3.7-flash', 'qwen3.7-flash-2026-07-15',
        'qwen3.7-max', 'qwen3.8-max', 'qwen3.8-max-0902',
        'qwen3.8-flash', 'qwen4-max',
    }
    deepseek_ids = {'deepseek-flash', 'deepseek-v4-pro'}
    if model in openai_ids:
        variant = {'reasoning_effort': 'low'}
        label = 'OPENAI_LOW'
        official = host == 'api.openai.com'
        already = False
    elif model in qwen_ids:
        variant = {'extra_body': {'enable_thinking': False}}
        label = 'QWEN_NO_THINK'
        official = host == 'dashscope.aliyuncs.com' or host == 'dashscope-intl.aliyuncs.com' or host.endswith('.maas.aliyuncs.com')
        already = official
    elif model in deepseek_ids:
        variant = {'extra_body': {'thinking': {'type': 'disabled'}}}
        label = 'DEEPSEEK_NO_THINK'
        official = host == 'api.deepseek.com'
        already = official
    else:
        return None
    return {
        'label': label,
        'variant': variant,
        'transport': 'OFFICIAL_DIRECT' if official else 'RELAY_UNVERIFIED',
        # Official XiaoZhi adapter auto-injects no-thinking on supported
        # native direct provider endpoints, so testing it twice is wasteful.
        'already': already,
    }

def compare_official_low(lcfg):
    """Two isolated matched short SDK requests; NEVER change live YAML."""
    plan = choose_official_low_policy(lcfg)
    if plan is None:
        show('AB_API_REQUEST_LIMIT', 0)
        show('AB_STATUS', 'BLOCKED_UNSUPPORTED_MODEL')
        return
    show('AB_POLICY', plan['label'])
    show('AB_TRANSPORT', plan['transport'])
    if plan['already']:
        show('AB_API_REQUEST_LIMIT', 0)
        show('AB_STATUS', 'BLOCKED_ALREADY_APPLIED')
        return
    show('AB_API_REQUEST_LIMIT', 2)
    report = []
    for name, overrides in [('BASELINE', None), ('LOW', plan['variant'])]:
        bounded_alarm()
        try:
            # Protect stdout/stderr from provider logs, exceptions and prompts.
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                stat, _policy = trace_official_raw_stream(lcfg, overrides)
            report.append(stat)
            if stat.get('first_event') is not None:
                show('AB_' + name + '_FIRST_EVENT_S', round(stat['first_event'], 3))
            if stat.get('first_plain') is not None:
                show('AB_' + name + '_FIRST_PLAIN_S', round(stat['first_plain'], 3))
            if stat.get('first_clause') is not None:
                show('AB_' + name + '_FIRST_CLAUSE_S', round(stat['first_clause'], 3))
            show('AB_' + name + '_DIAGNOSIS', stat['verdict'])
        except SafeStreamFailure as exc:
            show('AB_' + name + '_ERROR_PHASE', exc.phase)
            show('AB_' + name + '_ERROR_CLASS', exc.category)
            if exc.http_status is not None:
                show('AB_' + name + '_HTTP_STATUS', exc.http_status)
            show('AB_STATUS', 'PROVIDER_ERROR')
            return
        except TimeoutError:
            show('AB_' + name + '_ERROR_CLASS', 'SDK_TIMEOUT')
            show('AB_STATUS', 'PROVIDER_ERROR')
            return
        except Exception:
            show('AB_' + name + '_ERROR_CLASS', 'UNCLASSIFIED')
            show('AB_STATUS', 'PROVIDER_ERROR')
            return
        finally:
            signal.alarm(0)
    base = report[0].get('first_plain')
    low = report[1].get('first_plain')
    if base is None or low is None:
        show('AB_DECISION', 'INSUFFICIENT_DATA')
    elif low <= 8.0 and low <= base - 3.0:
        show('AB_DECISION', 'PRELIMINARY_FASTER')
    else:
        show('AB_DECISION', 'NOT_FASTER')
    show('AB_SAMPLE_SCOPE', 'ONE_PER_VARIANT')
    show('AB_STATUS', 'PASS')

def emit_trace(metrics):
    for key, value in (
        ('RAW_FIRST_EVENT_S', metrics['first_event']),
        ('RAW_FIRST_REASONING_S', metrics['first_reasoning']),
        ('RAW_FIRST_CONTENT_S', metrics['first_content']),
        ('RAW_FIRST_PLAIN_TEXT_S', metrics['first_plain']),
        ('RAW_FIRST_PUNCTUATION_S', metrics['first_clause']),
        ('RAW_EVENT_COUNT', metrics['events']),
        ('RAW_REASONING_EVENT_COUNT', metrics['reasoning_events']),
        ('RAW_TEXT_EVENT_COUNT', metrics['text_events']),
    ):
        if value is not None:
            show(key, round(value, 3) if isinstance(value, float) else value)
    show('RAW_THINK_TAG_SEEN', 'YES' if metrics['think_seen'] else 'NO')
    show('RAW_DIAGNOSIS', metrics['verdict'])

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
    if mode == '--compare-low':
        if not llm_ok:
            show('AB_STATUS', 'BLOCKED_UNSUPPORTED_MODEL')
            show('AB_API_REQUEST_LIMIT', 0)
            return
        compare_official_low(lcfg)
        return
    if mode == '--trace-stream':
        if not llm_ok:
            show('TRACE_STATUS', 'UNSUPPORTED')
            return
        show('TRACE_STATUS', 'PROVIDER_READY')
        show('TRACE_API_REQUEST_LIMIT', 1)
        bounded_alarm()
        try:
            # Exceptions and original SDK logging never leave this process.
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                stats, policy_status = trace_official_raw_stream(lcfg)
            show('TRACE_POLICY_STATUS', policy_status)
            emit_trace(stats)
            show('TRACE_STATUS', 'PASS')
        except SafeStreamFailure as exc:
            show('TRACE_ERROR_PHASE', exc.phase)
            show('TRACE_ERROR_CLASS', exc.category)
            if exc.http_status is not None:
                show('TRACE_HTTP_STATUS', exc.http_status)
            show('TRACE_STATUS', 'ERROR')
        except TimeoutError:
            show('TRACE_ERROR_CLASS', 'SDK_TIMEOUT')
            show('TRACE_STATUS', 'TIMEOUT')
        except Exception:
            show('TRACE_ERROR_CLASS', 'UNCLASSIFIED')
            show('TRACE_STATUS', 'ERROR')
        finally:
            signal.alarm(0)
        show('TRACE_SCOPE', 'ONE_SYNTHETIC_SHORT_REQUEST')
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
    'TTS_PROBE_STATUS', 'CANDIDATE', 'SCOPE', 'FINISHED', 'DIAG_STATUS',
    'TRACE_STATUS', 'TRACE_API_REQUEST_LIMIT', 'TRACE_SCOPE',
    'RAW_FIRST_EVENT_S', 'RAW_FIRST_REASONING_S',
    'RAW_FIRST_CONTENT_S', 'RAW_FIRST_PLAIN_TEXT_S',
    'RAW_FIRST_PUNCTUATION_S', 'RAW_EVENT_COUNT',
    'RAW_REASONING_EVENT_COUNT', 'RAW_TEXT_EVENT_COUNT',
    'RAW_THINK_TAG_SEEN', 'RAW_DIAGNOSIS',
    'AB_POLICY', 'AB_TRANSPORT', 'AB_API_REQUEST_LIMIT',
    'AB_STATUS', 'AB_DECISION', 'AB_SAMPLE_SCOPE',
    'AB_BASELINE_FIRST_EVENT_S', 'AB_BASELINE_FIRST_PLAIN_S',
    'AB_BASELINE_FIRST_CLAUSE_S', 'AB_BASELINE_DIAGNOSIS',
    'AB_BASELINE_ERROR_PHASE', 'AB_BASELINE_ERROR_CLASS',
    'AB_BASELINE_HTTP_STATUS', 'AB_LOW_FIRST_EVENT_S',
    'AB_LOW_FIRST_PLAIN_S', 'AB_LOW_FIRST_CLAUSE_S',
    'AB_LOW_DIAGNOSIS', 'AB_LOW_ERROR_PHASE',
    'AB_LOW_ERROR_CLASS', 'AB_LOW_HTTP_STATUS',
    'TRACE_ERROR_PHASE', 'TRACE_ERROR_CLASS', 'TRACE_HTTP_STATUS',
    'TRACE_POLICY_STATUS'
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
    assert "'--trace-stream'" in CONTAINER_PROGRAM
    assert "'--compare-low'" in CONTAINER_PROGRAM
    import io
    import contextlib
    from types import SimpleNamespace
    def fake_stream(events):
        for event in events:
            yield SimpleNamespace(choices=[
                SimpleNamespace(delta=SimpleNamespace(**event))])
    timeline = iter([1.0, 2.0, 12.0])
     # Audit pure timing classification with no vendor API access.
    env1 = {'__name__': 'unit-test'}
    exec(CONTAINER_PROGRAM, env1)
    scored = env1['examine_raw_chunks'](
        fake_stream([
            {'reasoning_content':'(never printed)', 'content':None},
            {'reasoning_content':'(never printed)', 'content':None},
            {'content':'你好。'}
        ]), 0.0, clock=lambda: next(timeline))
    assert scored['verdict'] == 'EARLY_REASONING_LATE_TEXT', scored
    assert scored['first_reasoning'] == 1.0
    assert scored['first_plain'] == 12.0
    assert scored['events'] == 3
    t2 = iter([19.428])
    delayed = env1['examine_raw_chunks'](
        fake_stream([{'content':'你好。'}]), 0.0, clock=lambda: next(t2))
    assert delayed['verdict'] == 'LATE_FIRST_SSE_EVENT', delayed
    t3 = iter([0.15, 0.40])
    fast = env1['examine_raw_chunks'](
        fake_stream([{'content':'<think>abc'}, {'content':'</think>你好。'}]),
        0.0, clock=lambda: next(t3))
    assert fast['think_seen'] is True
    assert fast['first_plain'] == 0.40
    outbuf = io.StringIO()
    with contextlib.redirect_stdout(outbuf):
        env1['emit_trace'](scored)
    assert 'never printed' not in outbuf.getvalue()
    assert 'VOICE_PROFILE_RAW_DIAGNOSIS=EARLY_REASONING_LATE_TEXT' in outbuf.getvalue()
    assert not REPORT_RE.fullmatch('VOICE_PROFILE_RAW_CONTENT=secret')
    assert REPORT_RE.fullmatch('VOICE_PROFILE_RAW_FIRST_EVENT_S=0.318')
    compile(CONTAINER_PROGRAM, 'isolated-in-container-profile', 'exec')
    # Test real execution protocol with mock providers: no network, keys or files.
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
    env['trace_official_raw_stream'] = lambda cfg, opts=None: ({
        'first_event': 1.0, 'first_reasoning': 2.0,
        'first_content': 12.0, 'first_plain': 12.0,
        'first_clause': 12.0, 'events': 3,
        'reasoning_events': 2, 'text_events': 1,
        'think_seen': False, 'verdict': 'EARLY_REASONING_LATE_TEXT'
    }, 'ABSENT')
    class MockSourceError(Exception):
        pass
    assert env1['classify_stream_exception'](AttributeError('private')) == 'LOCAL_COMPAT_ERROR'
    assert env1['classify_stream_exception'](MockSourceError('private')) == 'UNCLASSIFIED'
    assert env1['classify_stream_exception'](TimeoutError('private')) == 'SDK_TIMEOUT'
    # Official support is model-specific: never guess on proxy aliases.
    select = env1['choose_official_low_policy']
    for model, expected in (
        ('gpt-6.2-astra', 'OPENAI_LOW'),
        ('gpt-6.2-sol', 'OPENAI_LOW'),
        ('qwen3.6-flash', 'QWEN_NO_THINK'),
        ('deepseek-flash', 'DEEPSEEK_NO_THINK'),
    ):
        plan = select({'model_name':model, 'base_url':'https://relay.example/v1'})
        assert plan['label'] == expected and plan['transport'] == 'RELAY_UNVERIFIED'
    for model in ('custom-reasoner-proxy', 'qwen3.6-27b', 'gpt-6.7-astra', ''):
        assert select({'model_name': model, 'base_url':'https://relay.example/v1'}) is None
    assert select({'model_name':'qwen3.6-flash', 'base_url':'https://dashscope.aliyuncs.com/compatible-mode/v1'})['already'] is True
    # Exercise the actual low-level SDK adapter through a fake legacy image,
    # not just a mocked trace return. The legacy provider has NO policy method.
    import types
    upstream_name = 'core.providers.llm.openai.openai'
    orig_module = sys.modules.get(upstream_name)
    created = []
    class FakeClient:
        def with_options(self, *, max_retries):
            assert max_retries == 0
            return self
        @property
        def chat(self):
            return self
        @property
        def completions(self):
            return self
        def create(self, **params):
            assert params['stream'] is True
            assert params['max_tokens'] == 64
            assert 'extra_body' not in params
            created.append(1)
            return fake_stream([{'content':'你好。'}])
    class LegacyProvider:
        def __init__(self, cfg):
            self.model_name = 'ci-only-not-real'
            self.client = FakeClient()
    fake_upstream = types.ModuleType(upstream_name)
    fake_upstream.LLMProvider = LegacyProvider
    try:
        sys.modules[upstream_name] = fake_upstream
        stats, old_policy = env1['trace_official_raw_stream']({'type':'openai'})
        assert old_policy == 'ABSENT'
        assert stats['first_plain'] is not None
        assert len(created) == 1, 'one fake SDK stream, no retries'
    finally:
        if orig_module is None:
            del sys.modules[upstream_name]
        else:
            sys.modules[upstream_name] = orig_module
    # Exercise control/LOW sequence with mock benchmark only; no API calls.
    mock_times = iter([20.5, 2.5])
    env['config'] = lambda: {
        'selected_module': {'LLM':'GenericGPTLLM','TTS':'EdgeTTS','Intent':'nointent'},
        'LLM': {'GenericGPTLLM': {
            'type':'openai', 'model_name':'gpt-6.2-sol',
            'base_url':'https://private-relay.example/v1',
            'max_tokens':256}},
        'TTS': {'EdgeTTS': {'voice':'CI_ONLY_FAKE_VOICE'}}
    }
    def mock_compare(cfg, overrides=None):
        t = next(mock_times)
        return ({
            'first_event': min(t, 1.0), 'first_plain': t,
            'first_clause': t, 'verdict':'EARLY_EVENT_LATE_TEXT',
        }, 'PRESENT')
    argv = sys.argv
    try:
        sys.argv = ['ci', '--compare-low']
        env['trace_official_raw_stream'] = mock_compare
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            env['main']()
        result = buf.getvalue()
        assert 'VOICE_PROFILE_AB_POLICY=OPENAI_LOW' in result
        assert 'VOICE_PROFILE_AB_TRANSPORT=RELAY_UNVERIFIED' in result
        assert 'VOICE_PROFILE_AB_BASELINE_FIRST_PLAIN_S=20.500' in result
        assert 'VOICE_PROFILE_AB_LOW_FIRST_PLAIN_S=2.500' in result
        assert 'VOICE_PROFILE_AB_DECISION=PRELIMINARY_FASTER' in result
        assert 'VOICE_PROFILE_AB_API_REQUEST_LIMIT=2' in result
        assert 'VOICE_PROFILE_AB_STATUS=PASS' in result
        # Restore existing deterministic one-shot fake after A/B branch.
        env['config'] = lambda: {
            'selected_module': {'LLM':'GenericGPTLLM','TTS':'EdgeTTS','Intent':'nointent'},
            'LLM': {'GenericGPTLLM':{'type':'openai','max_tokens':256}},
            'TTS': {'EdgeTTS':{'voice':'CI_ONLY_FAKE_VOICE'}}
        }
        env['trace_official_raw_stream'] = lambda cfg, opts=None: ({
            'first_event': 1.0, 'first_reasoning': 2.0,
            'first_content': 12.0, 'first_plain': 12.0,
            'first_clause': 12.0, 'events': 3,
            'reasoning_events': 2, 'text_events': 1,
            'think_seen': False, 'verdict': 'EARLY_REASONING_LATE_TEXT'
        }, 'ABSENT')
        for mode in ('--audit', '--measure', '--trace-stream'):
            sys.argv = ['ci', mode]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                env['main']()
            result = buf.getvalue()
            assert 'VOICE_PROFILE_CONFIG_AUDIT=PASS' in result
            if mode == '--audit':
                assert 'VOICE_PROFILE_API_REQUESTS=0' in result
                assert 'VOICE_PROFILE_LLM_FIRST_CONTENT_S=' not in result
            elif mode == '--trace-stream':
                assert 'VOICE_PROFILE_TRACE_API_REQUEST_LIMIT=1' in result
                assert 'VOICE_PROFILE_RAW_FIRST_EVENT_S=1.000' in result
                assert 'VOICE_PROFILE_RAW_DIAGNOSIS=EARLY_REASONING_LATE_TEXT' in result
                assert 'VOICE_PROFILE_TRACE_STATUS=PASS' in result
                assert 'VOICE_PROFILE_TRACE_POLICY_STATUS=ABSENT' in result
                assert 'VOICE_PROFILE_TTS_PROBE_STATUS=' not in result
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
    x.add_argument('--compare-low', action='store_true',
                   help='Two short chargeable control/low-reasoning calls; strict official model-ID allowlist')
    x.add_argument('--trace-stream', action='store_true',
                   help='One short chargeable model request; inspect raw SSE metadata timing only')
    x.add_argument('--self-test', action='store_true')
    args = p.parse_args()
    if args.self_test:
        self_test()
    else:
        raise SystemExit(run('--compare-low' if args.compare_low else
                             '--trace-stream' if args.trace_stream else
                             '--measure' if args.measure else '--audit'))

if __name__ == '__main__':
    main()
