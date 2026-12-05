# S3-Voice 轻量连续语音客户端 — GDGS 全阶段路线图 V1

日期：2026-11-30。此路线图是**现有 S3-Voice-web 项目的新增、并行的连续语音专项**，不重算已运行 Open WebUI 主线的累计 80% 进度，不属于微雪 4B 固件项目。仓库：Jackyhuang83/s3-voice-web。

## 0. 不可回归的已验收基线

- **浏览器：Chrome 为主，Safari 为备用。** 验收包括桌面 Chrome 和 iPhone Chrome；iOS Chrome 不可假定使用 Chromium 内核而完全避开 WebKit 限制。拒绝“只在桌面 Chrome 通过就称 iPhone 通过”。
- **Open WebUI 原封保留：** 文字会话/历史、图片上传分析、DDGS 联网搜索、**左侧麦克风语音转文字 → 输入框 → 用户发送 → AI 文字回答**。该左侧语音路径已经被用户实测通过，不改 STT 引擎、本地 Whisper 配置和相关组件；也不将它移植到小智。
- **只有右侧“连续语音通话”另建方案。** 新的轻量客户端独立路径/页面、隔离的部署、既有 xiaozhi-server v0.9.8 执行 VAD/ASR/LLM/TTS。语音对话历史与 Open WebUI 文本历史首期不强求同步。独立服务失败不影响 Open WebUI。
- 不修改当前 Open WebUI 官方镜像、root 路由、Cloudflare Access/Tunnel、在用 Caddy 主配置、A03/A04/设备身份、ESP32 4B 固件；不得公开原有 OTA、Device-ID、Client-ID、WS Bearer；禁止在浏览器 localStorage/URL 中保存服务凭证。
- 只允成熟组件之间确实缺失的**采样率/数据格式映射、事件/认证接口连接、配置映射**，不得自行重新实现编解码、ASR/TTS、播放器或 WebSocket 服务器。找不到成熟方案时停止并报告，不能以“适配层”重写。
- 生产不可因 GitHub PR 自动更新。先隔离 CI/预演、不可变版本锁定、旧容器/路由/数据库保持可回退，再由受控独立上线。减少用户测试：所有模拟和浏览器自动化通过后，最后仅要求一次真实 Chrome 连续对话验收；Safari 为兼容性补测。

## 1. 完整路线图 — 8 PR，P0～P3 合计 100 点

| 阶段 | 阶段权重 | PR 与单项权重 | 依赖 | 集中交付 | 必须满足的验收门槛 |
|---|---:|---|---|---|---|
| P0 证据/成熟方案审计 | 15 | **P0-1 / 8** | 无 | 当前生产保护边界、旧版实测证据、全阶段计划与回退约束 | 旧仓库 Git 历史/目标 main/PR #18 的真实证据齐全，计划先入 GitHub；不碰生产 |
| P0 证据/成熟方案审计 |  | **P0-2 / 7** | P0-1 | 官方 digital-human 逐模块依赖分析、libopus-wasm/重采样/浏览器/API 安全方案选型 | 记录可直接复用、需最薄适配、禁止复用的逐模块清单；确认许可证、版本、Chrome/iOS 风险；不能找到成熟库就 BLOCK |
| P1 独立 Chrome 语音客户端 | 35 | **P1-1 / 18** | P0-2 | 只集成已认可的成熟录音/重采样/Opus 编解码/播放队列，构建隔离静态页面 | CI 真正运行 48k→16k→Opus→PCM 往返、960 样本/60ms、丢包/队列/资源清理；没有假造“真机已通过” |
| P1 独立 Chrome 语音客户端 |  | **P1-2 / 17** | P1-1 | 最小会话 UI、真实小智 hello/listen/stt/tts 消息映射（薄适配） | 模拟 WSS ASR→LLM→TTS 多轮、半双工状态、打断/退出；不写第二套语音协议栈 |
| P2 后端安全与隔离接入 | 30 | **P2-1 / 15** | P1 | 复用已验证的服务器端 OTA/短效令牌机制及 Cloudflare 授权，独立新路径 | 无凭据、伪造设备/会话跨用必须拒绝；CI 不展示任何私钥/语音正文；不修改 A03/A04/4B |
| P2 后端安全与隔离接入 |  | **P2-2 / 15** | P2-1 | 最小可逆隔离服务，只连接既有 xiaozhi-server；历史配置不直接覆盖 | 独立真实 WSS 101、hello/音频回环、合法/拒绝认证、Open WebUI 原有路由/容器身份前后不变；不需要部署第二套语音核心 |
| P3 自动化稳定和发布 | 20 | **P3-1 / 10** | P2 | 预先自动化 Chrome 会话、网络重连、tts.stop 尾音、半双工、队列积压、取消/资源释放 | 真实自动化浏览器+模拟网络（断流/恢复）、≥20 轮合成语音往返、0 数据/凭据泄漏；性能指标实测记录而非拍脑袋承诺 |
| P3 自动化稳定和发布 |  | **P3-2 / 10** | P3-1 | 生产隔离发布与不可变回滚；用户一次性 Chrome 真机验收、Safari 备用补测 | Chrome iPhone/实际使用设备连续 ≥10 分钟真实双向语音且无死锁；原 Open WebUI 左侧 STT/文字/图片/搜索不回归；明确记录未通过项 |

**依赖顺序：P0-1→P0-2→P1-1→P1-2→P2-1→P2-2→P3-1→P3-2；每阶段 2 PR，任何 CI 失败在同一 PR 修复。** 重大变更先改本表再开发，禁止凭一句“先试试”跨阶段上线。

## 2. 先前工作与防重复研发证据

- **2026-11-28 旧版 iPhone Safari 语音曾至少一次完成识别/语音回答。** 源仓库 Jackyhuang83/s3-voice-4b-proxy 历史提交 fba9f4a77a665842baade41f4c27637223e659ea：docs/ai/P2-WEBUI-AUDIO.md；当时识别偶发失败/响应慢，未通过 10 分钟连续对话。
- 旧版 webui/audio-ui.mjs（会话 WSS），audio-opus.mjs（libopus-wasm v0.4.1），audio-worklet.js（麦克风 PCM）是审计参考，不回滚旧自研 UI。旧源码已在 PR #65 删除，但 Git 历史可读。
- 现有 xiaozhi-server v0.9.8：既有 VoskASR + 模型兼容 API + EdgeTTS，服务端保持原有配置；旧前端通过 /webui/ws → 内部 /xiaozhi/v1/ 运行；不向浏览器透露设备凭据。
- 当前官方 Open WebUI v0.13.5 的左侧 STT 和右侧 Call 本来就是两条不同的客户端流程。右侧现有 bug 不等于左侧需修。PR #18 仍 Draft，不能误称已通过连续语音验收。
- 当前 README 是项目真实边界依据：S3-Voice Web 项目 ≠ S3-Voice 4B 固件项目。新语音专项不触及独立的微雪设备固件。

## 3. 首期目标架构与回退

Chrome（桌面/iPhone）
  → 现有 HTTPS/Cloudflare Access
  → Open WebUI 官方页面：文字/图片/搜索/左侧语音转文字【冻结】
  → 另一个隔离的轻量连续语音页面【新建，不 fork Open WebUI】
       → 浏览器原生 AudioWorklet + 审计批准的成熟 Opus/缓冲组件
       → 经单独授权的 WSS 路径
       → 现有 xiaozhi-server v0.9.8 的 VAD→ASR→LLM→TTS
       → Opus/音频播放

