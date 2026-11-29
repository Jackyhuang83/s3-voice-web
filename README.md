# S3-Voice AI 助手（S3-Voice Web）

**项目定位：浏览器 AI 助手 + 保留的 xiaozhi-server 后端服务。微雪 ESP32-S3 Touch-LCD-4B 硬件项目已经独立迁出，不属于本项目的功能范围、开发计划或验收范围。**

- 网页入口：<https://webvoice.cncloudx.com/>
- 本仓库：`Jackyhuang83/s3-voice-web`
- 4B 固件/代理相关独立仓库：[s3-voice-4b-proxy](https://github.com/Jackyhuang83/s3-voice-4b-proxy)
- 技术原则：按 GDGS 先规划、优先使用官方成熟组件、只做必要配置/适配、可回退；不要因为网页功能而修改 4B 设备或既有语音后端。

## 1. 两个项目的明确边界

| 事项 | S3-Voice AI 助手（本项目） | 独立的 S3-Voice 4B 项目 |
| --- | --- | --- |
| 使用终端 | iPhone、iPad、Mac 等浏览器 | 微雪 ESP32-S3 Touch-LCD-4B 实体设备 |
| 主要产品 | Open WebUI 网页助手 | 4B 桌面、固件、板级功能与设备语音 |
| 核心任务 | 文字聊天、图片分析、联网搜索、网页语音、用户账户 | 固件与原厂桌面、设备功能、板级测试、OTA/设备端协议与稳定性 |
| 后端归属 | **保留现有 xiaozhi-server 后端服务**，与网页服务隔离运行 | 需要设备实机工作的事项，由独立 4B 项目规划和验收 |
| 代码与交付 | 本仓库只维护浏览器相关的官方 Open WebUI 部署配置、CI、文档和必要的网页接入配置 | 4B 项目独立仓库、分支、PR、测试与回退 |
| 验收结果 | 只统计网页能力及本项目保留服务的运维状态 | **不纳入本项目进度** |

**边界规则：** 本项目不开发、不刷写、不验证 4B 固件，不更改 4B 原厂桌面、NVS、Device-ID/Client-ID、设备 OTA 或板级驱动。即使 VPS 上仍运行 xiaozhi-server，也**不代表 4B 项目仍在这里**。涉及 4B 设备的需求、故障和进度，一律转入独立项目处理。

## 2. 实际运行架构

```text
iPhone / iPad / Mac（浏览器）
    │ HTTPS
    ▼
Cloudflare Access（原邮箱验证；复用现有 Tunnel）
    │
    ▼
现有 Caddy Gateway（域名 / 路由）
    │
    ├── /           → 官方 Open WebUI v0.13.5
    │                   ├── 独立登录、会话和用户数据
    │                   ├── 文字/图片 → OpenAI-compatible 模型 API
    │                   ├── Web Search → 官方 DuckDuckGo/DDGS（待端到端验收）
    │                   └── 浏览器音频 → Open WebUI 自身 STT / TTS
    │                                         （待 Safari 端到端验收）
    │
    └── /webui/     → 旧网页入口，仅作回退，暂不删除

同一 VPS 上独立保留的服务：
    xiaozhi-server v0.9.8 + 既有相关后端/网关
    （不属于浏览器 → Open WebUI → 模型 API 的默认调用路径）
    （不在本项目开展 4B 固件/OTA/实机开发）
```

**关键澄清：** Open WebUI **不是** xiaozhi-server 的前端；目前二者是并行的独立服务。网页文字/图片/搜索/语音不必经过 xiaozhi-server。保留 xiaozhi-server 是维护既有后端服务的部署与数据，不表示要在本项目继续开展微雪 4B 设备研发。若以后希望把二者集成，必须另立需求和 PR，先证明成熟组件可复用，不能默认已经集成。

## 3. 组件与数据的归属

| 组件 | 本项目中的作用 | 原则 |
| --- | --- | --- |
| [Open WebUI](https://github.com/open-webui/open-webui) | 官方网页 AI 助手；当前部署镜像为 `ghcr.io/open-webui/open-webui:v0.13.5` | 官方能力优先，不自研新聊天/识图/搜索/浏览器音频框架 |
| OpenAI-compatible API | 为网页端提供模型推理，供应商可替换 | API 连接独立于小智后端；不在 README 写入私有凭据 |
| DuckDuckGo / DDGS | Open WebUI 配置的联网搜索引擎 | 搜索后端可用 ≠ 聊天模型已正确执行联网工具 |
| Open WebUI STT / TTS | 浏览器语音识别和播报 | 与 xiaozhi-server 的 ASR/TTS、WSS 设备链路**分开** |
| xiaozhi-server v0.9.8 | 现有 VPS **独立保留的后端服务** | 保留稳定实例；不强行转为 Open WebUI 的代理或语音引擎 |
| Cloudflare Access / Tunnel、Caddy | 现有 HTTPS 入口与访问控制 | 沿用当前配置；不因为文档或网页功能而重建入口 |
| 旧 `/webui/` | 临时回退入口 | 新版验收前不删除旧界面、旧数据及回退备份 |

**源码与运行时的区别：** 本仓库现有的网页配置位于 `deploy/openwebui/`；**xiaozhi-server 是 VPS 上继续保留的独立运行服务，并非本仓库中的 Open WebUI 依赖项**。此前 A03/A04 部署脚本的历史源码仍可在旧仓库 `s3-voice-4b-proxy` 的 `tools/ai/`、`deploy/ai/` 查到；这属于待另案整理的**历史源码存放位置**，不应被解释为两个项目要合并，更不能未经规划移动生产数据或停止既有服务。本次只修订 README，不搬迁后端代码。

## 4. 当前实际验收状态（2026-11-29）

| 功能 | 证据与结论 |
| --- | --- |
| 新域名首页、Cloudflare Access、Open WebUI 登录 | **生产接入已通过**；原域名 `/` 已指向新版，原 `/webui/` 保留 |
| 网页文字聊天、模型回复 | **真实浏览器验证通过** |
| 图片上传与 AI 图片分析 | **真实浏览器验证通过** |
| DuckDuckGo 搜索引擎 | 后端搜索测试通过；**聊天中最新新闻和来源链接尚未通过**，不得宣布联网能力完成 |
| iPhone Safari 连续语音聊天 | 可以进入语音界面；讲话后三个黑点持续跳动；**语音识别/播报链路尚未通过** |
| xiaozhi-server 后端 | **保留既有服务**，本轮未变更；不以 4B 设备实机结果为本项目验收 |
| 4B 固件/硬件 | **不属于本项目**；请在独立 4B 项目跟踪 |

不要把 CI 通过、后端 HTTP 200 或搜索引擎返回条目等同于 iPhone Safari 真实功能验收。网页问题只在 Open WebUI 一侧定位；4B 故障只在独立 4B 项目定位。

## 5. 开发、发布与回退

- 正式仓库路径：`deploy/openwebui/`。**复用官方 Open WebUI 和现有基础设施**，不开发重复的网页聊天或音频协议。
- [GDGS 迁移路线图](docs/GDGS-MIGRATION-PLAN.md)：P0、P1、P2 已完成；P3 保留实际浏览器验收要求。README 边界澄清不计入功能验收百分比。
- [P3-2 部署与真实验收证据](docs/P3-2-LIVE-ACCEPTANCE.md)，功能验收 PR [#18](https://github.com/Jackyhuang83/s3-voice-web/pull/18) 仍独立跟踪；不得因为 README 合并而自动合并该 PR。
- 旧界面和生产回退快照暂时保留；不修改 VPS 正式容器、Cloudflare 入口、xiaozhi-server 配置或设备身份信息。
- 秘钥、Access 配置、管理员密码、模型 Key、设备标识与生产 Caddyfile 不入 GitHub。

**文档更新不等于部署更新。** 本 README 只定义项目归属与现状，不触发任何运行中的服务变更。
