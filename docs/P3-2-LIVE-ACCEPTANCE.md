# P3-2 official Open WebUI live acceptance — 2026-11-29
## Historical evidence audit: old XiaoZhi-backed WebUI DID speak (2026-11-27/28)

The owner recalled that the earlier homebuilt webpage voice used existing xiaozhi-server. This is verified from immutable Git history in the old repository:

- Historical recovery commit fba9f4a77a665842baade41f4c27637223e659ea (Jackyhuang83/s3-voice-4b-proxy), prior to deletion commit 62c900efbe8027139920da3d61ad39c309051573 (PR #65). Git history still contains the deleted WebUI source.
- docs/ai/P2-WEBUI-AUDIO.md explicitly documents **2026-11-28 owner-observed at least one successful full iPhone Safari voice turn**, while also recording intermittent recognition failure, slow replies, and **no 10-minute continuous voice acceptance**. Hence historic "ever worked" = YES; "fully stable" = NO.
- webui/audio-ui.mjs describes a distinct voice pipeline: Safari Mic -> AudioWorklet PCM resampling -> mature libopus-wasm@0.4.1 (raw Opus 16kHz mono/60ms) -> secure browser /webui/ws -> bounded Caddy authenticated proxy -> existing xiaozhi-server v0.9.8 (VoskASR/GenericGPTLLM/EdgeTTS) -> server-side STT/TTS messages and raw Opus bytes -> browser playback. The server handles the actual speech and AI processing. Call was half-duplex while TTS played; barge-in not accepted.
- deploy/ai/webui/Caddyfile.fragment forwards /webui/ws to s3-voice-ai-server:8000/xiaozhi/v1/ behind owner forward_auth; tools/ai/webui_auth.py lines 202-240 obtains the internal short-lived WS token through private OTA. No user-facing device credentials.
- Historic browser text chat was separate: webui/app.js called /webui/api/chat (SSE). That older xiaozhi voice did not automatically share the current official Open WebUI message history, source citations or LLM settings.
- Current official Open WebUI v0.13.5 is a different right-call architecture: Safari MediaRecorder -> local faster-whisper -> chat -> browser speechSynthesis. Old XiaoZhi voice success does not mean the present CallOverlay already works, and a simple admin toggle cannot swap it to XiaoZhi.
- The mature official xinnan-tech/xiaozhi-esp32-server repository also has a browser digital-human module (main/digital-human/README.md, index.html and js/core/network/websocket.js) that can be considered for reuse. Its exact compatibility with the pinned 0.9.8 server, browser authentication, iPhone Safari, and CPU/RAM must be verified before any deployment or integration.
- Safety constraint: preserve working text, image, DDGS, private access and A03/A04/4B. No restoring deleted homegrown runtime, changing production routes, restarting containers or custom integration development just from this history audit.

Conclusion: owner's recollection is correct. Prefer investigating mature official XiaoZhi browser module reuse over speculative Whisper/TTS rewrites. Current Safari voice remains unaccepted.

## 2026-11-29: existing-call artifacts — five Safari MP4-in-WAV all yielded NONEMPTY Whisper text

**Real VPS forensic output after user observed RIGHT call had no persisted chat transcript:**
- 2-hour window: **0 existing audio files**, so no call in the latest two hours can be individually correlated.
- 12-hour window: **7 audio inputs** — five files named `.wav`, two `.webm`.
- **All seven have a nonempty corresponding Whisper transcript JSON (7/7)**.
- All five `.wav` files contain **MP4 ftyp bytes rather than RIFF/WAVE**, matching the exact official `CallOverlay.svelte` code that unconditionally wraps MediaRecorder bytes as `audio/wav`. **All five of those have NONEMPTY recognized text (5/5)**. Consequently *do not claim the MIME mismatch caused Whisper failure*; it is a real packaging defect/risk but this model processed those examples successfully.
- Prior 12-hour HTTP STT responses (seven HTTP 200) are consistent with the artifacts, but they are **aggregated and not uniquely bound to the owner's last call**.
- Owner confirmed the right call produced no visible user/assistant chat message; left microphone dictation and manual send both work.

**Current leading hypothesis:** Standard Call **client post-transcription path** (`CallOverlay.svelte` nonempty `res.text` → `submitPrompt` → `Chat.svelte submitHandler` and chat persistence) may be blocked or failing, or the most recent failed call never reached STT (2h cache lacks matching artifact). Browser TTS is downstream and must not be tuned until text messages exist. Inspect official `Chat.svelte` gates for selected model, deferred confirmation, folder routing and queued requests; none are proven causal by existing logs.

**Mature solutions check:** Official main and official v0.13.5 are byte-identical for `CallOverlay.svelte`, still using the same `recording.wav` / `audio/wav` wrapper and `submitPrompt(res.text,{_raw:true})` path; there is no confirmed upstream released fix for this exact issue. Upstream #33557 / PR #33558 had a separate new-chat Voice-tab-loss defect on the **dev** branch and was fixed 2026-11-02; do not confuse it with today's failure or blindly upgrade production.

**GDGS:** Keep official image unmodified, preserve working chat, voice input, image, search and public routing; no new manual tests, restarts or fork of Open WebUI based on these observations alone. Standard call remains FAIL. An optional mature official usability fallback is left-side dictation with `Instant Auto-Send After Voice Transcription` and independent response auto-playback; this is **not** continuous hands-free voice and must never be represented as completed call-mode acceptance. Next substantive step is a privacy-safe, uniquely-correlated transcript vs saved-chat audit *only if required/authorized*, or an upstream supported call-path fix when available.

## 2026-11-29 late: owner confirms RIGHT call leaves no message in chat

**Confirmed firsthand:** RIGHT continuous call showed three bouncing dots and "Thinking...", but after closing the call the chat contained **NO user transcript and NO model reply**. LEFT voice dictation succeeds: it transcribes, inserts text, manual send gets normal model answer. Do not ask for this evidence again.

**Causal boundaries:** Since no user message was created, the RIGHT call did not complete STT-to-chat submission. This does *not* establish whether it never sent audio, received an empty transcript, or failed at client-side chat submission. Last 12h STT HTTP 200 totals are aggregated and cannot be tied to this specific call. Browser TTS is not the correct first repair target; without user message or model response it has nothing to speak.

**Official source audit:** v0.13.5 CallOverlay.svelte calls transcribeAudio then submits only nonempty res.text; Thinking begins *before* transcription returns. It wraps the native MediaRecorder chunks as audio/wav and recording.wav even when Safari's actual recorder container could be MP4. The successful LEFT VoiceRecording.svelte preserves actual media MIME and matching extension. This is a plausible source-level incompatibility, not yet established by the owner's recorded bytes. Upstream main still uses the same wrapper; no released fix for this exact mismatch is confirmed. Earlier upstream microphone issues #18621 and #26974 do not prove a match to this particular failure. A second independent cause is frontend submitHandler returning a deferred/rejected status after successful STT, e.g. a pending chat action.

**Private, read-only evidence without another voice test:** Existing Open WebUI audio cache persists original transcriptions/<uuid>.<ext> and the corresponding Whisper-generated <uuid>.json. The same PR now includes deploy/openwebui/read-only-existing-call-artifacts.sh that counts recent WAV/MP4/WebM inputs, checks WAV container signatures (RIFF/MP4/WebM/Ogg), and counts whether a matching transcription JSON has **nonempty** recognized text, without printing filenames, transcripts, audio, UUIDs or secrets; no calls, uploads, redeploys or restarts. Counts are aggregate only and may not uniquely identify the owner's request.

**Acceptance/implementation constraints:** Do not alter working LEFT dictation, text, image, DDGS or public gateway. Do not custom-code a new call stack under GDGS unless explicitly approved after mature upstream alternatives have been exhausted. The browser continuous call still **FAIL**, PR #18 Draft.

## 2026-11-29: Critical user clarification — dictation works, CALL mode fails

**Real acceptance evidence:** Owner distinguished two distinct buttons at the right of the composer:
- **LEFT: Voice Input (mic)** successfully hears speech, transcribes it to text, and allows sending; the selected model responds normally. **PASS for standalone dictation + ordinary chat**, not for hands-free call mode.
- **RIGHT: Voice mode (call)** shows three bouncing dots / \`正在思考…\` but never completes an audible answer. **FAIL for hands-free call mode**.
- Do **not** reclassify the working left microphone as proof that the RIGHT call mode's recorded audio, STT result, model streaming or TTS succeeded. The left button may also honor the per-user \`Web API\` STT override whereas call mode uses the server's STT pathway.

**Exact official v0.13.5 source comparison:**
- \`src/lib/components/chat/MessageInput.svelte\` ~2102–2125 mounts the upstream \`VoiceRecording\` component for the left Voice Input button and places the transcription into the input text; ~3070–3105 is the Voice Input button, whereas ~3110–3180 is the distinct right-side Voice mode button.
- \`src/lib/components/chat/MessageInput/VoiceRecording.svelte\` ~252–296 negotiates a supported MediaRecorder MIME type \`audio/webm\` / \`audio/ogg\` / \`audio/mp4\` / \`audio/wav\`; it preserves the *actual* recorded MIME type and derives the matching upload extension.
- \`src/lib/components/chat/MessageInput/CallOverlay.svelte\` ~343 creates \`new MediaRecorder(audioStream)\` with the browser-selected MIME, but ~309–310 unconditionally repacks chunks as \`new Blob(_audioChunks,{type:'audio/wav'})\` and ~258 creates \`recording.wav\`. **On Safari, reported MIME and actual container bytes could differ**. This is a concrete **source-code discrepancy**, a *candidate* cause, not a runtime-proven cause. Do not declare Safari media conversion is definitively broken; ffmpeg may successfully sniff true media content even when the filename says WAV.
- The call overlay shows \`Thinking...\` as soon as it sets \`loading=true\`, **before** the STT promise resolves; failure could still be at the right-button upload, nonempty transcript, subsequent submit, or TTS. The cumulative 7 STT HTTP 200 records have no unique call correlation.
- Upstream [#27209](https://github.com/open-webui/open-webui/issues/27209) documents a real-world distinction between working standard dictation and failing mobile call mode. Upstream iOS playback fixes [#30373](https://github.com/open-webui/open-webui/pull/30373) and call TTS recovery [#30372](https://github.com/open-webui/open-webui/pull/30372) were **merged September 2026**, i.e., prior to pinned official Open WebUI v0.13.5; **do not recommend an upgrade as if those fixes were missing**. Even these upstream issues do not prove the present fault is TTS.

**GDGS follow-up constraints:**
1. Do **not** modify the functioning left Voice Input or text, image, Web Search and gateway functions; do not redeploy/restart production, reset Whisper, change search settings, install browser-specific custom ASR/TTS or copy hardware xiaozhi components into this repo.
2. Prioritize a mature **official upstream implementation** / fixed release or existing upstream components. \`VoiceRecording.svelte\` provides the mature MIME-preserving code, but fixing \`CallOverlay.svelte\` would modify upstream source and require a controlled official-image strategy; it is **not** a trivial Compose config flag. Check for a released upstream fix before proposing any source-level patch.
3. Before selecting a fix, verify via the affected call's existing chat history or a nonsecret per-call status whether **the right call actually produced a transcription and text response**. Left mic success and 12h HTTP counters are not substitutable.
4. Deliver a rollback-safe, narrowly scoped fix only after upstream proof and CI; **one final iPhone call acceptance**. No claim of completed voice functionality until real audible back-and-forth passes.

## 2026-11-29: real VPS voice-stage logs narrow problem; DO NOT reset STT/TTS

Owner's production-safe read-only output:
```text
VOICE_DIAG_CONTAINER_RUNNING_PASS
VOICE_DIAG_DB_READ_PASS
VOICE_DIAG_AUDIO_STT_ENGINE=local-whisper
VOICE_DIAG_AUDIO_STT_ENGINE_SOURCE=DB
VOICE_DIAG_AUDIO_STT_WHISPER_MODEL=base
VOICE_DIAG_AUDIO_STT_WHISPER_MODEL_SOURCE=DB
VOICE_DIAG_AUDIO_TTS_ENGINE=browser-tts
VOICE_DIAG_AUDIO_TTS_ENGINE_SOURCE=DB
VOICE_DIAG_LOCAL_WHISPER_CACHE_FILES=1
VOICE_DIAG_STT_HTTP_RESULTS=200:7
VOICE_DIAG_TTS_HTTP_RESULTS=NONE_SEEN
VOICE_DIAG_CHAT_HTTP_RESULTS=200:17
VOICE_DIAG_RESPONSES_HTTP_RESULTS=200:5
VOICE_DIAG_STT_ENTERED_MARKERS=7
VOICE_DIAG_STT_INITIALIZING_WHISPER_MARKERS=14
VOICE_DIAG_STT_AUDIO_CONVERSION_FAILURE_MARKERS=0
VOICE_DIAG_STT_AUDIO_UNSUPPORTED_MARKERS=0
VOICE_DIAG_STT_API_FAILURE_MARKERS=0
VOICE_DIAG_STT_NETWORK_FAILURE_MARKERS=0
VOICE_DIAG_STT_MODEL_DOWNLOAD_FAILURE_MARKERS=16
VOICE_DIAG_TTS_API_FAILURE_MARKERS=0
VOICE_DIAG_LOG_WINDOW=12H
VOICE_DIAG_COMPLETE_READ_ONLY_PASS
```

**Interpretation without false certainty:**
- The instance's SQLite-persisted STT = local Whisper base, TTS = browser; 7 HTTP 200 STT responses prove some STT requests completed. The chat and Responses interfaces also completed some requests; **cumulative 12-hour counts cannot associate these requests with the owner's stuck Safari call**.
- TTS HTTP count NONE is **expected when TTS engine is browser**; there is no server `/audio/speech` call in this configuration.
- Initializing-Whisper and download-failure keyword markers are overly broad (they also match nonfatal fallback initialization/download trace lines). **Do not claim 14 failures or 16 failed downloads**. A one-file model cache also cannot prove invalid or incomplete model files.
- Official v0.13.5 CallOverlay.svelte: `loading=true` and “Thinking…” are set **before** awaiting `transcribeAudio()`; `submitPrompt(res.text)` only follows a nonempty transcript. The overlay can therefore hang before chat, during chat, or in a downstream UI flow.
- There are upstream precedents for **mobile call mode silent/stuck** despite working transcription/chat ([#27209](https://github.com/open-webui/open-webui/issues/27209)); [#15408](https://github.com/open-webui/open-webui/issues/15408) specifically reports STT and chat answered but no TTS with perpetual “Thinking…”, with the optional **Display Emoji in Call** enabled. These reports are analogies, **not proof** of this deployment's root cause.

**Only remaining evidence request, no new VPS command or voice re-test:** inspect the **already existing** chat transcript after closing the overlay:
1. **Neither spoken user sentence nor assistant answer is in history** → need to inspect current iPhone recording / empty transcript / call submission before touching TTS.
2. **Spoken user sentence appears, assistant answer absent** → the STT-to-chat submission or response stream/queue must be isolated; existing normal text chat 200s are not enough.
3. **Both spoken user sentence and assistant text reply appear** → STT and model worked for the affected call; then prioritize built-in browser TTS, mobile user-gesture/autoplay unlock and optional `Display Emoji in Call` without changing the server STT or model.
Only after this split should any official setting or component be changed. Never alter Cloudflare/Caddy, the functioning search engine, vision or unrelated 4B services.

**Feature state:** Safari voice FAIL, not accepted; PR #18 remains Draft, project metric unchanged pending real mobile voice acceptance.

## 2026-11-29: owner-reported Safari Standard voice call stuck at "Thinking..."

**Owner observation (real browser):** three animated black dots, text \`正在思考…\` ("Thinking..."), and no model reply or audio output. Search, text chat and image analysis are separately accepted and MUST NOT be changed. **Safari continuous voice: FAIL, unaccepted.**

**Official upstream v0.13.5 evidence and call-stage boundary:**
- \`src/lib/components/chat/MessageInput/CallOverlay.svelte\` lines 279-314: the \`loading = true\` state that renders *Thinking...* is set **before** \`transcribeHandler\` calls the server at \`/api/v1/audio/transcriptions\`; it remains true while \`submitPrompt\` awaits the chat generation. Dots plus "Thinking..." prove neither STT success nor a model response.
- Lines 250-275: audio transcriptions must return \`res.text\` before the chat submit is invoked. If no transcript is returned, downstream chat/TTS cannot start.
- \`backend/open_webui/routers/audio/__init__.py\` lines 1167-1189: unset STT engine selects local faster-whisper; lines 868-894 initialize the model on first transcription; \`backend/open_webui/config.py\` defaults \`WHISPER_MODEL=base\`.
- Current \`deploy/openwebui/compose.yaml\` explicitly sets neither \`AUDIO_STT_ENGINE\` nor \`AUDIO_TTS_ENGINE\` (defaults only, subject to persisted admin DB overrides). Under a limited 2 vCPU / 4 GiB VPS, local model initialization/download/CPU stalls are a plausible cause **but not proven** without real STT status/error evidence. Official reference: https://docs.openwebui.com/troubleshooting/audio/ and https://docs.openwebui.com/troubleshooting/performance/.
- Standard call mode does NOT support browser Web STT as a drop-in substitute (https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/). Do not recommend "switch Web Speech STT on" as a Standard call fix.
- Default empty TTS backend selects browser speech synthesis. TTS is only the problem if the user transcript and model reply already completed; do not prematurely change TTS.

**Single read-only stage diagnosis, no extra voice test required:** \`deploy/openwebui/read-only-voice-stage-diagnostic.sh\`. It checks the allowed STT/TTS config keys from read-only SQLite, marks any environment fallback, and categorizes the last 12h of existing Open WebUI logs into STT transcription, model chat and TTS HTTP status counts plus nonsecret error markers; no raw log messages, API keys, transcripts or requests are printed, no tests run, no services restarted. It is only diagnostic code; **CI success does not mean Safari voice is fixed.**

**Expected next decision based on stage evidence:**
- STT never arrives: investigate iPhone Safari recorder, browser permission/recording, Cloudflare request handling or recorder MIME without altering backends.
- STT request is pending/fails: isolate native Whisper loading/CPU/download vs audio container/codec support. Reuse official Open WebUI STT configuration and supported providers only, not self-written ASR.
- STT HTTP 200 plus model chat completed, no audible response: isolate browser TTS availability, Safari autoplay policy, or officially configured TTS, without touching search.
- No successful STT and no backend chat call: TTS and the LLM are not yet eligible for blame.

PR #18 remains Draft; browser voice remains outside production acceptance.

## 2026-11-29: owner formally accepts Web Search functionality

**Decision:** owner explicitly confirmed “那目前就算搜索功能验证完了” after a real browser chat returned **8 cited search sources** under the working Open WebUI DDGS Auto setup. **Web Search feature acceptance: PASS**. No more search feature debugging, engine migration, crawler development or repeated VPS probes for this issue.

**Accepted evidence and bounded meaning:**
- Authenticated production Open WebUI chat: search execution succeeded, 8 referenced sources appeared, and no backend search error appeared on that run.
- Current working configuration: search provider DDGS (DuckDuckGo), backend Auto, chat Function Calling Legacy, Web Search enabled; Code Interpreter disabled in the isolated chat.
- The request for a specific date's news had insufficient supporting sources; this is a **factual evidence limitation**, not a failing search feature. Do not claim any particular event happened without primary-source verification.
- The saved database settings were not independently read after the change and this does not prove all engines or searches will always succeed.
- **Safari continuous voice remains OUTSTANDING and separate**. Text chat, vision and existing gateways are already working; no source-code or production changes are authorized or needed by Web Search acceptance alone.
- The P3-2 PR remains Draft until other outstanding gates are evaluated; this accepted subfeature must not automatically mark the whole PR complete.


## 2026-11-29: first successful cited web-search chat (observed by owner)

After the official Open WebUI admin DDGS Backend Auto suggestion, the owner reported that a normal chat displayed **"检索到 8 个引用来源"** (8 retrieved citation sources) and named **rollcall.com**, **govinfo.gov**, and **whitehouse.gov**. The previous `[ERROR: Something went wrong while searching the web.]` did **not** appear in this reported result. The model said the eight retrieved summaries did not verify the specifically requested public activities of Donald Trump on 2026-11-28 and declined to fabricate a dated schedule.

**Acceptance separation:**
- Web Search invocation: **PASS (real browser observation)**.
- Search backend returning multiple results and showing source provenance to the chat: **PASS (8 references displayed, observed)**.
- Correctly handling insufficient evidence: **PASS for this specific answer's abstention**; this is not evidence of actual events.
- Specific 2026-11-28 news corroboration and direct per-article clickable URL inspection: **NOT PROVEN** by the excerpt. Do not invent event descriptions or URLs or assert full source verification.
- Change attribution: the success followed an Auto-backend recommendation; the actual persisted DB setting was **not independently re-read** after the UI save. Do not assert causation or a universal DuckDuckGo fix.
- Safari voice: **UNCHANGED, still pending**.

Keep the successful official DDGS configuration and the established Legacy chat search path. Do **not** add search wrappers, change model provider, modify Cloudflare/Caddy, or initiate further VPS probes solely to improve a now working cited-search UI. The exact-event news result is a retrieval relevance and fact-verification limitation, not evidence that the search mechanism still fails.


## 2026-11-29: four real web-search backend failures; pinned DDGS provider is risk

Owner's existing read-only output:
\`\`\`text
WEB_SEARCH_DIAG_CONTAINER_RUNNING_PASS
WEB_SEARCH_DIAG_SQLITE_READ_TYPEERROR
WEB_SEARCH_DIAG_WEB_SEARCH_ENABLE=true
WEB_SEARCH_DIAG_WEB_SEARCH_ENGINE=duckduckgo
WEB_SEARCH_DIAG_WEB_SEARCH_DDGS_BACKEND=duckduckgo
WEB_SEARCH_DIAG_WEB_SEARCH_CONCURRENT_REQUESTS=0
WEB_SEARCH_DIAG_WEB_SEARCH_RESULT_COUNT=3
WEB_SEARCH_DIAG_WEB_SEARCH_BYPASS_WEB_LOADER=true
WEB_SEARCH_DIAG_WEB_SEARCH_BYPASS_EMBEDDING_AND_RETRIEVAL=true
WEB_SEARCH_DIAG_SEARCH_FAILURE_MARKERS=4
WEB_SEARCH_DIAG_ERROR_1=UNCLASSIFIED_BACKEND_EXCEPTION
WEB_SEARCH_DIAG_ERROR_2=UNCLASSIFIED_BACKEND_EXCEPTION
WEB_SEARCH_DIAG_ERROR_3=UNCLASSIFIED_BACKEND_EXCEPTION
WEB_SEARCH_DIAG_ERROR_4=UNCLASSIFIED_BACKEND_EXCEPTION
WEB_SEARCH_DIAG_COMPLETE_READ_ONLY_PASS
\`\`\`

**Known:** legacy Web Search executed and raised server-side errors; no end-to-end sourced news answer. The first diagnostic's SQLite \`TypeError\` means it DID NOT verify persisted database keys and returned environment defaults. Four \`UNCLASSIFIED\` classifications are a failure of detail capture and do not establish a 403/429, timeout, DDGS no-results, or any root cause. Read-only diagnostic was hardened to support SQLite JSON scalar/null values and explicitly print DB-versus-env provenance; future use is optional, not a reason to force repeated VPS tests.

**Relevant mature upstream evidence:** \`v0.13.5\` pins \`ddgs==9.14.4\` in \`pyproject.toml\` and \`backend/requirements.txt\`. The genuine upstream DDGS issue [deedy5/ddgs #498](https://github.com/deedy5/ddgs/issues/498) reports \`backend="duckduckgo"\` returning an HTTP 202 anti-bot anomaly and \`DDGSException: No results found.\` with the pinned library version; another [unslothai/unsloth #16664](https://github.com/unslothai/unsloth/issues/16664) reports this same version sometimes working with \`backend="auto"\` because other engines, notably Yandex, remain available. **These are evidence of a plausible risk, NOT evidence that this VPS has the same exception.** Also note upstream [open-webui #24188](https://github.com/open-webui/open-webui/issues/24188) reports a separate DDGS 9.x \`backend="auto"\` defect on earlier versions; do not claim Auto always succeeds.

**Official no-redeploy bounded change:** In the existing Open WebUI admin **Settings → Web Search**, preserve **Search Engine = DuckDuckGo (DDGS)** but change **DDGS Backend** from pinned **DuckDuckGo** to **Auto** and Save. Native settings are persisted in the DB; a UI settings save is sufficient for the next chat and does not require restarting Docker, changing a model API, or altering text/image/Cloudflare. Do not confuse provider (\`WEB_SEARCH_ENGINE=duckduckgo\`) with engine backend (\`DDGS_BACKEND=auto\`). Keep **Function Calling = Legacy**, **Web Search on**, **Code Interpreter off** for the single chat as already configured. One real new dated search with result citations is the acceptance gate. If it fails, stop switching settings: investigate sanitized actual DDGS exception via the improved read-only diagnostic or official logs; choose a *different mature search provider* only if an accessible/approved upstream engine is proven from VPS, never write a custom crawler.

This small UI change must not be represented as tested or complete until user provides actual sourced chat result. Web Search remains **FAIL** until then. Safari voice remains untouched.


## 2026-11-29: User-observed raw \`<code_interpreter>\` instead of sourced search

**User-provided actual output after changing Function Calling to Legacy:** the assistant said it would use Python to search, then printed a raw \`<code_interpreter type="code" lang="python">\` block containing \`pyodide.http.pyfetch\` calls for Google/Bing RSS. The output contained **no verified search results, no actual search tool status, and no source citations**. This is **FAIL**, not evidence that search ran. Do not change the provider, DDGS engine, Caddy, Access, or audio.

**Precise upstream implementation evidence:** In Open WebUI v0.13.5 \`backend/open_webui/utils/middleware.py\` lines ~2476-2492, if the chat has both \`features.code_interpreter\` and \`params.function_calling='legacy'\`, the server adds \`DEFAULT_CODE_INTERPRETER_PROMPT\` and \`CODE_INTERPRETER_PYODIDE_PROMPT\` to the user messages. This directly explains why raw XML-style Python code can appear. The separately guarded web-search handler at lines ~2454-2463 only runs if **the current chat** sends \`features.web_search=true\`, persisted global web search is enabled and user is authorized. In a successful Legacy run, lines ~1269-1439 emit \`Searching the web\` and then \`Searched {{count}} sites\` (or an explicit error/no-results status). Therefore a model's printed Python text is not a substitute for an actual Web Search status.

**Single isolated browser correction:** In a *new chat* with Function Calling = Legacy, go to the chat **+** menu: turn **Code Interpreter OFF**, turn **Web Search ON**; do not enable other tool categories. Submit a dated news question. Accept only a real Open WebUI Web Search status *and* clickable source URLs. If no search-status appears, the request is not activating the search handler (the per-chat flag or override/global settings are not effective). If status reports error, investigate that error only; if status shows sourced sites but no citations, investigate injection/presentation only. This is a **browser setting check**, not a reason to run another VPS installer.

Official references:
- https://docs.openwebui.com/troubleshooting/web-search/
- https://docs.openwebui.com/features/chat-conversations/chat-features/
- https://docs.openwebui.com/features/chat-conversations/chat-features/code-execution/python/
- https://github.com/open-webui/open-webui/blob/v0.13.5/backend/open_webui/utils/middleware.py

## 2026-11-29: Web Search remediation — one chat only, no redeployment

**Reported real user symptom:** Open WebUI v0.13.5 production text and vision chats work, but with the Web Search chat toggle enabled the answer still says it cannot access live news. **This is not an accepted end-to-end search result.** Safari voice is separately pending and MUST NOT be changed by this action.

**Verified official v0.13.5 source:**
- \`backend/open_webui/utils/middleware.py\` line ~2454: when \`features.web_search\` is true and configured, its legacy-only branch explicitly calls \`chat_web_search_handler\`; Native deliberately skips forced search and leaves the decision to the model's actual \`search_web\` tool calling.
- \`backend/open_webui/utils/tools.py\` lines ~874-882: Native injects \`search_web\` only when global web search, model Web Search capability, builtin category, per-chat feature flag and user permission all allow it.
- Our current \`deploy/openwebui/compose.yaml\` already has \`ENABLE_WEB_SEARCH=True\`, \`WEB_SEARCH_ENGINE=duckduckgo\`, and the VPS already reported \`PILOT_DDGS_SEARCH_PASS_ITEMS_3\`. That verifies **provider capability only**, not the web search path in an authenticated chat. Open WebUI's settings are persistent database values; Compose environment does not override a user-saved conflicting global configuration.
- Official Open WebUI troubleshooting guide explicitly identifies "Web Search Is Enabled but the Model Does Not Call search_web" and allows Legacy as a compatibility option, with limitations (no built-in Native tools).
- Official per-chat override: [Open WebUI Tool Calling Modes](https://docs.openwebui.com/features/extensibility/plugin/tools/) → **chat input area: Model controls → Controls → Advanced Params → Function Calling → Legacy**. This is the smallest reversible scope. Do not change global Model Defaults, server environment, gateway, model provider, or old /webui path.

**One-shot user acceptance:**
1. Open a **new** browser chat with the existing working model, expand **Model controls** near the chat input, choose **Controls → Advanced Params**, and set **Function Calling = Legacy** only for that chat (no global admin change).
2. In the chat **+** menu enable **Web Search**; ask “请联网搜索美国东部时间 2026 年 11 月 28 日特朗普的公开活动，并列出三条附实际报道链接的来源。若无可验证来源，请明确说明。”
3. PASS only if the UI shows an actual **Web Search** status and the answer provides source URLs tied to real search results. A fluent unsourced response or "无法联网" is a FAIL. Note: Legacy can display \`No search query generated\`; if observed, the supported admin \`Settings → Interface → Web Search Query Generation\` can be disabled to send the original user query, but **do not change it until this result establishes the problem**.
4. If Legacy succeeds, keep existing model/vision/VPS untouched; the mode is per-chat and can be returned to Native when choosing a tool-capable model. Legacy is officially a compatibility fallback, not a permanent replacement for Native agentic search.
5. If Legacy also fails, collect only the nonsecret **Web Search** UI status or sanitized server error and diagnose the saved Open WebUI search settings or model's query-generation output; do not invent a crawler, migrate Cloudflare, or modify xiaozhi-server.

Source references:
- https://docs.openwebui.com/troubleshooting/web-search/
- https://docs.openwebui.com/features/extensibility/plugin/tools/
- https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/
- https://github.com/open-webui/open-webui/blob/v0.13.5/backend/open_webui/utils/middleware.py
- https://github.com/open-webui/open-webui/blob/v0.13.5/backend/open_webui/utils/tools.py


## Scope, roadmap and non-negotiable boundaries

This is the **one planned P3-2 PR (20% project weight, unearned until real acceptance)**. Existing stages remain P0 20% (2 PR, completed), P1 45% (2 PR, completed), P2 15% (5 PR, completed), P3 20% (P3-1 PR #17 at 0% weight completed; P3-2 at 20% weight pending live acceptance). This PR changes only official Open WebUI declarative configuration, operator documentation and CI checks. It does not add a custom crawler, speech engine, image transform, model proxy, front end, or Cloudflare route. Existing 4B/XiaoZhi, ASR/TTS, HomeSphere, MiniProbe, Caddy, Cloudflare Access, tunnel and original WebUI are not modified.

The user already ran an official **isolated** Open WebUI v0.13.5 pilot successfully on localhost 127.0.0.1:18081 with named Docker volume and no production restarts. This PR synchronizes the GitHub default OpenAI-compatible base URL with the **already live-configured** optimized provider, https://opt.vpsnat.com/v1. The original config at https://ai.vpsnat.com/v1 remains in Git history. Existing persistent Open WebUI admin config is not overwritten by changing Compose; the production-local DB and .env.private already have the corrected key and URL.

## User-provided real VPS evidence (not CI simulation)

| Verification | Evidence | Acceptance |
| --- | --- | --- |
| Official image v0.13.5, startup, /health, localhost-only port | Docker pilot log: pull 19/19, Up 3/3, PILOT_OPENWEBUI_HEALTH_PASS, PILOT_LOCAL_PORT_ONLY_127.0.0.1_18081_PASS | PASS isolated instance only |
| Other running containers | PILOT_EXISTING_RUNNING_CONTAINERS_PRESERVED_PASS | PASS at check time; no guarantee against later performance pressure |
| Host resources after startup | MemAvailable 1123 MiB, SwapFree 3182 MiB | Recorded; do not extrapolate sustained capacity |
| Admin and provider config | PILOT_ADMIN_LOGIN_PASS, PILOT_DB_ENV_KEY_MATCH_PASS | PASS |
| Provider model discovery | Four model IDs: gpt-6.1-sol, gpt-6-astra, gpt-6.2-sol, gpt-6.2-astra | PASS discovery only |
| Direct provider /responses, WebUI /openai/responses and /openai/chat/completions | Each HTTP 200 with test credentials | PASS transport/authorization only; **response text not inspected** |
| Real DDGS search | PILOT_DDGS_SEARCH_PASS_ITEMS_3 | PASS search backend; not proof of cited chat answer |
| Official file upload and removal | PILOT_IMAGE_UPLOAD_PASS, PILOT_IMAGE_TEST_CLEANUP_PASS | PASS upload only; vision inference not yet proven |
| Earlier direct chat HTTP 401 | Isolated prior failure; all three routes later HTTP 200 | Recovered but root cause unproven; don't invent a fix |
| Actual Responses text content using `gpt-6.1-sol` | User's VPS result `PILOT_REAL_TEXT_PASS` | **PASS**, expected nonempty target content confirmed |
| Actual Responses image understanding using `gpt-6.1-sol` | User's VPS result `PILOT_REAL_VISION_PASS` | **PASS**, four synthetic color bands recognized in order |
| Production route still unchanged | `PILOT_PRODUCTION_ROUTE_UNCHANGED` | PASS isolated pilot boundary |
| Safari speech, HTTPS staging, Access, production switch | No proof | BLOCKED / NOT PERFORMED |

## Official source choices

- Open WebUI v0.13.5 upstream routers/openai.py exposes both /openai/responses and /openai/chat/completions, with Responses conversion in upstream itself. Use these, never a handwritten adapter.
- Official DDGS uses WEB_SEARCH_ENGINE=duckduckgo, with current low-RAM bypass of web loading/embedding. Search-engine snippets can be returned without any web-cited model answer.
- Follow https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/ and https://docs.openwebui.com/troubleshooting/web-search/: enable web search on model and chat; the selected model must handle the configured tool calling mode. A real UI answer with linked evidence remains the acceptance gate.
- Follow https://docs.openwebui.com/reference/https/ and https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/: microphone/voice requires browser secure origin and actual iPhone Safari. The local VPS loopback /health does NOT prove mobile voice. Do not enable costly local transcription models just to manufacture a green check.

## One local, read-only model + vision probe (run once on existing VPS only)

This command calls Open WebUI's **existing authenticated official endpoints**, without restarts, writes, new dependencies or a new web service. It sends exactly two small model calls (potential API billing); it does not disclose credentials or print model output. It checks the actual returned text and a synthetic four-stripe test image; the test image does not touch storage. Failure leaves the stable services unchanged. The exact vision capability depends on provider/model support.

~~~bash
cd /opt/s3-voice-openwebui-pilot && python3 - <<'PY'
import base64
import json
import re
import struct
import zlib
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

BASE = "http://127.0.0.1:18081"
MODEL = "gpt-6.1-sol"
client = build_opener(ProxyHandler({}))

def show(name, value):
    print("PILOT_" + name + "_" + value, flush=True)

def post(path, body, token=None, timeout=100):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(BASE + path, json.dumps(body).encode(), headers)
    try:
        with client.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read(1048576))
    except HTTPError as e:
        return e.code, {}
    except (URLError, ValueError, TimeoutError):
        return 0, {}

def output_text(data):
    if not isinstance(data, dict):
        return ""
    value = data.get("output_text")
    if isinstance(value, str) and value.strip():
        return value.strip()
    parts = []
    for item in data.get("output", []):
        if isinstance(item, dict):
            for part in item.get("content", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
    return " ".join(parts).strip()

password = Path("admin-password.txt").read_text().strip()
status, auth = post("/api/v1/auths/signin", {
    "email": "pilot.owner@example.com", "password": password
})
token = auth.get("token") if isinstance(auth, dict) else None
if status != 200 or not token:
    show("LIVE_AUTH", "FAIL")
    raise SystemExit(1)

status, answer = post("/openai/responses", {
    "model": MODEL, "input": "仅输出 S3_OK",
    "stream": False, "max_output_tokens": 384
}, token, timeout=120)
txt = output_text(answer)
if status != 200 or "S3_OK" not in txt:
    show("REAL_TEXT", "FAIL_HTTP_" + str(status) if status != 200
         else "FAIL_EMPTY_OR_UNEXPECTED_CONTENT")
    raise SystemExit(1)
show("REAL_TEXT", "PASS")

def chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

w, h = 256, 128
palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 235, 0)]
row = b"\x00" + b"".join(bytes(palette[x // 64]) for x in range(w))
png = (b"\x89PNG\r\n\x1a\n" +
       chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
       chunk(b"IDAT", zlib.compress(row * h)) +
       chunk(b"IEND", b""))
uri = "data:image/png;base64," + base64.b64encode(png).decode()
status, answer = post("/openai/responses", {
    "model": MODEL,
    "input": [{"role": "user", "content": [
        {"type": "input_text", "text": "描述图片中从左到右的四条颜色带，按顺序只写颜色名称。"},
        {"type": "input_image", "image_url": uri, "detail": "low"}
    ]}],
    "stream": False, "max_output_tokens": 384
}, token, timeout=120)
txt = output_text(answer).lower()
passed = bool(re.search(r"红.*绿.*蓝.*黄|red.*green.*blue.*yellow", txt))
if status == 200 and passed:
    show("REAL_VISION", "PASS")
elif status == 200:
    show("REAL_VISION", "FAIL_UNEXPECTED_CONTENT")
else:
    show("REAL_VISION", "FAIL_HTTP_" + str(status))
show("PRODUCTION_ROUTE", "UNCHANGED")
show("SAFARI_VOICE", "PENDING_REAL_HTTPS_BROWSER")
PY
~~~

## Last go/no-go gates for P3-2

1. **Provider actual content and vision — PASSED on VPS**: PILOT_REAL_TEXT_PASS and PILOT_REAL_VISION_PASS from one real run of upstream official Responses API through Open WebUI. Both were confirmed by the user's actual shell output; no more repeated model/vision probes are needed.
2. **End-to-end current-news chat**: Open the official interface through the existing HTTPS hostname after security and gateway preflight, choose one of the actual discovered model IDs, enable Web Search in the model and in the chat, ask a dated question and verify that the answer contains real source links. DDGS 3 backend results alone are insufficient. If built-in Native search tool calling fails, evaluate upstream-supported Legacy mode; do not write a custom engine.
3. **iPhone Safari audio**: On existing Access-protected HTTPS hostname, verify mobile microphone permission, transcription, reply audible through browser, no recurring disconnect; browser audio remains independent of the 4B/XiaoZhi WS/Opus path.
4. **Security + cutover**: Preserve existing Cloudflare Access, Tunnel and owner-only auth with **no new Cloudflare setup**. Prove existing hostname root access protection, archive existing gateway route, and preserve old `/webui/` URL; only then consider reversible VPS gateway root route switch with explicit pre/post checks and rollback. Check Docker container IDs and resource health. Do not publish a port or weaken Access.

## 2026-11-29: actual Caddy adapter source order confirmed, corrective route only

Owner's VPS returned:
```text
ROUTE_DIAG_HOST_ORIGINAL_RESTORED_PASS
ROUTE_DIAG_FAILED_CANDIDATE_AVAILABLE_PASS
ROUTE_DIAG_ORIGINAL_LEGACY_REDIRECT_PRESENT
ROUTE_DIAG_ORIGINAL_PILOT_PROXY_NOT_DETECTED
ROUTE_DIAG_CANDIDATE_LEGACY_REDIRECT_PRESENT
ROUTE_DIAG_CANDIDATE_PILOT_PROXY_PRESENT
ROUTE_DIAG_CANDIDATE_REDIRECT_ORDER_BEFORE_PILOT
ROUTE_DIAG_READ_ONLY_COMPLETE_PASS
```
This confirms actual vendor-adapted Caddy routing placed the old `/ → /webui/` redirect ahead of the new reverse proxy, despite successful SIGUSR1 reload. The earlier CI synthetic site had no old redirect, so passing it was not proof for production. The old production Caddyfile was already restored byte-for-byte; do not re-check models/images/Access.

**Minimum mature Caddy correction within PR #18:** do not alter Cloudflare Tunnel/Access, Docker Gateway image or 4B. Rewrite **only** the existing root redirect's matcher so it preserves its original `/` → `/webui/` behavior for other hostnames but explicitly excludes host `webvoice.cncloudx.com`; use Caddy's supported named matcher `not host`. Keep the existing original redirect/legacy `/webui/` handlers otherwise intact. Add exactly one host-scoped, `not path /webui /webui/*` native `handle` pointing to existing pilot alias. Before any production Caddyfile write, the script must verify original Caddyfile equals last rollback snapshot, accept only recognized exact root redirect forms (simple named `path /` or literal `/`), reject complex/unknown syntax, validate candidate via official read-only-rootfs Caddy adapter, connect only pilot network, and verify upstream from within Gateway. If the real source form is outside those supported patterns, fail before any route mutation. No custom request proxy/crawler, no global Caddy directive-order override.

**CI acceptance gates:** official Caddy v2.11.7 `--read-only` and `admin off`: new host `/` must match pilot reverse proxy (returns 502 with deliberately unresolvable test upstream), `/webui/` remains HTTP 200, unrelated host's `/` remains legacy HTTP 302. SIGUSR1 must restore old HTTP 302 and then again activate the corrected candidate. Also validate the direct-path redirect variant and prove undefined/complex redirect matcher is rejected before cutover. Note that CI's intentional 502 demonstrates **routing precedence**, not a live pilot outage.

Official sources: https://caddyserver.com/docs/caddyfile/directives ; https://caddyserver.com/docs/caddyfile/directives/handle ; https://caddyserver.com/docs/caddyfile/matchers .

**Production gate remains separate:** after CI and only then, one guarded one-shot VPS action may attempt reversible cutover; P3 remains unearned and overall 80% until actual new UI is confirmed. Safari voice and current-news citations still require a real protected browser session.

## P3-2 follow-up: confirmed rollback, official Caddy redirect precedence regression

Actual owner VPS read-only result:
```text
P3_DIAG_HOST_CADDYFILE_RESTORED_ORIGINAL_PASS
P3_DIAG_FAILED_ROOT_BODY_CLASS_EMPTY
P3_DIAG_ROLLBACK_SNAPSHOT_PRESENT_PASS
P3_DIAG_CADDY_SIGNAL_EVENTS_STARTED_SUCCESS_STARTED_SUCCESS_STARTED_SUCCESS_STARTED_SUCCESS_STARTED_SUCCESS_STARTED_SUCCESS
P3_DIAG_PILOT_EDGE_DETACHED
P3_DIAG_PILOT_PRIVATE_NETWORK_PASS
P3_DIAG_GATEWAY_ROOT_HTTP_302
P3_DIAG_GATEWAY_LEGACY_WEBUI_HTTP_200
P3_DIAG_PILOT_LOCAL_HEALTH_HTTP_200
P3_DIAG_READ_ONLY_NO_CLOUDFLARE_OR_DOCKER_CHANGES_PASS
```

**Evidence and limits:** Original Caddyfile bytes were restored, pilot networking reverted and legacy path returns HTTP 200. Official Caddy logs explicitly report SIGUSR1 reload success (including the restoration), so enabling admin API or trying to fix signal delivery is unwarranted. The old root is HTTP 302, matching the previously established intention to redirect `/` to `/webui/`. However the failed response file was empty and the prior script did not record its HTTP code: it does **NOT** prove what status was returned during failed cutover.

**Concrete uncovered CI gap:** The previous isolated Caddy CI fixture had a catch-all `respond "legacy root"`, not the real site's root redirect. Vendor Caddy directives execute according to Caddyfile sorting; `redir` has earlier precedence than `handle`, regardless of the order of source lines. Adding a new named-match `handle @s3_openwebui_root` therefore **may not override the old root redirect**. A second CI fixture now includes `@legacy_root path /` + `redir @legacy_root /webui/ 302`; `caddy adapt` confirms this root redirect appears before the added new-pilot proxy in the resulting JSON. This is a reproducible **probable root cause**, not confirmation the VPS uses precisely that redirect syntax. Official references: https://caddyserver.com/docs/caddyfile/directives , https://caddyserver.com/docs/caddyfile/directives/redir .

**Safer next gate:** A one-time *read-only* `deploy/openwebui/read-only-caddy-route-priority.sh` compares the exact persisted original and failed candidate via the existing vendor Caddy adapter in the running gateway. It reports only whether a legacy redirect and new upstream are present and their relative order; no Caddyfile text/secret is printed and no proxy, Docker or Cloudflare changes occur. Do not invent a production route fix until this actual-source check. The prior cutover script has a fail-closed prior-failure barrier. P3 still unearned; overall stays 80%.

## 2026-11-29: third cutover blocked — route did not prove healthy

Real VPS returned `PILOT_EXISTING_ACCESS_ROOT_PASS`, `PILOT_OFFICIAL_CADDY_SIGUSR1_PREFLIGHT_PASS`, `PILOT_OFFICIAL_CADDY_VALIDATION_PASS`, followed by `PILOT_BLOCKED_SIGNAL_RELOAD_IGNORED_OR_NEW_ROOT_UNHEALTHY` and `PILOT_CUTOVER_NOT_ACCEPTED_ROLLBACK_ATTEMPTED`. Do **not** infer that the site was switched, nor that restoration is verified: a failed shell run can attempt rollback without confirming the public browser state. No evidence of broken model inference or Cloudflare Access exists.

The old one-shot command must **not** be repeated. Its error combines three materially distinct cases: ignored reload signal, successfully reloaded Caddyfile but unmatched legacy Caddy route, or correctly selected reverse_proxy whose upstream is unreachable/returns unexpected status or HTML. The Caddy source `sigtrap_posix.go` logs each outcome as `ignored SIGUSR1`, `failed to reload config from file`, `successfully reloaded config from file`; CLI send-signal success alone is not an acceptance gate. Official `handle` directives are mutually exclusive and ordered by match specificity. CI synthetic Caddyfile cannot establish the real VPS Caddyfile matching order.

One **read-only** diagnostic was added as `deploy/openwebui/read-only-cutover-failure-diagnostic.sh`, reporting only sanitized `P3_DIAG_...` status. It examines newest on-host rollback snapshot (exact original vs actual mounted Caddyfile), classifies saved failed root response body without revealing contents, analyzes only signal outcome keywords from existing Caddy logs, checks pilot network membership and old Gateway/legacy route HTTP status. It makes no config changes, Docker network changes, Cloudflare API calls or signals. Exact file must be Git blob SHA verified before execution. The operator may run it once and provide only `P3_DIAG_...` output. The production-cutover script in this PR is now guarded to fail before any changes if a prior saved failed route exists, until root cause is demonstrably resolved.

Project P3-2 (20%) **BLOCKED**, overall 80%; do not merge/deploy until exact diagnosis, CI and route/rollback source review, and actual Safari/online-source acceptance.

## 2026-11-29: second blocked pilot cutover — read-only gateway rootfs

Real VPS returned `PILOT_EXISTING_ACCESS_ROOT_PASS`, `PILOT_OFFICIAL_CADDY_SIGUSR1_PREFLIGHT_PASS`, then `Error response from daemon: container rootfs is marked read-only`. Source audit pinpoints the attempted `docker cp host-candidate → gateway:/tmp/p3-2-candidate.Caddyfile`; this occurs **before** network connect, config writes or reload. This is a script compatibility error, not a failed model/Tunnel/Caddy runtime.

Do **not** disable `read_only: true`, bind extra writable /tmp, restart Gateway or enable admin API. Vendor Caddy command line documents `caddy adapt --config - --adapter caddyfile --validate`, which reads Caddyfile from stdin and performs full provisioning validation using existing official Caddy binary and environment. Use `docker exec -i -w /etc/caddy "$G" caddy adapt --config - --adapter caddyfile --validate <hostfile >/dev/null` for candidate validation, and the same for the original rollback Caddyfile. This writes no candidate file to the Gateway rootfs. The later persisted modification is to the **existing host bind-mounted source Caddyfile**, preserving its inode and backed up before mutation, and requires native SIGUSR1 reload after official validation. A read-only root filesystem is preserved.

CI must run official Caddy v2.11.7 with `--read-only --tmpfs /config --tmpfs /data`, show legitimate candidate and rollback Caddyfile pass `--validate` via stdin, malformed candidate fails, routing and SIGUSR1 restore unchanged, and refuse to invoke `docker cp` into running Gateway. This CI is source/isolated-container evidence only; next production execution will independently validate actual mounted Caddy and may stop on unknown layout.

## 2026-11-29: blocked pilot cutover, officially supported admin-off fix

**Real VPS reported:** `PILOT_EXISTING_ACCESS_ROOT_PASS`, then `wget: can't connect to remote host (127.0.0.1): Connection refused` and `PILOT_BLOCKED_CADDY_ADMIN_UNAVAILABLE`. This was a SCRIPT ASSUMPTION, not failure of Open WebUI, model, DDGS, Cloudflare Access, or 4B. The old script stopped **before** Docker network mutation, file writes and Caddy reload, so production routing was not switched. A private rollback snapshot directory may have been created; never delete live source files.

**Mature official replacement only:** Caddy >=2.11 supports `SIGUSR1` to reload the file originally given to `caddy run`, even when its admin API is disabled. This support is conditioned on a file-based `caddy run` launch without `--resume`, and no prior conflicting admin API reload. See [official Caddy CLI Signals](https://caddyserver.com/docs/command-line/#signals) and [official Docker Compose SIGUSR1 guide](https://caddyserver.com/docs/running/#docker-compose). The corrected operator script verifies version >=2.11.0, exact original `--config /etc/caddy/Caddyfile`, entrypoint PID 1, Caddyfile bind mount contents, official Caddyfile validation, Access root protection, Docker network alias and legacy `/webui/` health before any route change. It then writes validated candidate back to original file **before** signal reload, polls new root and old fallback health, verifies Access remains protected, keeps exact rollback snapshots, and restores old config with another native SIGUSR1 on failure. A failure to prove restoration must not disconnect the pilot edge network and leave the new route broken. No new Caddy proxy/service is developed.

**CI:** In the same PR, use official caddy:2.11.7 with `admin off`, send SIGUSR1 and assert route changes from candidate to old to candidate, with no admin API; full Open WebUI smoke, upstream-only source check and existing public Access checks continue unchanged. CI only simulates known simple Caddyfile; unknown real gateway layout/entrypoint must FAIL CLOSED before production changes. One-time VPS run is still required to prove actual live cutover; do not claim production pass before its output. Actual Safari mic/TTS and search citations still need real browser acceptance.

## P3-2 routing plan revision — reuse existing HTTPS hostname and Cloudflare Access

**Owner directive (2026-11-29): DO NOT make the owner create another Cloudflare application, hostname, tunnel, DNS record or Access policy.** The proposed `webvoice-pilot.cncloudx.com` staging hostname is **withdrawn**. Stay inside the existing `https://webvoice.cncloudx.com` Cloudflare Tunnel, Access policy and established VPS gateway; keep `voice.cncloudx.com` and all 4B services untouched. This is a routing-plan revision within the same P3-2 PR; no new PR and no claim of completed production cutover.

Present old website public path (verified in `docs/PRODUCTION-EDGE-ACCEPTANCE.md`): `https://webvoice.cncloudx.com/webui/`. Do not assume the official upstream Open WebUI works under that legacy path: absolute `/_app/`, `/api/`, `/ws/` and authentication routes require proper reverse-proxy handling, and speculative URL prefix rewrites would be a custom brittle adapter. **Preferred design**: use existing `webvoice.cncloudx.com` root `/` for unmodified Open WebUI behind existing local gateway, preserving `/webui/` and all old `/webui/api/` routes for fallback if the current gateway configuration allows it. No new public Cloudflare route.

**Security-critical prerequisite:** Verify that **the existing Cloudflare Access self-hosted application covers `https://webvoice.cncloudx.com/` (root), not only `/webui/`**. A successful Access login protecting `/webui/` does not establish coverage of the root. Anonymous remote `GET /` must be blocked or redirect to Access before any root routing. If root is not covered, STOP; never expose Open WebUI unauthenticated or silently change Access policy. The owner specifically doesn't want Cloudflare dashboard work, so alternative is to continue using the old UI until a secure supported route is found.

Network boundary from actual `docker inspect`: tunnel `s3-voice-ai-tunnel` uses `s3-voice-ai-edge_front`; old `s3-voice-webui-gateway` has edge_front + default; new pilot `s3-voice-openwebui-pilot-open-webui-1` lives only in `s3-voice-openwebui-pilot_pilot`. Connecting **only the new pilot** to the existing edge network with a unique alias `s3-voice-openwebui-pilot` is supported by Docker. Existing Docker container IDs, networks, route, domain, Access policy and 4B should not change in this preparation step. Use the same existing gateway to reverse-proxy the new app, not a bespoke proxy server; do not create a public host port. Network connection doesn't change the currently live gateway route by itself.

**Do not ship a guessed gateway config**: repository only contains the official Open WebUI pilot Compose, not the live `s3-voice-webui-gateway` Caddy route tree. Before any production route write, inspect and archive the real gateway mounted configuration and current route handling, then validate a candidate with the installed webserver's *official* validation command. Test both `/` and legacy `/webui/` using the actual gateway route in isolation; make all gateway changes atomic/reversible, preserve original bytes, fail closed and roll back immediately if old URL/Access or pilot health checks fail. Do not restart/replace tunnel or 4B; do not announce cutover as PASS before real Safari verification.

Cloudflare is **reused**, not configured: no new application, published hostname, DNS record or Access policy; no Cloudflare dashboard steps required if root is already Access-protected. Source-backed official functionality to accept after safe root routing: model text and vision PASS already; authenticated search with citations and mobile Safari voice remain pending. Under the current constraints, P3-2 remains 0/20% and project 80%.

## Read-only Docker network evidence (2026-11-29)

| Container | NetworkMode | Attached Docker networks |
| --- | --- | --- |
| `s3-voice-ai-tunnel` | `s3-voice-ai-edge_front` | `s3-voice-ai-edge_front` |
| `s3-voice-webui-gateway` | `s3-voice-ai_default` | `s3-voice-ai-edge_front`, `s3-voice-ai_default` |
| `s3-voice-openwebui-pilot-open-webui-1` | `s3-voice-openwebui-pilot_pilot` | `s3-voice-openwebui-pilot_pilot` |

**Acceptance status:** P0 100%, P1 100%, P2 100%, P3 not complete (P3-2 20% remains unearned until real HTTPS+voice+Cloudflare cutover). Overall 80%. Official CI checks passed on the earlier PR #18 head; recheck on this updated commit before any merge. Source/CI success never counts as live Safari/Cloudflare verification.