- 初期语音入口允许同域链接/独立路由，不覆盖 Open WebUI 原右侧通话实现；官方 UI 插件能力核验后再决定是否能合法替换入口。**不是两个模型并行重复回答。**
- 数据边界：语音会话与 Open WebUI 历史**暂不共享**，不发明一个两端数据同步协议。
- 回滚：只停/撤新语音页面和新路由，旧主站镜像、数据卷、身份/访问设置、旧回退入口完全不变。

## 4. 当前量化进度及下一个任务（2026-11-30）

本路线图的八个 PR 权重与依赖仍然有效；以下为与 GitHub 已交付证据一致的更新。源码审计、GitHub CI、真实 VPS 受保护连通性、Chrome 真机音频验收分开计算，**不因 CI 绿而提前领取 P2 生产门禁权重**。

| 阶段 | 已完成 PR / 权重 | 未完成 PR / 权重 | 阶段完成率 |
|---|---|---|---:|
| P0 成熟方案审计 (15) | P0-1 #20 (8/8), P0-2 #21 (7/7) | 无 | **100%** |
| P1 独立 Chrome 语音客户端 (35) | P1-1 #22 (18/18), P1-2 #23 (17/17) | 无 | **100%** |
| P2 Auth 与隔离接入 (30) | 无 | **P2-1 #24 Draft (0/15)**, P2-2 (0/15) | **0%** |
| P3 稳定与发布 (20) | 无 | P3-1 (0/10), P3-2 (0/10) | **0%** |
| **整体 (100)** | **50/100** | **50/100** | **50%** |

当前 PR：**#24 Draft，继续进行同 PR 内的集成配置与 CI 修复，不能合并或公布生产启用**。

在真实 VPS 只读检查中，已证实原 Auth 的 `ws_auth`、Cookie/Origin、登录/注销、会话常量以及 `/internal/ws-auth` 派发前缀与固定历史源码的 AST 结构一致；其普通 GET 路由与 UI/helper 不同。已冻结继续追究不相干的 UI 源码差异，不更新或覆盖生产 Auth。

本阶段已准备官方 Caddy `voice-client/security/voice-sidecar-candidate.Caddyfile` 与 `voice-sidecar.compose.candidate.yml`，只映射 `/voice/` 与 `/voice/ws`，Opt-in profile，无主机端口；配置全部以 Caddy 内置功能 + 已有 Auth/XiaoZhi 复用，无新增认证服务或 Tunnel。参考 `voice-client/security/P2-1-CANDIDATE-ACCEPTANCE.md` 中的可回退上线门禁。即使合成 Caddy 101/403 全绿，仍**不能**证明 Open WebUI 登录 Cookie 等于旧 Auth 会话、Cloudflare Access 精确覆盖、生产 WS 101/403、真实 XiaoZhi hello 和 iPhone 10 分钟实机音频。

下一项任务：在不要求用户继续重复执行诊断脚本的前提下，集中完成隔离候选自动化、版本锁定与生产回退审查；未具备只读 Cloudflare Access 范围与实际登录兼容性证据时，P2-1 保持 BLOCKED。最后仅在有充分证据、可逆性和明确保护范围时进行一次统一的正式验收。

## 5. V2 纠偏：旧版已验证连续语音源码优先

**重大计划调整先于代码（2026-11-30，用户要求立即复用旧版）。**
V1 P1 已完成的浏览器音频验证和 PR #20～#23 权重保持不变，不继续在它们上面开发另一套语音栈；P2-1 #24 **本 PR 内收敛**，取消对全量旧 WebUI helper/AST 的重复研究。项目阶段、数量、依赖、权重和验收不变；唯一变更是 **P2-1 的交付实现与 P2-2 的部署顺序**：

| 工作 | 成熟复用 | 允许的最薄适配 | 严禁改动 | 验收 |
|---|---|---|---|---|
| P2-1 PR #24（15 点） | 精确复用 `s3-voice-4b-proxy@fba9f4a` 的 `webui/audio-ui.mjs`、`audio-opus.mjs`、`audio-worklet.js`，原版已工作过 | **只修改静态目录、ESM 库进口、旧 WSS 路径与必要的原有会话入口**；简化为独立语音页面，不移植旧自研文字/搜索 | 不开发新的录音/编解码/播放器/WS 协议，不重写旧 `audio-ui` 的消息处理；不改现有 Auth | 旧来源 SHA 校验和适配 diff 白名单、Chrome WebAudio/真实 Opus/WS 合成闭环、原有 Auth 101/403、独立发布包通过，真实生产 Access 门禁未过不计点 |
| P2-2（15 点） | 现有 Caddy + Auth + Tunnel + xiaozhi-server | 只启用新路径并按需复用旧 owner 登录 | 不重启主 Open WebUI / A03 / A04 / 4B，不建第二条 Tunnel | 原始服务 ID 不变，Cloudflare Access 覆盖实际 `/voice/*`，真实登录/WS hello、可回滚 |
| P3-1（10 点） | 旧版中已有尾音/缓冲控制和 P1 官方 CI 音频组件 | 仅自动验证可回归与真实延迟 | 不再为历史上已工作的流程重新定义需求 | ≥20 轮合成和故障回放，浏览器/音频源清理正确 |
| P3-2（10 点） | Chrome 实际测试及现有 Open WebUI 回归 | 必要的兼容修补 | 不影响原有文字/图片/搜索/左侧 STT | 真实 Chrome ≥10 分钟无死锁，原网站不回归 |

**最短可立即使用路径（在生产尚未更新前）**：历史旧版前端在 `/webui/` 与 `/webui/ws`；若现有 Access/Tunnel 仍保留此路由，用户可以直接访问 `https://webvoice.cncloudx.com/webui/` 使用它，**不必等待新客户端**。是否仍在线、认证是否允许、音频实际可用均未经实时验证，绝不可声明已恢复。任何生产新路由只能在授权访问当前 Cloudflare + VPS 真实配置并通过 fail-closed 门禁后启用。

**证据分级**：旧版 Git 源码已定位并可复制；历史语音实测曾成功，但未证明当前生产可用或无断音。P2-1 源码+CI、Cloudflare 授权、生产 WS、真人语音分别独立记账，仍保持 P0 100%、P1 100%、P2 0%、P3 0%、专项整体 50%；PR #24 Draft、绝不因代码通过提前合并。


## 6. 2026-11-30 生产实机验收：原有 /webui/ 连续语音两轮成功；停止替换

**证据来源：用户按照旧版入口测试步骤，明确反馈两轮连续语音正常；本次反馈未单独复述浏览器或设备型号：**
> 旧版 /webui/ 可以进入，连续两轮语音都正常。

**确认通过（真实生产 + 人工验证，非 CI 模拟）：**
- 已可通过既有 `https://webvoice.cncloudx.com/webui/` 进入原有页面。
- 用户连续完成两轮正常语音交互。由此确证这条现有公网入口、浏览器麦克风和实际 XiaoZhi 语音路径至少完成两轮往返。
- 用户并未报告这两轮出现断音或必须重复点击麦克风。

