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
