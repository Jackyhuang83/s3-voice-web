#!/usr/bin/env python3
"""Read-only XiaoZhi v0.9.8 voice latency classifier.

Uses existing server logs; prints only counts and aggregate durations, NEVER
messages, connection IDs, session IDs, request URLs, audio or credentials.
No LLM/TTS calls, container restarts or configuration changes.
"""
import argparse
from collections import defaultdict
from datetime import datetime
from statistics import median
import re
import subprocess

SERVER = "s3-voice-ai-server"
APP_RE = re.compile(
    r"(?P<time>\\d{6} \\d{2}:\\d{2}:\\d{2})"
    r"\\[(?P<conn>[^]\\r\\n]{1,110})\\]"
    r"\\[(?P<tag>[^]\\r\\n]{1,110})\\]-"
)
DOCKER_TIME_RE = re.compile(r"^(\\d{4}-\\d\\d-\\d\\dT\\S+)\\s+")
LOG_LIMIT = 12000
MAX_SECONDS = 300


def classify(lines):
    starts = defaultdict(list)
    prepared = defaultdict(list)
    timings = []
    counters = {"model": 0, "first": 0, "first_sent": 0}
    for line in lines:
        m = APP_RE.search(line)
        if not m:
            continue
        # Docker writes a monotonic timestamp for every line, including app
        # logs that are only second-resolution. Only elapsed deltas are used.
        clock = DOCKER_TIME_RE.match(line)
        if clock:
            try:
                when = datetime.fromisoformat(clock.group(1).replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
        else:
            try:
                when = datetime.strptime(m.group("time"), "%y%m%d %H:%M:%S").timestamp()
            except ValueError:
                continue
        conn = m.group("conn")  # strictly transient correlation; never printed
        content = line[m.end():]
        tag = m.group("tag")
        if "大模型收到用户消息" in content and "connection" in tag:
            counters["model"] += 1
            starts[conn].append(when)
        elif "发送第一段语音:" in content and "sendAudioHandle" in tag:
            counters["first"] += 1
            pending = starts.get(conn, [])
            if pending:
                started = pending.pop(0)
                delta = when - started
                if 0 <= delta <= MAX_SECONDS:
                    timings.append(delta)
                    prepared[conn].append(when)
        elif "发送音频消息: SentenceType.FIRST" in content and "sendAudioHandle" in tag:
            counters["first_sent"] += 1
    return counters, timings


def report(counters, times):
    print("VOICE_LOG_READ_ONLY=PASS")
    print("VOICE_LOG_CONTENT_OR_IDS_EXPOSED=NO")
    print("VOICE_MODEL_REQUEST_COUNT=" + str(counters["model"]))
    print("VOICE_FIRST_AUDIO_PREP_COUNT=" + str(counters["first"]))
    print("VOICE_FIRST_SENT_MARKER_COUNT=" + str(counters["first_sent"]))
    if not times:
        print("VOICE_MODEL_TO_FIRST_AUDIO_LOG=INSUFFICIENT_MATCHED_EVENTS")
        print("VOICE_NEXT=NEED_EXPLICIT_TIMING_FROM_SERVER_OR_MORE_RECENT_CALL")
        return
    fmt = lambda x: f"{x:.1f}"
    print("VOICE_MODEL_TO_FIRST_AUDIO_LOG_N=" + str(len(times)))
    print("VOICE_MODEL_TO_FIRST_AUDIO_LOG_MEDIAN_S=" + fmt(median(times)))
    print("VOICE_MODEL_TO_FIRST_AUDIO_LOG_MAX_S=" + fmt(max(times)))
    recent = times[-3:]
    print("VOICE_MODEL_TO_FIRST_AUDIO_LOG_LAST3_S=" + ",".join(map(fmt, recent)))
    if median(recent) >= 10:
        print("VOICE_BOTTLENECK_CANDIDATE=LLM_OR_TTS_BACKEND")
    else:
        print("VOICE_BOTTLENECK_CANDIDATE=BACKEND_TIMING_NOT_ENOUGH_TO_EXPLAIN_20S")
    print("VOICE_TIMING_SCOPE=GPT_REQUEST_TO_FIRST_AUDIO_LOG_APPROX_NOT_TOKEN_LEVEL")


def self_test():
    def row(t, conn, tag, phrase):
        return f"2026-12-01T14:00:{t:02d}.000000000Z 261201 22:00:{t:02d}[{conn}][{tag}]-INFO-{phrase}"
    lines = [
        row(0, "privateid1", "core.connection", "大模型收到用户消息: private speech one"),
        row(1, "privateid2", "core.connection", "大模型收到用户消息: private speech two"),
        row(21, "privateid1", "core.handle.sendAudioHandle", "发送第一段语音: secret one"),
        row(22, "privateid2", "core.handle.sendAudioHandle", "发送第一段语音: secret two"),
        row(24, "privateid1", "core.handle.sendAudioHandle", "发送音频消息: SentenceType.FIRST, foo"),
    ]
    counters, timings = classify(lines)
    assert counters == {"model": 2, "first": 2, "first_sent": 1}
    assert timings == [21.0, 21.0], timings
    print("VOICE_LOG_PARSER_SYNTHETIC_CORRELATION_PASS")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
        return
    # No request payload or API keys: only existing buffered Docker logs.
    try:
        cmd = ["docker", "logs", "--timestamps", "--since", "90m",
               "--tail", str(LOG_LIMIT), SERVER]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        print("VOICE_LOG_READ_ONLY=BLOCKED_DOCKER_UNAVAILABLE")
        return
    if proc.returncode:
        print("VOICE_LOG_READ_ONLY=BLOCKED_SERVER_LOG_UNAVAILABLE")
        return
    counters, times = classify(proc.stdout.splitlines()+proc.stderr.splitlines())
    report(counters, times)


if __name__ == "__main__":
    main()