**未确认，不得推论：**
- 10 分钟以上连续会话、断网/后台恢复、TTS 尾音、长时间资源稳定性尚未实测。
- 具体 Cloudflare Access 策略是否按新 `/voice/*` 路径覆盖、用户生产各容器版本/身份 ID 是否完全一致，并未核实。
- 本次成功是**现有生产 /webui/**；不是 Draft PR #24 的新 `/voice/`，不算新路线的 P2/P3 验收。

**纠偏后的执行决定（GDGS 范围变更）：**
1. **现有 `/webui/` 是立即可用且实测两轮正常的稳定版连续语音入口。** 从此优先维护现有实现，禁止为已能实现的功能重新部署平行新客户端或新 WSS 路由。
2. **PR #24 保留 Draft/暂停合并与上线。** 此前恢复的历史源码、离线 Chrome 回归和隔离 Caddy 候选保留为仅供回归/未来回退的证据，不触碰当前生产；不用为了既有语音能力而新建 `/voice/`。
3. 下一步只做**一次真实连续 >=10 分钟验收**：旧 `/webui/` 不重复按麦克风、在完整 AI 语音播报后自然继续说话；记录是否断音、卡住、不再监听、WS 断开。再一并确认现有 Open WebUI 文字、图片、搜索、左侧 STT 正常（如近期已验证可按现有证据引用，避免重复操作）。
4. 如果真实 10 分钟测试通过，停止当前替代客户端生产开发；如失败，仅针对发生的真实问题，先复用**现有生产旧代码**定位修复，而不是再次重写整套语音栈。生产修改必须可逆并有验证，不自动合并 Draft。
5. **既定新 /voice 专项权重不挪用**：P0 15/15，P1 35/35，P2 0/30，P3 0/20，总计 50/100，是*暂停的替代方案*进度。现有 /webui/ 基线另记“真实连续两轮 PASS / 10 分钟待验收”，禁止用上述 50% 表示现有生产只能用一半。

**当前 PR：#24 Draft，冻结替代部署；下一任务：现有稳定入口的一次性 10 分钟真实连续语音验收（不要求重复运行 SSH 或 AST 诊断）。**


## 7. 用户新指令：立即测试 NEW /voice/（2026-11-30）

用户明确要求：**“旧版你老是测啥啊，开始新版测试吧”**。因此纠正第 6 节的“暂停替代方案”临时决定，重新启用 PR #24 的 **新版隔离发布验证**；第 6 节旧版两轮 PASS 仅用于保留稳定回退基线，不得拿旧版验证冒充新版通过。

具体顺序：
1. P2-1（#24，15 点）：已验证的旧语音音频模块作为**新版 /voice/ 页面**的引擎，复用现有 Auth 和 XiaoZhi。保持原本 3/3 CI 绿、代码指纹、浏览器合成两轮通过。
2. P2-2（15 点）：**本 PR #24 内新增可复现的 staging/preflight 脚本（只读生产服务、受控新 Sidecar，无主机端口，旧服务不停机），并为同一次上线提供严格 fail-closed Access/路由门禁、候选 URL、回滚。** 上线后的生产 Access / WSS 需单独验证，未通过不发生产完成声明；阶段 P2-2 的实现变更按规划在 PR #25 收口，不新开无意义 PR。
3. P3（20 点）：仅对**新版 /voice/** 做 Chrome 实机连续语音和旧版/Open WebUI 不回归验收；旧版作为回退，不重复要求用户再测试旧版两轮。

当前源码 CI 仍可作为新版预验；没有 VPS SSH / Cloudflare 管理工具，不能伪称当前 `https://webvoice.cncloudx.com/voice/` 已发布。CI 证实与真实 Access 会话、生产 WSS hello/audio、真人语音分开记账。

阶段权重不调整：P0 15/15、P1 35/35、P2 0/30、P3 0/20，**整体 50/100**（替代方案），生产发布仍 BLOCKED。

## 8. 用户确认复用现有 /webui/ 入口（无需 CF 变更）

2026-12-01 用户明确要求复用旧版正在使用的 CF/Access/域名/URL，旧版自研页面不再使用。最终以同一个 /webui/ 页面替换为新版语音专用 UI，保留原来的 /webui/ws 和 /webui/api/*，不建 /voice/ 路由、不动 Tunnel。

**源码证据：**原有 Caddy 和 webui_text.static_target 是严格路径白名单，只允许 /webui/、/webui/app.js、/webui/app.css、原有音频 JS/vendor、/webui/api/*、/webui/ws 等；新建 /webui/legacy/* 会返回 403。原有 Auth 容器把 /opt/s3-voice-webui/src 只读挂在 /project，已存在经过验证的 webui_v3_publish.py 三静态文件原子发布/本地备份流程。旧版 audio-ui.mjs 已有声音交互，无须替换。

| PR | 交付 | 权重 | 验收 |
|---|---|---:|---|
| P2-1 #24（保持本 PR） | 新版三静态文件 index.html、app.js、app.css，沿用原 audio-ui.mjs/opus/worklet，严格后备与原子回滚脚本 | 15 | 旧静态白名单证据、登录/会话 DOM、Chrome 模拟、备份发布脚本源审、CI |
| P2-2 #25（不提前拆分） | 实际 VPS 受控部署至原 /webui/ 并实时验证 | 15 | Auth/ws 响应、现有容器 ID 不变、无 CF 改动、可回退 |
| P3-1、P3-2 | 真实连续 10 分钟音频与官方 Open WebUI 回归 | 各 10 | 新页面可对话，无断音，文字/图片/搜索/STT 不回归 |

本项目仍按 P0 15%、P1 35%、P2 30%、P3 20% 合计 100%，总完成 50%。P2 源码和 CI 通过不等于生产通过。保护旧三个网页文件备份，严禁改生产 webui_auth.py、webui_text.py、audio-ui.mjs、audio-opus.mjs、audio-worklet.js、Caddy、Tunnel、4B、xiaozhi-server、官方 Open WebUI 根路径。

本节取代第 6 节的暂停决定与第 7 节的新增 CF 路由方向；历史 /voice/ Sidecar 候选不作为本次发布手段。


## 9. 2026-12-01 音频队列修复与首帧延迟专项（不改变 8 PR／阶段权重）

**用户实际验收证据**：iPhone Chrome 新版 `/webui/` 登录成功；XiaoZhi 连续语音成功；此前的 `音频队列过长，已停止` 在经严格 SHA 校验、单文件备份、原子发布的 FIFO 修复后不再阻止本次实测连续聊天。当前首帧等待仍高：浏览器上一轮 `TTS 首帧 20.9s`，VPS 既有日志中模型请求至第一段语音准备 `n=3, 13.0s/12.2s/20.7s`（中位数 13.0s）。**这不是逐轮时钟同步，也不是证明 EdgeTTS 单独用了 20s**。

**成熟方案复用核查**：官方 XiaoZhi `v0.9.8` 的 `core/providers/llm/openai/openai.py` 已使用 Chat Completions `stream=True`；`core/connection.py::chat` 将响应块送给 TTS；官方 `core/providers/tts/edge.py` 的 `text_to_speak(..., None)` 会完成首句音频收集后返回。官方同版含有 `performance_tester/performance_tester_llm.py` 和 `performance_tester_tts.py`，但默认会并发测试多个提示和供应商，不适合直接在既有生产服务器原样运行。**使用官方 LLMProvider、Edge TTSProvider 的最薄测量适配，不实现另一套 LLM/TTS/ASR、协议或播放队列。**

**新增 PR #24 内专项检查，保持现有依赖、数量和权重不变**：

1. `read-only-first-audio-latency.py`：既有 Docker 日志只读聚合，已获 VPS 实测。输出无语音内容、Key、设备标识。
2. `measure-official-llm-edge-first-voice.py --audit`：仅打开容器内 YAML，确认选用组件、流式代码路径、首句 TTS 实现，不进行网络请求或容器重启。
3. `--measure`：**用户明确运行此模式才允许**使用同一运行中容器的官方 Provider 做一次极短模型请求（可能产生费用）与一次 Edge TTS 短句生成，输出模型首段文字/首句标点时间以及 TTS 整句完成时间，不打印内容、供应商模型名或密钥；严格仅供定位，**不能把短句测试当作长对话生产性能**。
4. 根据实际测量选择一个成熟组件选项并做隔离基准、回退与生产验收：模型首有效内容慢优先核查真实流式/思考设置；TTS 短句慢优先调研官方兼容的成熟流式 TTS，而不是盲目更改 `tts_audio_send_delay` 或浏览器缓冲。

**验收门槛**：安全/源码验证 → CI 假 Provider 与原有真实 Chrome 回归 → 真实受控样本 → 可逆单项变更 → iPhone 连续聊天实际首帧性能对比；首帧目标 <5 秒仅作为优化目标，未经采样达标不宣布通过。不改现有 Open WebUI 正式服务、4B 固件、Cloudflare、Caddy、原有登录和已稳定的 FIFO；没有实时 VPS 接入时不能宣称服务已优化。

**阶段进度**：P0 = 15/15（100%）、P1 = 35/35（100%）、P2 = 0/30（0%，既定安全验收口径未更改）、P3 = 0/20（0%，10 分钟和低延迟完整验收未达），总体 50/100（50%）。本次音频功能真实通过与首帧性能尚未达标分别记录，PR #24 保留 Draft。


## 10. 2026-12-02 低推理模式官方复用与隔离 A/B 门禁

**已有真实证据**：原始 SDK 事件在第 2.040s 到达，首个可播报文本直到第 21.252s（相差 19.212s），推理字段事件 0、`<think>` 标记 NO。不能据此断定没有隐式推理，也不能确认任何第三方代理已经尊重禁思考参数。LLM 第一可见文本 19.428s，EdgeTTS 整句短样本 2.305s；优先优化模型 TTFT。

**官方源码优先**：
- 固定的 XiaoZhi 上游发布版 `v0.9.8`：`main/xiaozhi-server/core/providers/llm/openai/openai.py` 使用 `stream=True`，`_apply_thinking_disabled` 只为命中已知上游域名的请求注入参数；**无法直接从 YAML 对任意 OpenAI 兼容代理通用关闭推理**。
- 官方仓库最新主分支的同一 `openai.py` 已支持实例级 `thinking` (`off/low/medium/high`) 及 `chat_template_kwargs`，属于现成成熟功能，后续评估官方版本升级/配置复用；但这不是对现有生产固定 Docker 摘要所支持能力的证明。其 `thinking: off` 使用 `extra_body.thinking.type=disabled`，并非各 OpenAI/兼容模型的统一协议，**不能直接当作通用修复**。
- 官方模型 API 文档：OpenAI Chat Completions `reasoning_effort=low` 的适用性由具体模型决定，部分新模型明确不支持 `none`；阿里云 Qwen3.6/3.7/3.8 部分混合推理模型通过 `extra_body={"enable_thinking":false}` 关闭；DeepSeek 官方有其 `extra_body={"thinking":{"type":"disabled"}}` 格式。来源分别为 https://developers.openai.com/api/docs/guides/reasoning 、 https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions 、 https://api-docs.deepseek.com/guides/thinking_mode/ 。**仅特定官方型号的精确 ID 白名单可进行隔离请求测试**。

**PR #24 同 PR 内增补**：现有 `measure-official-llm-edge-first-voice.py --compare-low`。读取运行容器内本地原生 YAML，仅对文档支持的精确型号测试，绝不显示私有模型 ID/地址/API Key、正文或推理；未识别型号时零 API 调用返回 BLOCKED；已由当前固定 XiaoZhi 版本自动应用同等禁思考规则的官方直连地址返回 ALREADY_APPLIED。其余最多两次小规模官方 SDK Chat Completions 流式调用（相同短输入、同一型号、每次至多 64 Token、零 SDK 重试、固定超时）：一轮原配置，一轮官方文档低推理参数；只输出两个首个 SSE/有效文本时间和初步性能对照。经第三方代理时标注 `RELAY_UNVERIFIED`，API 成功/变快**并不能证明代理严格应用了参数**。一次单样本 A/B 仅为候选筛选，非生产验收。

**下一步依赖和验收**：官方文档白名单 + 本地语法/安全 CI → 用户单次授权隔离 A/B（可能计费）→ 根据对照选择已验证的官方版本与配置能力或已有快速模型方案；若缺少成熟兼容实现不准私自新增模型调用引擎。上线前明确在用实体 4B 是否共用该全局 LLM 配置，只对目标服务做备份/可逆发布；必须验证 ChatGPT WebUI 文字、图片、搜索、原有语音及 4B 不回归，最后才确认 iPhone 真机首帧指标。P0/P1/P2/P3 权重、8 PR、现有 PR #24 Draft、整体 50% 均不改变。


## 11. 2026-12-02 网页推理强度：原生文字设置与语音会话级薄适配

用户要求网页支持 Off、Low、Medium、High，文字与语音独立。继续原有 8 PR、阶段权重、P2-1 #24 Draft，不另设平行语音服务。生产已能连续聊天，保留其不可变版本。

- 文字聊天：官方 Open WebUI v0.13.5 的 `src/lib/components/chat/Settings/Advanced/AdvancedParams.svelte` 已有 `reasoning_effort` 自定义输入，默认 Custom 初始化 medium。保留原生功能，不 fork、不重写，不直接改生产文字设置；实际接口支持档位仍需验证。
- 语音：本地 YAML 模式下 XiaoZhi v0.9.8 的 `WebSocketServer` 为连接创建独立 `ConnectionHandler`，但共享 `self._llm`；`ConnectionHandler.chat` 调用现成 `LLMProvider.response(..., **kwargs)`，固定版目前未转发 reasoning_effort。官方主分支的实例 thinking 配置不是请求级/用户级控制。禁止修改共享 LLM 实例属性或全局 model_name，禁止把新选择写入共享 YAML；禁止为此启动完整 Manager。
- 候选适配：优先使用官方 OpenAI SDK 已有 `reasoning_effort` 请求参数、现有 XiaoZhi 连接/消息处理器和标准 HTML select，增加必要的会话设置字段映射。只允许 Low/Medium/High，Off 映射 none 且仅在模型明确支持后开放；现有 A/B Low 2.153s vs 7.700s，仅单样本，relay 参数是否执行仍未确认。默认 Low 仅在本功能正式启用且后端确认时生效；旧版或非浏览器客户端不传字段时行为完全一致。未证明模式支持不得显示为已启用。
- 依赖与验收：P2-1 官方能力及薄适配候选、无共享状态/跨会话泄漏的离线验证；P2-2 原 /webui/ 保护、当前运行镜像源码校验、受控备份/回退及真实请求能力门禁；P3-1 两会话独立、无效选项拒绝、语音 FIFO/Opus 旧回归；P3-2 实机一次验收和文字/4B 无回归。候选后端变动不得自动进入当前生产镜像，先验证授权浏览器会话和设备隔离。若缺少安全映射或上游实际支持，停止上线，不假称已实现四档。

进度保持 P0 100% / P1 100% / P2 0% / P3 0%，整体 50%（既有正式验收口径）；新增功能未获正式生产验收。


## 12. 2026-12-02 优先统一 Open WebUI 界面（用户新指令，先集成）

本节调整交付顺序，原 8 PR 和权重不变：先实现文字界面内的连续语音，再启用推理强度候选。保留实际已工作的 /webui/ 与小智服务为回退；不是将两个后端、数据库或账户合并。

官方调查：Open WebUI v0.13.5 `MessageInput.svelte` 原生 Voice 按钮 → `voiceCall` / `showTabs` stores → `Tabs.svelte` 的 Voice 标签 → `MessageInput/CallPanel.svelte`。原生 Realtime bridge 要求 OpenAI Realtime 协议，不是 XiaoZhi WSS + Opus，不可直接改地址。官方 Action 函数为消息级，sandbox rich embed 未证实有相同登录及麦克风权限，不能替代这里的原生 Voice 面板。参见 https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/ 、 https://docs.openwebui.com/features/extensibility/ 。

候选：仅适配上述原生 Voice 入口和 CallPanel 的内容为同源 /webui/ iframe；不新增网页框架、独立域名、认证代理、LLM/STT/TTS 或音频实现。保持原生 STT 按钮、聊天/搜索/图片。原语音页面的 owner cookie 仍是独立访问门禁；有效 cookie 可沿用，未登录需在面板内登录，不承诺 SSO 或聊天历史合并。面板关闭、被隐藏或切换标签时卸载 iframe，避免后台麦克风。新候选暂不含推理强度变更。
 
安全边界：已有 /webui/ HTML meta 及历史静态响应的 frame-ancestors 'none'/X-Frame-Options DENY；必须仅对 /webui/ HTML 确认实际响应后将 frame-ancestors 改为 'self'、X-Frame-Options 为 SAMEORIGIN，不允许跨源嵌入，不改变其余 CSP、Access、owner auth、API、WS 路由。优先复用网关原生精确响应头规则，**生产源码/响应头未确认时不部署**。父页面若有额外 frame-src 或 Permissions-Policy 限制，必须先核对，不能宽泛放开。

| 原 PR | 本次交付顺序 | 权重 | 验收 |
|---|---|---:|---|
| #24 P2-1 | 固定 Open WebUI tag 最小 UI 适配候选；原生组件编译与面板安全回归；推理候选暂存 | 15 | 既有功能/源文件指纹、仅同源、关闭/隐藏卸载、无自动麦克风 |
| #25 P2-2 | 受控构建并发布统一 UI，针对实际网关的同源 framing 适配，现有路径和回退备份 | 15 | 实际构建、登录、原生文字与面板、真实 WS、回滚 |
| P3-1 | 统一页面真实连续语音；再接入已验证档位选择 | 10 | Chrome/iPhone 实际连续对话、隐藏关闭停止 |
| P3-2 | 性能、稳定和原生文字功能不回归 | 10 | 真实首帧与长会话；旧入口可回退 |

P0=100% (15/15)、P1=100% (35/35)、P2=0%、P3=0%，整体50%，仍按正式验收门禁。原先未发布的推理强度候选不删除、不抢先上线；统一界面优先。此节允许**最小原生 UI 嵌入适配**，不修改现有生产文件、不创建新的后端。没有可验证的实际 VPS 部署权限时不声称正式集成。


## 13. 2026-12-02 统一登录（用户要求，先于推理档位发布）

生产统一界面已由用户返回全部 UNIFIED_* 发布 PASS，进入 Voice 面板仍要求旧 owner 密码。原 8 PR、权重保持不变；P2-1 #24 增加会话认证适配与候选 CI，P2-2 受控上线/回退，P3-1 真浏览器登录与连续两轮、退出停止、再做推理档位；P3-2 真实性能验收。原有 P0/P1 不重做。

官方复用：Open WebUI v0.13.5 固定提交 926f826eaef6179c092a936eede6c7363e425975，backend/open_webui/routers/auths.py::get_session_user 使用 get_human_user；utils/auth.py::get_current_user 支持 HttpOnly token Cookie、签名/会话有效性校验、拒绝失效用户；get_human_user 排除 API key/非人类 session token。复用 GET /api/v1/auths/ 的服务端结果，不自行签发/解析 JWT，不传旧密码，不将 token 交给前端 JS。仅现有内部语音 Auth 向同一私有网关固定官方路径转发 token Cookie，禁止跟随重定向，响应只取权限，不转发 token、个人数据或异常内容。原 WS gate 的 gateway secret、Origin、method、URI、专用网页设备身份、OTA 及上游 token 流程保持不变；只替换旧 owner session 判断。旧 login API 禁用，旧 cookie 不再授权，原代码备份可回退。

权限边界：先保持原 owner-only 范围，Open WebUI admin 人类会话可用；普通账户不自动获得语音（既有小智共享浏览器设备身份与历史隔离未证实）。后续家庭多账户必须单独证明隔离及权限映射，不承诺本次开放。每次新 WS 握手直接校验，正常浏览器在页面会话失效时停止音频及 WS；已建立的恶意/非标准客户端 WS 不能只靠握手认证立即撤销，不宣称实现实时服务端踢线。Caddy/Cloudflare/4B/模型/音频模块不修改；只重启必要的既有网页 Auth 容器（需结束通话）；源码及旧页面备份，异常回退。验证缺失/伪造/过期 Cookie、普通角色、原 owner cookie、跨 Origin、权限接口超时、正确管理员，真实 HTTP/WS gate 保留，无密钥输出。当前正式验收仍 P0 100/P1 100/P2 0/P3 0，整体50%；若 live AST/挂载与已验证基线不匹配则拒绝部署。


## 14. 2026-12-02 统一入口/登录生产部署后：推理档位及低延迟

继续原 8 PR、阶段权重和既有安全门禁，不重复统一 UI/登录。用户已提交统一 UI 和原生会话认证的生产脚本 PASS 证据；真实浏览器的完整持续对话验收仍单独记录。默认 Low；Off=none（仅模型支持时），Medium/High 同理；文字原生设置保持独立。

| 阶段 | PR/权重 | 本次剩余交付及验收 |
|---|---|---|
| P0 | 2 PR / 15% | 已通过，保留 |
| P1 | 2 PR / 35% | 已通过，保留官方音频/浏览器回归 |
| P2 | #24 15% + #25 15% | #24 修正原候选：不信任客户端 feature；采用官方 AuthManager 复用、现有已验证网页登录门禁的专用签名证明、服务器会话绑定、模型能力和参数映射；Gitleaks 历史与工作树扫描；CI 隔离回归。#25 才是 live 镜像/网关/权限与配置核验、支持档位受控真实 API 验证、私有运行时密钥和完整回退，受控发布 |
| P3 | 2 PR / 各 10% | 两轮与 10 分钟真实 Chrome/iPhone 语音；语音档位独立、文字回归；端到端首帧目标 <5s，按实际分布验收 |

当前固定 XiaoZhi v0.9.8 的 `WebSocketServer._llm` 为共享对象，`auth.enabled` 可关闭，device/client ID 与客户端 features 均不能独立作为信任依据。官方 `core/auth.py::AuthManager` HMAC-SHA256 令牌绑定 client_id/device_id，可在既有认证成功的网页握手复用独立用途的短时证明；不得在 GitHub 存放真实签名密钥、真实设备身份、上游 bearer。需在运行时从受保护配置派生/配置隔离用途密钥，严格审查实际网关是否仅在认证通过后传递证明；小智连接在任何日志前清除证明，不记录原始握手 headers。无证明/伪造/过期/不同设备时保持原行为。旧候选并非可直接发布。若生产信任链、运行时来源、专用身份、4B 共享服务边界或回退无法证实，则停止发布，不能绕开。不得擅自重启/改动 4B 设备；若共用后端部署需明确维护窗口，先准备可逆候选。

API 参考 https://developers.openai.com/api/docs/guides/reasoning?api-mode=chat 与 https://developers.openai.com/api/docs/guides/deployment-checklist：支持档位依模型而定，none 可能 400，不能把不传参数当 Off；部分模型需避免温度/top_p 与非 none 推理参数冲突。先用已获实测的 Low（2.153s vs 7.700s、单样本、relay 未证实参数遵守）作为候选，不保证首帧 5s；只在 API 参数支持与运行时绑定通过时启用。其它档位未验证则禁用，不盲目选择模型供应商。测量沿用官方 SDK/EdgeTTS，禁止重复发出无必要付费请求。

GDGS 9/10 强制：官方 Gitleaks 固定版本及发布文件 SHA256，扫描 Git 历史、tracked 工作树、待发布候选包，输出固定通过/阻断标志，不输出扫描发现内容；严禁添加全局忽略/绕过。仓库规则是否强制要求该检查需单独核对，CI 通过不等于已设置 branch protection。开发和验收进度仍 P0 100/P1 100/P2 0/P3 0，总体50%，直到原正式门禁验收。

## 15. 2026-12-02 用户批准的最小增量发布范围

个人/家庭使用，不扩大工程范围。继续原 8 PR、原权重、GDGS 密钥/隐私红线。保留已上线 Open WebUI 文字、视觉、搜索、原生登录及原语音入口，**不部署完整前端候选包，不重建生产前端，不新增语音后端**。完整前端构建及其独立安全扫描保留为显式手动工作流选项；未通过安全扫描的全量产物仍不得上传、合并为发布物或部署。此前失败记录保留，不视为通过。日常语音增量 CI 仍强制扫描全部 Git 历史、当前源码、每个候选产物及合成密钥阻断测试；保留实际 Chrome、官方协议和认证回归。禁止以范围调整为理由放行任何未通过扫描的包。

- #24（15%）：仅验收已通过安全门禁的语音/推理最小候选；全量前端不属于本次发布范围。保留已有候选脚本但不执行全量发布。全部相关 CI 通过且合并后才计入 65%。
- #25（15%）：一次性核对当前生产源码、实际模型支持档位、共享小智服务影响、现有登录/Caddy 安全边界，采用已有备份/回退工具最小增量发布。实际后端证据及受控发布不可用时保持阻断。默认 Low；Off/Medium/High 仅实际支持时开放。禁止未经授权重启共享后端。
- P3（20%）：保留必要核心功能、真实连续对话、性能及原功能无回归；低概率非安全异常不继续扩展。

完整前端最后一次失败记录：46875965161，7 条候选命中中 5 条位于 Source Map mappings，2 条映射至锁定的 transformers 3.8.1；不据此宣布全量产物通过。当前正式进度仍为 50%，#24/#25 按实际验收计分。

## 16. 2026-12-02 P3：实际故障收口与语音联网搜索

P2 #24/#25 已合并；用户提供生产 MINIMAL_RELEASE_PRODUCTION_INCREMENT_PASS、OTHER_SERVICES_UNCHANGED_PASS。真实 API 单样本首文本 Low 2.642s、Medium 7.071s、High 23.299s；Off 未通过，保持禁用。P0 15/15、P1 35/35、P2 30/30、P3 0/20，当前整体 80%。实际 /webui/ 连续语音通过，后台返回后再次点击开始可恢复。内嵌 iframe 多次出现 Hello 成功但 0 帧/0% 输入，不能宣布统一界面通过；独立页 Low 首帧约 11–15s。语音未联网（Intent 工具关闭）。不再重复已通过的测试。

根据用户要求将 P3 从 2 个 PR 调整为 3 个 PR，项目共 9 个 PR，阶段总权重保持不变：

| PR | 权重 | 交付与依赖 | 验收 |
|---|---:|---|---|
| P3-1（计划 #26） | 7% | 复用现有 Open WebUI 原生 Voice 控件、现有已验证顶层语音页面和统一登录；优先消除 iframe 麦克风故障。一个入口、同一标签页、返回文字模式，不要求手工打开第二个 URL。若真正内嵌仍可安全复用成熟方案则优先；不重写麦克风/Opus，不全量重建前端 | 精确源码/产物检查、受控可回退发布，真实手机连续两轮，后台返回重新开始，文字聊天不变 |
| P3-2（计划 #27） | 7% | P3-1 后接入固定版官方 web_search 插件；核对当前 Open WebUI 搜索源是否与官方支持源相同，优先复用。只启用需要的搜索能力，保留 Low/Medium/High 会话级设置、4B 隔离 | 官方工具实际调用及结果、普通对话不强制搜索、无密钥外泄、既有语音/文字/4B 不回归 |
| P3-3（计划 #28） | 6% | P3-2 后复用已有日志及官方分句/TTS/LLM 能力，定位真实 Low 首帧耗时，不为低概率问题新增模块 | 手机真实语音首段延迟测量，目标 <5s；未达标如实记录并停止无收益变更，用户认可后才能调整验收 |

官方搜索文档固定提交 8f2dda09cf18f1c1ece0f906eee4cc2fabb7fb58 的 docs/web-search-integration.md，插件 plugins_func/functions/web_search.py 支持 metaso/tavily/serply；当前推理候选 hello 仅允许 nointent，开启 function_call 不能直接上线，必须验证会话独立和推理参数传递。既有前端全量构建安全阻断继续保留，禁止为本次 UI 修复放行未扫描产物。仅在核对真实已部署构建并确认最小增量可复现、安全扫描通过时发布。未获新维护授权不重启共用小智服务。保持原统一登录、Cloudflare Access、文字搜索和图片不变。

## 17. P3-1 实机回归失败后的集中纠正

#26 已合并且生产单文件发布通过，但用户在顶层页面也重复报告 Hello 成功、0 帧/0% 输入；另有一次真实 207 帧上行、78 帧错误提示下行、34.3s 首帧。不能将导航改动当作修复麦克风。P3-1 原7%保持未验收；由于 #26 已合并，追加一个纠正 PR（P3 共4 PR，整体10 PR），不增加权重。P3-2 搜索、P3-3 性能仍各7/6%。整体80%。

纠正范围：复用现有浏览器原生 AudioContext/MediaStream/AudioWorklet、原 Opus 与 FIFO；参考 https://developer.mozilla.org/en-US/docs/Web/API/BaseAudioContext/state 和 https://bugs.webkit.org/show_bug.cgi?id=273511。严查 running、音轨状态、首个本地 PCM 帧后才建立 WS；限时恢复一次，仍失败释放资源并仅显示本地状态枚举。禁止重新实现编解码、改变后台停止规则或关闭回声消除。先合成故障测试、现有真实 Chrome CI、安全扫描；生产最小单静态文件替换、原始指纹、可回退；真实 iPhone 验收前不计分。没有生产会话日志，LLM stream exception 的具体原因未知；搜索和延迟任务暂不启动部署。#26 导航保留，不再反复要求用户试旧入口。

## 18. P3-1 running/live 再现：最后一个麦克风纠正 PR

#27 已合并、单文件生产发布通过，但一次 304 帧上行及 486 帧下行、10.9s 首帧成功后又出现 running/live 零帧。正式进度仍 P0 100% / P1 100% / P2 100% / P3 0%，整体80%。不把一次成功或模拟测试当作稳定性通过。

依据 WebKit #263627 的真实报告（running 但 currentTime 不推进）及 Web Audio API 的 currentTime 定义，复用原生 suspend/resume，仅在首帧等待失败且时钟未推进时限时尝试一次；有时钟推进则保留原生 source 重连。失败只显示固定 clock 状态枚举，释放资源，不发送音频。保持原 #27 的帧门禁、Opus、FIFO、后台停止、权限、登录和模型不变。现有生成器和发布器增量复用，回退必须精确恢复 #27 生产文件。模拟时钟停滞/恢复、持续失败及原有正常路径、安全扫描后才可发布。真实 iPhone 验收仍独立；若仍失败停止盲目迭代，保留回退并依据状态证据重审成熟采集路径，不自研替代音频栈。

P3 调整为最多5个 PR：#26、#27、本次纠正（预计#28）共同占7%，搜索（预计#29）7%，延迟（预计#30）6%。整体共11 PR，权重不变；不再扩展 P3 PR 数量。后端及 Cloudflare 不修改。来源：https://bugs.webkit.org/show_bug.cgi?id=263627 、 https://developer.mozilla.org/en-US/docs/Web/API/BaseAudioContext/currentTime 。

## 19. 真实 clock:stalled 复现后的成熟采集组件选型（2026-12-03）

#28 的模拟、扫描和生产发布已通过，但真实用户 running/live/clock:stalled、0 帧，原生 suspend/resume 未使 PCM 恢复。停止在旧采集实现上叠加补丁；用户明确采用成熟组件。正式进度80%。

### 重新冻结路线图（总权重100%）

| 阶段 | PR/交付 | 权重 | 依赖及验收 |
| --- | --- | ---: | --- |
| P0 | 已完成原有审计 PR | 15% | 既有验收不变 |
| P1 | 已完成原有客户端 PR | 35% | 既有验收不变 |
| P2 | 已完成原有接入 PR | 30% | 既有验收不变 |
| P3 | #26/#27/#28 已合并；#29 成熟采集替换，共4 PR | 7% | #29 上游版本及许可证、精确候选、真实 Chrome 假麦克风重复采集、默认和兼容路径、Opus 60ms、两轮回归、隐私/安全、回退均通过；实机稳定性独立验收 |
| P4 | #30 语音联网搜索、#31 响应时延，共2 PR | 13%（7%+6%） | P3 验收后，复用成熟搜索功能；真实搜索及正常语音首段端到端目标5s的可复现测试 |

### #29 选型和约束

- 采用 xiangyuecn/Recorder MIT，固定提交 74180842defbcf1cf3c8bccabceb3cc0faed5b6f，src/recorder-core.js blob 2a5a5bc390e0a30cc08c74a8bf030ecd97f8a865。来源 https://github.com/xiangyuecn/Recorder 。上游默认 MediaRecorder WebM PCM，不支持时 ScriptProcessor（默认 Worklet 关闭；无 ScriptProcessor 才走 Worklet）；自带 SampleData 帧对齐及 pause/resume。iOS 资源生命周期、音频上下文管理在上游有明确实现。复用 upstream 实时 PCM 示例 assets/runtime-codes/teach.realtime.encode_transfer_frame_pcm.js。
- 原生 getUserMedia 保留权限和原 AEC/noiseSuppression/channelCount 约束，使用 Recorder 官方 sourceStream/runningContext API，把采集图及重采样交给上游；Opus、TTS FIFO、会话协议、推理、认证、生产路由不变。只接通已有 frame 回调。禁止使用自研采样或盲目继续修补旧图。必须在启动前证明 PCM 帧与播放时钟推进，关闭后释放录音并确认播放上下文关闭。
- 上游默认 TrafficImgUrl 在实例构造时使用；严格通过官方配置置空并关闭 CLog，禁止第三方统计、录音存储、原始身份和日志。上游原文件按 Git blob 校验；附 MIT 许可证；原样源文件与生成发布候选均严格扫描，禁止绕过。单文件候选可与 #28 原字节对比和回退。
- 先隔离 CI，真实 Chrome 假设备测试不是 iOS 实机验收；目前无法证明 Recorder 消除 WebKit 底层时钟缺陷。生产发布必须等全部门禁通过，若仍故障不再盲目扩 PR；以用户批准的成熟替换为唯一改动。

## 20. P4 原生防自动锁屏（用户批准）

#29 已合并并完成生产发布，用户报告首次真实会话成功（上行197帧、下行291帧、输入峰值22%、TTS首帧3.2秒、恢复监听），多次启停和持续稳定性仍待自然使用证实；严格验收80%，初步87%。3.2秒不是端到端时延。冻结 Recorder 原始代码及采集适配、Opus、FIFO、认证和后台停止策略。

P4 增加 Screen Wake Lock API，优先以独立单文件增量交付；P4 共3 PR。原 P4 13% 拆为防自动锁屏1%、联网搜索7%、响应性能5%，总项目100%。阶段及既有PR保持原有权重：P0 15% / P1 35% / P2 30% / P3 7%（#26-29）/ P4 13%。预计 #30 原生防锁屏（依赖#29发布，自动化及实机），#31 联网搜索（复用成熟后端，独立验证与授权），#32 端到端时延（依赖稳定语音，目标5s）。P3 实机最终验收仍独立，不提前计分。

#30：仅在前台已建立语音会话时 request("screen")，停止/离开/注销/会话异常统一 release；异步迟到的锁不得残留。浏览器不支持/拒绝/低电量释放时正常语音继续，不循环强制获取；页面明确显示常亮状态，手动锁屏仍停语音。无需修改 iOS 系统设置、权限策略、Recorder、认证、后端，不采用静音视频模拟。参考 https://developer.mozilla.org/en-US/docs/Web/API/Screen_Wake_Lock_API 、https://webkit.org/blog/13966/webkit-features-in-safari-16-4/ 。CI：正常授权、拒绝、迟到释放、浏览器主动释放、停止/后台退出；原 Recorder Chrome回归、源码及候选安全扫描、与 #29 生产精确基线匹配、单文件回退。实机验证自动锁屏被抑制且停止后释放；无后台通话承诺。

## 21. P4-2 联网搜索成熟组件选型与边界（2026-12-03）

#30 已生产发布，用户报告 P4_WAKE_LOCK_CANDIDATE_SECURITY_PASS / BACKUP_PASS / ONE_FILE_PRODUCTION_PASS / CONTAINERS_AND_OTHER_VOICE_FILES_UNCHANGED_PASS，REAL_SCREEN_ACCEPTANCE_PENDING。P4 权重不变：#30 防自动锁屏1%、#31 联网搜索7%、#32 端到端时延5%。#29 初步实机验收，严格80%，初步87%。

### 源码核查

- Open WebUI v0.13.5 的 backend/requirements.txt 固定 ddgs==9.14.4；backend/open_webui/retrieval/web/duckduckgo.py 调用 DDGS.text，支持 backend 选择及代理配置。项目 deploy/openwebui/compose.yaml 已配置 duckduckgo 和轻量摘要模式，历史用户验证通过，但运行时实际版本/引擎仍须核实。
- XiaoZhi 8f2dda09cf18f1c1ece0f906eee4cc2fabb7fb58 的 docs/web-search-integration.md / plugins_func/functions/web_search.py 支持 Metaso/Tavily/Serply；需要新搜索 API Key，源码包含查询/结果日志。不得原样启用。
- XiaoZhi 的官方 function_call / UnifiedToolHandler / server_mcp 支持 stdio、SSE、streamable HTTP。其管理器加载全局 data/.mcp_server_settings.json 并枚举工具，日志可包含参数、结果；stdio 默认继承 os.environ。现有 reasoning 扩展仅允许本地 nointent 且短期浏览器认证证明通过；全局启用 function_call 会改变4B和推理行为，不可直接使用。
- DDGS 官方 MCP 支持 text/news 及 extract_content 等，当前主线额外依赖 MCP 2.x，不能无条件升级现有小智 MCP 或放行任意 URL 抓取。现阶段优先复用 Open WebUI 同版成熟 DDGS 核心及小智官方函数调用机制，仅实现接口/数据格式适配。Google 仅作为可选后端，不能保证每次均可用。先对现有版本、依赖、函数调用能力、会话隔离与日志进行验证，再决定是否需要专用私有隔离运行环境；不新增公开端口、不转发用户 Cookie/凭证、不启用 URL 提取或其他工具、不自研搜索引擎。

### #31 验收门禁

1. 固定上游版本与依赖，独立验证搜索及工具调用；搜索错误不得伪装为最新信息。只传必要查询及有限摘要、来源、日期，禁用原始查询/结果/凭证日志。搜索源使用外网公开信息，外部服务仍可看到查询词。
2. 仅经过现有短期浏览器身份认证的语音会话获得搜索工具；4B、文字聊天、Recorder、常亮、既有认证、推理强度不得改变；模型及 API Relay 真实 function call 兼容性须证实。
3. 自动化验收含未认证/4B隔离、非搜索问答、真实搜索、失败与超时、依赖及安全扫描、精确备份回退。生产涉及共享小智服务重启前必须单独获准；不默认启动、不默认调用付费模型。未证明兼容和安全则停止发布。

### #31 真实预检后隔离依赖修正（2026-12-03）

用户报告 LIVE_BASELINE PASS、AI DDGS MISSING、OPENWEBUI DDGS/PUBLIC_SEARCH PASS（5.4秒）、MODEL_TOOL_CHAIN PASS、容器与源码未改变。保持同一个 PR #31，既有 CI 通过不能替代新候选验证。选用小智数据挂载内独立 venv（DDGS==9.14.4，官方 PyPI wheel、pip check；不改主解释器依赖）；固定子进程从 stdin 传查询、最小环境、12秒硬超时；真实搜索通过后才允许改共享服务源码。仅连接/hello/单一工具适配及一个配置开关；其他文件、Recorder、常亮、登录、全局 intent 和其他容器不变。共享 AI 重启会中断现有网页和 4B 会话，必须显式操作授权；回退恢复私有备份。venv 属于依赖隔离，不是安全沙盒；失败时不得绕过门禁，保留不激活的 venv 供排查。

## 22. PR #32 修订：前后台录音稳定性优先（2026-12-04）

生产 #31 已发布；用户报告 iPhone Chrome 切后台访问 ChatGPT 后回前台，Recorder clock:stalled，0 帧；强制退出浏览器曾恢复。P3 严格稳定性验收重开，P4 原 5% 任务拆为 #32 录音生命周期稳定性 2% 与 #33 ASR/LLM/TTS 性能 3%，P4 共4个PR（#30 1%、#31 7%、#32 2%、#33 3%），不增加总权重。P0/P1/P2 已验收80%，P3 7%待稳定性；P4 已发布8%，实机验收未完整。

依赖顺序：#32 先完成，#33 后执行。Recorder 官方固定源码 https://github.com/xiangyuecn/Recorder/tree/74180842defbcf1cf3c8bccabceb3cc0faed5b6f ，WebKit https://bugs.webkit.org/show_bug.cgi?id=263627 。上游说明 iOS 新 context 及原生 open/close 生命周期，历史 tab 音频失效甚至刷新不能恢复。采用原生 open（用户手势）、audioTrackSet、close，取消自建 getUserMedia/sourceStream；保留唯一共享播放 context 的公开 runningContext API（不访问私有 stream._c）；只读 Recorder.Stream 用于既有 track 验证，固定源码校验；不改上游、不后台录音、不无界重试、不自动刷新。浏览器仍可能有系统级阻塞，提示新标签页重新打开而非宣称根治。

#32 验收：固定源码生成、Gitleaks history/source/candidate、真实桌面 Chrome fake mic 两轮 Opus 和 10 次 visibilitychange 模拟回归、停止后 track/context/WS 释放、没有外部请求。独立 iPhone Chrome 实机10次切换前后台后重新开启均成功，不需强制退出；搜索、常亮、登录、TTS不变。仅单文件发布，备份/回退，零容器重启。#33 真实普通问答端到端首段目标<5s，联网另计，先测后优化，不与稳定性混合。CI 资源优先复用现有 Recorder job，沙盒网络不可用时不宣称本地完整测试。

## 23. 语音回答可靠性修复（2026-12-05）

#31 生产回退通过，普通 Low 首文本 4.52s、工具模式超时、独立 TTS 0.78s；回退后仍有卡死，根因未确定。读取超时配置30s，工具关闭，近期日志没有匹配事件。生产已精确匹配 wake-lock；#32 已合并但未部署。生成器与两种候选已由操作者执行 Gitleaks 扫描通过。#33 已被 CI 治理占用，可靠性任务预计 #34（2%），后续性能预计 #35（1%），P4 功能 PR 总数仍为5；P0/P1/P2 历史验收80%，P3/P4 严格验收未完成。复用原生浏览器定时器与 stopVoice，不自动重试或变更共享后端。仅基于 wake-lock 发布单文件；保留 #32 独立验证。验收：安全扫描、两种完整 JS 语法、真实 Chrome 假麦克风/Opus 两轮回归、首音频和中断超时、重复 start 不续期、停止后释放、再次开始正常对话；生产精确基线、备份及回退；独立 iPhone 实机验收。不承诺消除后端根因，性能及语音联网暂缓。
