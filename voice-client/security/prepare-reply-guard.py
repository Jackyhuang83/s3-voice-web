#!/usr/bin/env python3
"""Minimal XiaoZhi browser reply deadline adapter; no automatic retry."""
from pathlib import Path
import runpy

GUARD = '''// P4 reply deadline: close the existing voice session, never retry a model call.
function clearReplyDeadline(state) {
  clearTimeout(state.replyTimer);
  state.replyTimer = null;
}
function armReplyDeadline(state, first) {
  clearReplyDeadline(state);
  if (state.cancelled || current !== state || !state.ready ||
      !state.speaking || state.ttsStopped) return;
  const firstSeconds = ({none:30,low:30,medium:60,high:120})[state.reasoningEffective] || 30;
  const seconds = first ? firstSeconds : 30;
  const timer = setTimeout(() => {
    if (state.replyTimer !== timer || state.cancelled || current !== state ||
        !state.ready || !state.speaking || state.ttsStopped) return;
    stopVoice(state);
    status(first ? "AI 回复超时，语音已停止，请重新开始语音" :
                   "AI 音频传输超时，语音已停止，请重新开始语音");
  }, seconds * 1000);
  state.replyTimer = timer;
}
'''

def patch(x):
    def once(a,b):
        nonlocal x
        if x.count(a)!=1:
            raise ValueError('REPLY_GUARD_ANCHOR')
        x=x.replace(a,b,1)
    once('async function openVoice() {',GUARD+'\nasync function openVoice() {')
    once('''        if (message.state === "start") {
          state.ttsStopped = false;''','''        if (message.state === "start") {
          if (state.speaking && !state.ttsStopped) return;
          state.ttsStopped = false;''')
    once('          state.audioPacketsInTurn = 0;\n',
         '          state.audioPacketsInTurn = 0;\n          armReplyDeadline(state,true);\n')
    once('          state.received++;\n          pumpPlayback(state);',
         '          state.received++;\n          armReplyDeadline(state,false);\n          pumpPlayback(state);')
    once('''        if (message.state === "stop") {
          state.ttsStopped = true;''','''        if (message.state === "stop") {
          clearReplyDeadline(state);
          state.ttsStopped = true;''')
    once('  state.cancelled = true;\n  state.ready = false;',
         '  state.cancelled = true;\n  state.ready = false;\n  clearReplyDeadline(state);')
    once('AI 正在回答｜识别→TTS启动 ', 'AI 正在回答｜等待首段语音 · 状态通知间隔 ')
    return x


def candidates(root):
    rec=runpy.run_path(str(Path(root)/'voice-client/security/prepare-recorder-candidate.py'))
    return {name: (base,patch(base)) for name,base in (
        ('wake-lock',rec['wake_lock_candidate']()),
        ('native-lifecycle',rec['lifecycle_candidate']()),
    )}
