# P0-2 — XiaoZhi 轻量网页语音客户端：成熟模块与 Chrome 兼容性源码审计

日期：2026-11-30。前置 P0-1：docs/voice/VOICE-CLIENT-GDGS-ROADMAP.md，PR #20 已合并。**本文件只记录源码证据与复用裁决；不是安装说明、生产上线许可或浏览器真实验收。**

## 1. 审计范围、锁定版本、已验收基线

- 项目边界：只做本仓库的独立 **Chrome 优先**连续语音页面；Safari 备用。Open WebUI v0.13.5 的文字/图片/DDGS/左侧 **Voice Input → STT → 输入框 → 人工发送 → AI 文字回答**全部已实测通过，**不修改**官方页面/镜像/Whisper/模型网关、现有 Cloudflare Access/Caddy root、设备相关 A03/A04 或 4B 固件。
- 待接后端：**已经运行** xiaozhi-server v0.9.8，VoskASR + GenericGPTLLM/OpenAI-compatible + EdgeTTS。首期半双工不要求 AI 说话时打断，避免在无证据情况下重写 VAD/AEC/TTS。服务器端统一承担识别、思考、语音合成。
- 官方可考证 tag：[xinnan-tech/xiaozhi-esp32-server v0.9.8](https://github.com/xinnan-tech/xiaozhi-esp32-server/tree/v0.9.8/main/digital-human)；其 [MIT 许可](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/LICENSE) 允许合规复用，但移植需保留版权及许可声明。
- 老版本用户真实证据：[旧 P2 语音测试](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/docs/ai/P2-WEBUI-AUDIO.md)：2026-11-28 iPhone Safari 已至少实现一次完整语音对话，识别偶发失败/回复慢、**并未**通过 10 分钟连续稳定性验收。历史源码 [audio-ui.mjs](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/webui/audio-ui.mjs) 只作通信兼容性参考，不恢复旧自研 UI。
- 新客户端应只承载：Chrome 麦克风、PCM/Opus 已成熟组件、必要的 XiaoZhi hello/listen 消息连接、语音状态与播放、隔离的登录鉴权；没有新后端 LLM/ASR/TTS、Manager/Redis/MySQL、多用户数据库或路由器。
- 独立浏览器语音页面的首期路径**尚未在生产配置确定**；既有 /webui/ 旧回退入口不可抢占或删除。必须先选一个与生产互不冲突且经过权限审计的候选路径，再经过 P2 门禁。

## 2. 官方 digital-human v0.9.8 的逐模块审计（源码已核对）

| 功能 | 官方源码（固定 tag） | 源码实证 / 隐含依赖 | 复用裁决 |
|---|---|---|---|
| 音频录制 | [recorder.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/audio/recorder.js) | 385 行；封装 AudioRecorder + AudioWorklet PCM→960-sample 帧；imports opus-codec/player/logger；Worklet 源码被动态 Blob 注入；AudioContext 要求 16 kHz；ScriptProcessor 后备；会访问 WebSocket 实例 | **接口/状态流程可借鉴；整个文件不能直接复用**。与现有 CSP/播放器耦合，浏览器实际 sampleRate 未必 16k；P1 只能调用成熟捕获组件及采样率转换库，非整文件改造 |
| Opus 编解码 | [opus-codec.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/audio/opus-codec.js) + [libopus.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/utils/libopus.js) | 使用 Emscripten 全局 Module/ModuleInstance 和底层内存 malloc/free；老式一体化脚本、UI/global 注入 | **不复制旧 libopus.js**，直接采用成熟的 libopus-wasm 包，避免二次封装原生内存管理 |
| 流式播放器 | [player.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/audio/player.js) | 298 行；AudioContext、Opus 解码、缓冲/播放；依赖 stream-context/blocking-queue/logger 和全局 Module；启动缓冲含无限循环；可能占用单独播放器/会话资源 | **仅条件复用**：保留原始测试通过的模块组合或采用成熟替代播放库；不可直接把所有 UI/全局 Module 迁入 |
| 流式队列 | [blocking-queue.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/utils/blocking-queue.js) | 103 行；原生 JS、无额外依赖；公开 enqueue/dequeue/clear | **优先直接复用**，不重写队列算法；P1 需自动验证等待者释放、清队列和断流处理 |
| 流式播放上下文 | [stream-context.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/audio/stream-context.js) | 221 行；依赖 BlockingQueue/logger；用 WebAudio 安排 PCM 播放、统计待播包；内部长时间消费循环；还创建分析节点服务 Live2D | **有条件直接复用，先做脱离数字人页面的隔离仿真**；不能为了集成整体重写或隐藏长循环/音频资源风险 |
| WS 会话管理 | [websocket.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/network/websocket.js) | 592 行；imports getConfig、uiController、record/player、MCP、OTA、日志；依赖页面 DOM、相机、Live2D 与全局配置，有 UI 反向耦合；包含 hello/listen/stt/tts 协议处理 | **直接整文件移植 NO**。以官方**消息协议**为权威，使用成熟浏览器 WebSocket 平台能力，将少量消息映射到隔离页面。若必要代码超过纯接口连接则停止并再找成熟端到端客户端 |
| OTA 连接 | [ota-connector.js](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/digital-human/js/core/network/ota-connector.js) | 将 OTA WS token、Device/Client ID 放在浏览器 WebSocket URL query；会在日志记录拼接后的 URL。官方测试页允许填设备身份 | **禁止原样放进公网页面**，浏览器不能直接持有设备 token 或在 URL/log/localStorage 泄漏；服务端短效受限 WS 鉴权必须复用旧已成功的前置安全边界 |
| 整套数字人页面 | [digital-human](https://github.com/xinnan-tech/xiaozhi-esp32-server/tree/v0.9.8/main/digital-human) | 独立测试页面、MCP、配置表单、Live2D、唤醒词运行时、可选 8006 调试服务 | **不整套部署**：增加资源、暴露面和无关 UI；仅用独立模块/协议实现最小需求 |

**重要：官方代码的 16 kHz getUserMedia 约束不等于实际浏览器必定给 16 kHz PCM。** recorder.js 的 AudioWorklet 以原样每 960 个样本组包，若 AudioContext 实测是 48 kHz，960 样本只是 20ms 而非目标 60ms；不经正确重采样会改变语速/时长，并导致小智后端 VAD/ASR 异常。不能盲目直接使用该录音文件。

官方 recorder.js 还动态创建 script Blob URL 加载 AudioWorklet；现有站点严格 CSP 下，这可能需要 blob: 许可，而**扩大 CSP 并非本专项默认允许的办法**。优先复用可静态同源加载 Worklet 的现成组件，不放宽生产主站 CSP。

## 3. 成熟第三方模块筛选与证据

| 功能 | 已调查实现 | 来源证据 / 风险 | 决策 |
|---|---|---|---|
| Opus 16k/mono/60ms | [openclaw/libopus-wasm v0.4.1](https://github.com/openclaw/libopus-wasm/releases/tag/v0.4.1) | README 支持 browser+Node、Int16/Float32 encode/decode、单文件 WASM；旧项目 P2 源码与 30-frame 实际 codec CI 已引用 v0.4.1，历史锁定 npm tar SHA256 f645938adcd3381dcae9827ef71248218eaeb8308b6339bd568d1c43a64c5ef8；MIT + libopus BSD 声明 | **选定；P1 在固定依赖下重复运行真实 960-sample/60ms 编解码 CI**。不升级到 latest；不写 WASM encoder |
| 流式降采样 48k→16k | [audiojs/resample](https://github.com/audiojs/resample) / @audio/resample-polyphase | main package.json 标记 umbrella v1.2.5/MIT；polyphase 依赖 ^1.1.1；README 提供 polyphaseStream({from,to}) 的 write/flush 接口，独立发布包 MIT。可跨输入块保留 FIR 状态，规避旧代码线性插值的抗混叠限制 | **首选成熟候选，进入 P1 前必须固定精确 npm tarball/依赖闭包 SHA、许可证并测试 44.1/48→16k 随机分块一致性及 CPU/内存**，候选尚非已集成 PASS |
| WASM 降采样备选 | [axonkit/libsamplerate-js](https://github.com/axonkit/libsamplerate-js) | 浏览器流式 process/flush/reset/destroy；wrapper MIT，libsamplerate BSD-2；独立 WASM 资源、载入与初始化多一环节 | **保留备选**，如 polyphase 不满足音质/延迟/Chrome 则考察；不能自写 resampler 替代 |
| XiaoZhi Web 全套第三方 | [TOM88812/xiaozhi-web-client](https://github.com/TOM88812/xiaozhi-web-client) | 有浏览器话筒、WS 代理、Opus，但 README 明示暂停维护、建议 Chrome/Firefox；Python WS proxy 内含公开调试/额外编码服务逻辑，与现有认证和轻量原则冲突 | **排除整套部署**；只能用来对照协议/缺陷，不能以“成熟”之名引入新 Python 转码服务器 |
| 浏览器 VAD | @ricky0123/vad-web 等 | 完整端侧 VAD 需额外 ONNX/WASM/模型及算力；**现有 xiaozhi-server 已实现 VAD** | **不引入第二套 VAD**，由后端完成语音端点检测 |

## 4. 浏览器支持和最小隔离验收矩阵

| 平台 | 优先级 | P1 自动化证据 | P3 实际用户验收 |
|---|---|---|---|
| 桌面 Chrome (Mac/Windows) | P0 主 | HTTPS 语音授权、真实 AudioWorklet、原生 AudioContext 采样率、16k 重采样、Opus encode/decode、自动恢复 | 连续 ≥10 分钟双方真实语音；消息状态可见；停止后麦克风关闭 |
| iPhone Chrome | P0 主 | 自动化模拟移动端视口**不等于真机**；CI 记录平台实际 AudioContext.sampleRate，动态 44.1/48k 输入适配 | 由最终一次真实 iPhone Chrome ≥10 分钟双向语音验收；浏览器自动播放权限/前后台行为正常 |
| iPhone Safari | P1 备用 | 仅不破坏网页登录与静态资源、基本 WebAudio | 备用兼容性补测；不以单次 Safari 特例阻塞已通过 Chrome 主路径 |

- iOS 上 Chrome 当前主流仍使用 WebKit 栈，不能把“Chrome 优先”当作“无需处理 WebKit 音频限制”；Apple 在 EU/Japan 的替代引擎机制是受授权、按地区和应用分发的例外。原生 Chrome Android/桌面 Chrome 能消除部分 WebKit 差异，但**iPhone Chrome 仍需单独验收**。
- 自动化测 8k/16k/44.1k/48k 音频、960 样本帧与 60 ms 帧长，验证传输包不采用 WebM/Ogg 文件容器（xiaozhi v0.9.8 用 raw Opus WS frames）。
- 模拟 hello、listen start/stop、STT 到达、TTS start/stop、尾音播放、WS断开/重连、浏览器页面隐藏/退出；UI 状态不得在没有 STT 时显示“已识别”或在没有模型回答时显示“播放中”。
- Chrome 会话必须由真实用户点击启用麦克风/AudioContext；不能假定后台自动播放可用。对无声播放要可恢复，停止后立即终止 MediaStreamTrack。
- WebUI 旧版曾半双工：TTS 期间暂停采集，音频尾部后恢复。同样先作为稳定保守基线，不默认承诺打断（barge-in）功能。

## 5. WS/OTA 安全边界与 P2 门禁

- 旧源码 [webui_auth.py](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai/webui_auth.py) lines 202–240 由服务端经**内部 OTA**获取临时 WS 令牌；[Caddyfile.fragment](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/deploy/ai/webui/Caddyfile.fragment) forward_auth 验证已登录浏览器并只将所需鉴权头传至内部 /xiaozhi/v1/；这是一条**历史架构证据**，不是允许直接还原旧 Auth 或重启 Caddy 的指令。
- 首期必须优先复用**现有受保护边缘认证**，配合经源码核实、隔离、能拒绝未授权的服务器侧 WSS 机制；严禁浏览器获得原始 OTA/4B Device-ID/Client-ID/Token。不得使用带 token 的 WSS URL query 或在 JS 日志输出凭据。
- 旧 A04 曾出现“错误设备身份请求仍返回 OTA HTTP 200”安全门禁事件；不能依靠存在 OTA 端点就宣布通过鉴权。必须在 P2 CI/隔离环境针对错误身份/过期令牌/跨会话完成负向检查，任何 200 错误授权即阻断。
- 独立路径仅在 P2 验证通过后接入，禁止复用原 /webui/ 旧回退入口或直接覆盖 Open WebUI root。**不能将官方 digital-human 的整套设备配置表单暴露到公网。**

## 6. 复用裁决与下阶段 Go / Block

- **GO（成熟组件已经找到）：** xiaozhi-server v0.9.8 后端 VAD/ASR/LLM/TTS；libopus-wasm v0.4.1；官方 blocking-queue；官方 XiaoZhi WS 消息协议；浏览器原生 Web Audio/WebSocket；成熟流式重采样候选（audiojs/resample）。
- **CONDITIONAL（源码可用，必须独立测试/核实后才能复用）：** 官方 stream-context + player 音频队列、独立关闭和播放尾音的资源释放；audiojs/resample 具体版本与采样质量；浏览器独立 AudioWorklet 的同源资源/CSP；服务端授权前置机制。
- **NO-GO（不得整套直接复制/部署）：** official digital-human UI+wakeword/MCP/Live2D；官方已与 UI/设备凭据耦合的 websocket.js/ota-connector.js；官方全局 Module 旧 libopus.js；暂停维护的 TOM88812 全套 Python 转码中间层；未经测量的自写 VAD/TTS/重采样/播放器。
- **P1 开发门槛：** 先用固定、公开成熟组件通过真实编解码、重采样和缓冲 **自动化**测试；若不达标，不得编造“thin adapter”重新开发，只能在 P0-2 的同一 PR 追加更多成熟候选调查并更新路线图。
- **P2 开发门槛：** 既有 xiaozhi-server 实际身份门禁可信、旧/新服务隔离、Owner 的 Chrome 会话授权边界获验证；否则停止生产接入。
- **计分：** P0-1 文档+PR #20 已合并，权重 8/100；本 P0-2 只有在上述证据审计、适用 GitHub 检查及本 PR 合并后才得 7/100。P1/P2/P3 均未开发验收；历史语音成功不能挪作新功能验收。

## 7. 下一任务（按规划，不越级）

进入 P1-1（18/100）以前，仅做**隔离环境**真实 codec/resampler/队列兼容性验证。只改新增语音专项源码与 CI，不改 Open WebUI 镜像、模型/Whisper、首页、左麦克风、图片、DDGS、Cloudflare、当前生产路由、A03/A04 或 4B。P1 尚未取得任何功能实现或 Chrome 实机验收。
