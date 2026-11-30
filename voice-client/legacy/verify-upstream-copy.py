#!/usr/bin/env python3
"""CI only: enforce byte-for-byte 2026-11-28 working voice source plus whitelisted path/auth changes.

Run against three SHA-pinned historical blobs from s3-voice-4b-proxy/fba9f4a.
Never pulls secrets, production state, or Docker. No source regeneration.
"""
import pathlib
import subprocess
import sys

old = pathlib.Path(sys.argv[1])
current = pathlib.Path(__file__).parent
expected_blobs = {
    "audio-ui.mjs": "65d2dfc95000f84c67d6b121955cf9801dc1400a",
    "audio-opus.mjs": "28be6272ac2c62ae3bd3fef06084678388c30486",
    "audio-worklet.js": "aef4afb0abecb0337a08c54baa22b22112c4acd9",
}
for name, expected in expected_blobs.items():
    src = old / name
    result = subprocess.run(
        ["git", "hash-object", str(src)], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert result == expected, f"untrusted historical upstream source {name}"

opus = (old / "audio-opus.mjs").read_text()
old_import = 'from "./vendor/libopus/dist/index.js";'
assert opus.count(old_import) == 1
opus = opus.replace(old_import, 'from "../vendor/libopus-wasm.js";')
assert (current / "audio-opus.mjs").read_text() == opus, "unapproved codec changes"

assert (current / "audio-worklet.js").read_bytes() == (
    old / "audio-worklet.js"
).read_bytes(), "unapproved worklet changes"

original = (old / "audio-ui.mjs").read_text()
worklet_old = '"/webui/audio-worklet.js"'
ws_old = 'new WebSocket("wss://" + location.host + "/webui/ws")'
guard = '  if (document.getElementById("chatView").hidden) throw new Error("请先登录");'
footer = """  } finally {
    button.disabled = false;
  }
});"""
for fragment in (worklet_old, ws_old, guard, footer):
    assert original.count(fragment) == 1, "unexpected historical audio-ui anchor"
expected_ui = original.replace(worklet_old, '"/voice/legacy/audio-worklet.js"')
expected_ui = expected_ui.replace(
    ws_old,
    'new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/voice/ws")',
)
expected_ui = expected_ui.replace(guard, guard + """
  // Minimal existing-owner-Auth adapter; never handle or store Cookie here.
  const ownerCheck = await fetch("/voice/api/session", {
    credentials: "same-origin", cache: "no-store", redirect: "error"
  });
  if (ownerCheck.status !== 200 ||
      (await ownerCheck.json()).authenticated !== true) {
    window.dispatchEvent(new Event("s3voice-owner-session-expired"));
    throw new Error("语音会话已过期");
  }""")
expected_ui = expected_ui.replace(footer, """  } finally {
    // An owner logout racing the original async mic startup cannot
    // re-enable the button after the owner page is hidden.
    button.disabled = document.getElementById("chatView")?.hidden !== false;
  }
});""")
assert (current / "audio-ui.mjs").read_text() == expected_ui, (
    "audio-ui changed outside two route mappings, original Auth session gate, "
    "and async button logout guard"
)
print("VOICE_P2_1_ORIGINAL_20261128_AUDIO_MODULES_SHA_PINNED_MINIMUM_ADAPTATION_PASS")
