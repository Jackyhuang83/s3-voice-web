# P2-1 — 小智官方身份校验与现有网关复用：安全门禁审计

**状态（2026-11-30）：OFFLINE SOURCE VERIFIED / PRODUCTION ACCESS BLOCKED。**

这是 S3-Voice **网页连续语音**专项，前置 P0、P1 合并（50/100）。本阶段不重新开发登录或身份系统，也不重新实现服务器级 WebSocket、VAD/ASR/LLM/TTS。当前 Open WebUI 文字、图片、联网搜索及**左侧已验收语音转文字**一律冻结。Chrome 主用、Safari 备用。此审计**不是生产环境安全认证**。

## 一、官方固定 v0.9.8 真实实现，不能凭 OTA 200 判断身份安全

本 PR 的隔离脚本 `verify-official-ws-auth.sh` 从官方 GitHub 固定 tag 拉取原始文件，以精确 Git blob SHA-1 校验后，运行**官方未经修改**的 `AuthManager` 与 `WebSocketServer._handle_auth` 函数。所有身份、密钥、令牌均是合成数据，只打印 PASS/风险类型，不打印任何凭证。

| 模块 | 确认源码与行为 | 处理决定 |
|---|---|---|
| [core/auth.py](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/xiaozhi-server/core/auth.py) | token = HMAC-SHA256(client_id,device_id,timestamp)，verify 确认签名和有效期 | **复用官方认证，不自研 JWT/HMAC**。模拟验证错误设备、错误 Client-ID、篡改和过期 |
| [core/websocket_server.py](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/xiaozhi-server/core/websocket_server.py) | 仅 `auth.enabled=true` 时校验；`allowed_devices` 命中直接免 token；认证在 WebSocket 建立**之后**运行 | 禁止将新网页设备加入免校验白名单；**不能把上游 WS 断开当成边缘 HTTP 403** |
| [core/api/ota_handler.py](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/xiaozhi-server/core/api/ota_handler.py) | OTA POST 请求包含 device/client 后即可能生成 token；没有对设备身份的独立白名单拒绝，正常或异常返回可能均为 HTTP 200 | **OTA 200 非认证证据**；以前 A04 错误身份仍 200 不应靠重写 OTA 来修正本项目 |
| [config.yaml](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/xiaozhi-server/config.yaml) | 示例 `server.auth.enabled=false` 并设有白名单样例 | **实际生产状态未知**，不得从样例推断生产；不得为网页语音擅自更改 A03/4B 的认证开关 |
| [core/connection.py](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/v0.9.8/main/xiaozhi-server/core/connection.py) | `handle_connection` 日志存在记录整个请求 Headers 的代码（可能包含 Authorization） | **潜在凭证日志风险**；不能通过生产脚本输出该日志原文；上线前需确认有效脱敏/访问控制 |

身份作用域是三层：**Cloudflare Access（边缘入口）→ 现有登录会话与 Origin（网页浏览器）→ 网关注入绑定的服务器端 XiaoZhi Device/Client/Token（上游 WS）**。官方 HMAC 仅绑定 **Device-ID + Client-ID + timestamp**，**不绑定浏览器登录会话**；“跨浏览器会话不可复用”只能通过前置现有会话认证和会话隔离证明，不能凭 HMAC 单测宣布 PASS。

## 二、曾经跑通的认证方案，不是可直接上线的当前配置

旧 Git 固定历史 [webui_auth.py](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai/webui_auth.py) 的 `ws_auth()` 验证：
- `X-S3-Gateway-Secret`（私有反向代理密钥）；
- Origin 必须为可信 HTTPS 网站，且 Cookie 对应活动会话；
- 转发原请求必须为 `GET /webui/ws`；
- 只有通过才经**内部** `/xiaozhi/ota/` 得到 token，再以认证响应头返回 Caddy。

旧 [Caddyfile.fragment](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/deploy/ai/webui/Caddyfile.fragment) 明确先删除浏览器自带 `Authorization/Device-Id/Client-Id/X-S3-*`，再使用 `forward_auth` 的 `copy_headers`，最后经私有反向代理到 `s3-voice-ai-server:8000/xiaozhi/v1/`。这是**历史架构**，不是当前部署证明。

**直接复用存在路径不匹配：** 新客户端请求 `/voice/ws`；旧 `ws_auth` 只允许 `/webui/ws`。不能只复制旧 Caddy 片段、不能把 `/voice/ws` 交给一个只验证 `/webui/ws` 的接口，更不能把原 4B 的 WebSocket 路由重定向到新页面。

**当前仓库不包含真实运行中的生产 Caddyfile、Auth 服务实现版本、Cloudflare Access 规则或 XiaoZhi Server 启动配置/密钥**。这四项都不能从 GitHub CI、HTTP 200 或前几日的旧测试推定当前已通过。

## 三、官方 Caddy/Cloudflare 成熟方案与近期安全注意事项

- [Caddy forward_auth](https://caddyserver.com/docs/caddyfile/directives/forward_auth) 在网关认证服务返回非 2xx 时阻止后续代理，并可通过 `copy_headers` 注入上游受控身份。**所有浏览器自带可信身份头必须先无条件删去**。
- CVE-2026-30851/GHSA-7r4p-vjf4-gxv4：Caddy **2.10.x～2.11.1** 的 `forward_auth copy_headers` 可能保留原始伪造身份头；修复在 **2.11.2**。另有 Caddy 2.11.4 修复的 FastCGI 名称规范化问题。无法核实实际 VPS Caddy 版本前不得宣布安全。参考 [官方 advisory](https://github.com/caddyserver/caddy/security/advisories/GHSA-7r4p-vjf4-gxv4)。
- 2026-11 另有 WebSocket 101 响应 hop-by-hop 头泄漏问题，修复在 **2.11.5**；参考 [官方 advisory](https://github.com/caddyserver/caddy/security/advisories/GHSA-8qx7-j2v2-x6q5)。**不意味着盲目升级当前生产**；只表示应在独立候选环境选经过官方修复的版本并核对所有最新安全公告。
- [Cloudflare WebSocket](https://developers.cloudflare.com/network/websockets/) 只将初始 Upgrade 当作 HTTP 请求；因此必须**在 101 前**执行访问控制，不能只靠已经升级后的设备拒绝。Cloudflare Access 应保护整条候选语音页面与 WS 路径。原站已能访问 ≠ 新路径已受保护。
- 所有只读报告必须只显示布尔结果、版本/匿名计数与 PASS/BLOCKED，不得输出 Cookie、Authorization、Cloudflare JWT、X-S3-WS-Authorization、Device-ID/Client-ID、OTA 正文、请求头、音频或通话文本。

## 四、自动化验证与不可越过的生产门禁

| 验收项 | GitHub/模拟可证 | 真 VPS 前置门禁 |
|---|---|---|
| 官方 HMAC 错设备/错 client/篡改/过期被拒 | 固定源码真实执行：可证 | 不改变 4B 现有身份；不得把 Web 设备加入白名单 |
| `_handle_auth` 拒缺 token/错 token | 以官方原始方法模拟：可证 | 需确认 A03 **实际** auth 状态；如已关闭，必须找到经证实的边缘授权方案 |
| HTTP Upgrade 无 Cookie / 无 Access / 错 Origin → 403 | **GitHub 无生产凭据，不可证** | 在**隔离候选**经真实 HTTP 101/403 测试，未授权绝不能 101 |
| 浏览器请求伪造 Device/Client/Authorization | P0 的风险与旧安全片段源码可证 | 候选 Caddy 真正剔除并由可信 Auth 独占注入 |
| 跨网页登录会话复用连接 | HMAC **不提供浏览器会话绑定** | 前置授权需精确绑定有效浏览器会话；注销和过期后新 WS 升级拒绝 |
| 保护 Open WebUI 左侧 STT/文字/图片/DDGS/Cloudflare | 代码变更仅新增本专项安全测试和 CI | P2-2 独立上线前后回归，无在用路由与容器变化 |
| 4B 固件 / A03/A04 生产安全 | 仓库无生产代码更改：可证 | 不能自动更改实际全局 XiaoZhi 认证开关/设备白名单/OTA |

**Fail-closed 结论：** P2-1 目前**只可完成源码和模拟层测试**；当生产 A03 鉴权开关、可用于 `/voice/ws` 的已有受保护认证接口、Caddy 版本与原站路由未经只读核实，且真实隔离 101/403 测试尚未完成时，**P2-1 阶段仍为 BLOCKED，不得领取 15% 进度、不得合并并宣布上线**。

## 五、只读生产核查工具（已准备，**未在 VPS 上执行**）

本专项已有 [read-only-runtime-auth-inventory.sh](read-only-runtime-auth-inventory.sh)：优先读取现有 Docker 实例的只读状态，检测 **Caddy 版本是否满足已知 WebSocket 安全修复基线**、xiaozhi-server 实际 `server.auth.enabled` 和白名单是否非空，以及 Web/Auth/Edge 容器是否存在。所有输出仅为规范化版本、状态布尔值和 UNKNOWN/UNVERIFIED；不打印容器环境、请求头、授权 Cookie、MAC、UUID、OTA 原文或服务端配置。它**不会重启容器、写配置、POST OTA、发起 WS 握手或连接外网**。GitHub 托管 Runner 仅做语法和脱敏格式检查，不等于生产检查。

真实 VPS 核查时应采用 **固定提交 SHA 的 GitHub Raw 链接 + git hash-object 验证**一次运行，禁止取浮动主分支后直接执行。未实际运行前，所有对应生产验收结论仍为 UNVERIFIED；即使跑完该脚本，HTTP 101/403 的真实登录/跨会话检查仍要在 P2-2 的隔离候选环境完成。

## 六、后续最小行动（不让用户反复测试）

优先由具备授权的自动化/只读连接方式一次性收集四类**不含密钥**的信息：
1. 当前 **Caddy 真实版本**以及受保护前置 `forward_auth` 路由是否存在、网关是否剔除身份头（只输出 PASS/BLOCKED，不输出配置正文）。
2. 当前 xiaozhi-server `auth.enabled` 状态、是否存在针对 Web 设备的免校验白名单（不打印 MAC 或 UUID）；旧 OTA 200 仅背景信息。
3. 当前在线的 Auth 服务能否复用正式网站的登录状态、能否验证 `/voice/ws` 的 Origin/会话，拒绝匿名和会话失效（只读元数据）。
4. 独立候选前由真实 Caddy + 已验证 Auth 的 **HTTP Upgrade 101/403 负向模拟**通过；还需要确认与 4B 身份和既有生产路由隔离。

任何一项不具备成熟复用方案：保持 P2-1 **BLOCKED**，说明具体缺口，未经用户授权不得额外自研新鉴权服务。


## 七、2026-11-30 实际只读盘点结果（与源码/CI 验收分开）

已收到操作方在 **真实 VPS** 执行本仓库只读盘点脚本后提供的规范化输出；这不是 GitHub Runner 执行生产验证，也没有获得实时 VPS 远程会话。仅记录已经脱敏的状态，不收集 Docker 环境、配置原文、Cookie、Token、设备身份、请求头或音频。

| 只读检查项 | 实际返回 | 能够得出的结论 |
|---|---|---|
| Docker | `AVAILABLE` | Docker 可用 |
| XiaoZhi 后端 | `PRESENT` | 服务实例存在，**不等于语音正常回环** |
| Web Auth / Voice Edge | 均 `PRESENT` | 组件存在，**不等于 /voice/ws 已完成链路认证** |
| Caddy 候选实例最低版本 | `2.11.7` | 高于已确认修复版本 2.11.2 / 2.11.5；未检查路由、Host 配置、最新公告或实际代理链 |
| XiaoZhi `server.auth.enabled` | `FALSE` | **实际关闭 XiaoZhi 官方鉴权**；不能把原版 HMAC 测试结果作为新网页实时访问授权 |
| XiaoZhi `allowed_devices` | `NONEMPTY=TRUE` | 非空免认证设备列表存在；**未检查设备值，不得以此准许新的网页身份** |
| XiaoZhi config | `VISIBLE` | 只读脚本在运行容器发现含 auth 配置的 YAML |
| 新 /voice/ws 登录校验 | `UNVERIFIED` | 不能放通新路由、不能宣称 WebSocket 101 安全 |
| 跨会话负向 HTTP 403 | `UNVERIFIED` | 没有实际候选 HTTP Upgrade 403 证据 |
| 现有 Open WebUI 容器/功能无变化 | `NOT_CHECKED` | 尚无上线前/后基线比对，不能宣称不回归 |
| 盘点脚本 | `READ_ONLY_COMPLETE` | 只读采集流程结束；不等于 P2-1 验收完成 |

**判定：P2-1 仍为 BLOCKED、PR #24 保持 Draft、未合并，专项计分仍为 50/100。**

**优先复用路径：** 固定历史源码已证明现有 `webui_auth.py` 的 `/internal/ws-auth` 会在发放上游 OTA token 前验证受控网关密钥、合法 Origin、活动登录 Cookie、原始请求 GET 和 **精确** `/webui/ws`；历史 Caddy `forward_auth` 删除浏览器伪造身份头，再注入可信内部头。新客户端声明的 `/voice/ws` **不匹配这个精确路径**。必须先只读确认**当前实际运行的 Auth/Caddy 代码与有效路由**，再选成熟的授权重用方式（例如经过原有 Auth 精确路径约束验证的受控专用别名，或仅含必要路径映射的隔离适配）；**不自研新认证协议/WS 服务器、不复用 4B 白名单、不修改 XiaoZhi 全局开关**。

下一实际门禁（最好在一份隔离候选自动化中集中完成，避免反复用户测试）：（1）对新 WS 的匿名、无会话、错误 Origin、伪造身份头与过期会话，**101 之前**拒绝；（2）有效独立 Web 会话、正确 Origin 可得到真实 101 与 XiaoZhi hello；（3）会话注销后**新建**连接被拒、已建立连接的中止策略明确；（4）候选与正式 Open WebUI 路由、容器、数据库及旧 4B 设备身份隔离。有登录 Cookie 的不同浏览器会话不能从 XiaoZhi HMAC 单测推导为彼此隔离。

**生产状态：无任何新增配置、部署、重启或公网开放。** P2-2 和 P3 不可提前计分。


## 八、隔离 Caddy 前置 101/403 自动化证据（不等于生产验收）

2026-11-30 已在同一个 Draft PR #24 内完成**不触及 VPS** 的独立候选，用于证实成熟组件之间确实只需要路由/格式适配：

- Caddy 官方镜像 **2.11.7-alpine**（CLI 校验、非 root、只读容器、GitHub Runner 高端口/回环）、官方 `forward_auth`、`reverse_proxy rewrite` 与受控请求头过滤；相关配置仅在 `isolated-voice-ws.Caddyfile` 模板中，包含纯测试占位符，**不可原样部署**。
- 没有修改或重新实现 `webui_auth.py`：使用 Git blob 固定的原版 AuthHandler / State，模拟有效登录 Cookie + Origin + 内部 OTA Stub；新外部精确匹配 `/voice/ws`，先暂改为旧 Auth 严格接受的 `/webui/ws`，鉴权成功再通过 **reverse_proxy 自身的 rewrite** 独立向模拟上游发送 `/xiaozhi/v1/`。不更改小智服务端逻辑。
- 运行时真实 Caddy 安全负向：匿名、错误 Cookie、错误 Origin、缺 Origin、POST、`/webui/ws` 旧路径和 `/voice/ws/` 错路径统一在 WebSocket **101 前得到 HTTP 403**，并检查无 OTA 调用、无 WS 连接。
- 合法伪造头注入测试：即使浏览器提交恶意 `Authorization`、`Device-Id`、`Client-Id`、`X-S3-WS-*`、`X-Forwarded-Uri` 等，进入模拟上游的身份也只能来自原版 Auth 的服务器端响应；敏感前置头与 Cookie、Origin 不传到模拟 WS 上游。
- 合法活动会话可收到真实 **HTTP 101** 和通过 Caddy 隧道返回的**合成** XiaoZhi `hello` 帧；两个有效会话分别可以连接，各自注销后新建请求遭到 403。上游是标准库编写的**仅 CI 使用的合成握手端点**，并非另一套可部署 WS/语音服务器。
- 保留独立原版 XiaoZhi 官方 HMAC 和既有浏览器 PCM/Opus 回归。CI 仅使用假 Device/Client/Token/会话，绝不传输设备真实身份或用户语音。

**仍未满足 P2-1 的生产门禁：** 当前实际部署的 Caddy 配置/运行 Auth 字节与历史固定源码是否一致、Cloudflare Access 是否覆盖**新增兄弟路径** `/voice/ws`（只保护 `/webui/*` 并不能自动证明保护 `/voice/*`）、真实登录 Cookie 和登出时的实际 403、生产真实 XiaoZhi 101/hello、旧 Open WebUI 现有功能不受影响。这些必须在**隔离候选**验收，不能由 GitHub 模拟代替。

**重要边界：** 现有原版 Auth 只有 bearer Cookie 会话校验；被复制的**仍有效** Cookie 可在同 Origin 客户端重放，不能据此宣称浏览器会话与设备密码学绑定。当前测试只证明不存在的/已注销的 Cookie 被拒绝，真正多用户或跨会话隔离能力仍待受控设计与验收；不以“使用 HMAC”掩盖此事实。

**当前结论仍是 PRODUCTION ACCESS BLOCKED；Draft PR #24 不合并，P2-1 不加分，专项仍为 50/100。**


## 九、生产登录兼容性与 Cloudflare Access 保护范围（新发现）

本轮继续遵守 P2-1 阶段**已声明的源码/CI 与生产验收分离**，不增加 PR、服务器、鉴权代码或生产路由。前一轮隔离 Caddy `101/403` CI 虽然全绿，以下关键链路仍不能推定生产可用。

### A. 当前 Open WebUI 的用户会话不等于历史 WebUI Auth Cookie

- 固定源码 [`webui_auth.py`](https://github.com/Jackyhuang83/s3-voice-4b-proxy/blob/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai/webui_auth.py) 严格检查独立 `__Host-s3voice` Cookie 和内部状态表；它的原版 `ws_auth` 不会识别 Open WebUI 自己的 Session Token。
- 官方 [Open WebUI HTTPS/Reverse Proxy](https://docs.openwebui.com/reference/https/) 描述 Open WebUI 使用 `token`、`owui-session` 等自身 Cookie；[官方 API/Socket 文档](https://docs.openwebui.com/reference/api-flow/) 明确其 WebSocket 接入基于自己的登录 JWT。
- 因此独立隔离 CI 的**模拟旧 Auth Cookie**合法 101，不证明当前 Open WebUI 已登录浏览器可以连接新语音页面。新会话不应偷取 Open WebUI Token、在页面 URL/localStorage 中传递它，也不能直接把现有官方 Open WebUI 路由交给旧 Auth 解释。
- **必须在生产只读核查** `s3-voice-webui-auth` 的实际运行源码字节与当前 Open WebUI 登录关系，方能确认是否存在成熟可复用的已登录通路。若没有，需继续寻找官方成熟的 SSO/Access 策略实现；未经批准禁止为了“路径适配”另写认证/身份同步服务。

### B. Cloudflare Access 保护范围必须独立核对

官方 [Application paths](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/app-paths/) 明确：保护整个 hostname 与只保护某一子路径不同；在更具体路径存在独立策略时，其优先级可能覆盖父路径规则。因此 `/webui/*` 的既有保护**不能推导出** `/voice/`、`/voice/ws` 受保护。

官方 [Tunnel origin parameters — Access](https://developers.cloudflare.com/tunnel/reference/origin-parameters/) 支持 `originRequest.access.required: true` 搭配 `teamName` 和 `audTag`，由 `cloudflared` 在转给源站之前验证 Access JWT。这是**成熟可复用的额外防线候选**，不是本 PR 已启用的选项。只有了解当前 Tunnel 是远程还是本地管理、当前 Access Application 的精确路径及 audience、Cloudflare 转发路由和现有保护后，才可能在隔离候选中评估；不能直接将此参数套到在用 4B/Open WebUI Tunnel 上。

### C. 新增一次性只读生产盘点（不替代前端/Access 管理验证）

- [`read-only-deployed-voice-gates.sh`](read-only-deployed-voice-gates.sh) 仅运行本机 `docker info/ps/inspect`、容器内**只读**代码文件 Git blob 指纹比对和 `caddy adapt` 候选文件解析，结果只有 **PRESENT/NOT_FOUND/UNVERIFIED/PINNED_SOURCE_MATCH** 等脱敏字段。
- 脚本**不读取/打印**容器环境变量、会话 Cookie、账号、Device/Client-ID、令牌、配置文件全文或日志；不发网络请求、不触发 OTA、不进行 WS 握手、不启动/重启容器。
- 指纹一致**只说明容器文件匹配旧源码，不能证明当前进程确实加载它**；`caddy adapt` 只说明适配器能解析文件，**不能证明它就是当前 active config**。未知路径时不得给 PASS。
- 实际 Cloudflare Access 配置可能只存在远端 Zero Trust Dashboard，VPS 本地无法凭匿名 HTTP 状态证明保护范围。该检查维持 `UNVERIFIED` 并要求单次针对性核实。
- Open WebUI 容器只能记录**不可逆哈希指纹**作为之后 P2-2 上线前/后的比对基准；文字、图片、Whisper、DDGS 真正功能回归仍须独立验收。

**生产门禁仍 BLOCKED：** Auth 与 Open WebUI 共享登录未证实、实际 Caddy/Cloudflare 路由未证实、真实跨会话 403/合法 WSS 101 未证实、Open WebUI 功能不回归未证实。不得合并 PR #24 或领取 P2-1 的 15%，专项仍 50/100。


## 十、2026-11-30 首次真实部署结果及漏检纠正

用户执行了先前的一次性只读 `read-only-deployed-voice-gates.sh`，得到以下**真实运行环境的观察值**（所有敏感值均未提供）：

- Docker、`s3-voice-webui-auth`、Caddy 边缘候选容器与 Open WebUI 均在运行。
- 采集到 Open WebUI 容器不可逆基线指纹，可在后续 P2-2 对比；出于公开仓库最小暴露原则，此文档不保存该指纹原值。
- 旧 `/webui/ws` 与认证标记出现在候选 Caddyfile 适配后的结构中；新的精确 `/voice/ws` 路由未出现。**未上线新 WebSocket 路径。**
- 旧 Auth 文件指纹为 `NOT_FOUND`；**该结果不具有否定意义：确认历史官方部署示例 `deploy/ai/webui/docker-compose.production.example.yml` 的认证容器工作目录为 `/project`、只读挂载 `/opt/s3-voice-webui/src:/project:ro`，入口脚本是 `/project/tools/ai/webui_auth.py`。原检查只搜索 `/app`、`/opt`、`/srv`、`/usr/src`、`/home`，确实漏掉 `/project`。** 该事实仅证明扫描范围错误，不能证明当前生产容器使用完全相同的部署目录和源码。
- 生效的 Caddy JSON、Open WebUI 与旧 Auth 会话互通、Cloudflare Access 保护范围、生产合法 101 / 非法 403、Open WebUI 功能不回归全部未证实。

在同一个 PR #24 中更正扫描缺陷，不扩大自研范围：
1. 定点检查 `/project/tools/ai/webui_auth.py`、`webui_text.py` 的 Git blob 固定字节指纹，并分别输出 `PROJECT_SOURCE` 和综合 `FILE_FINGERPRINT` 的安全枚举结果；找不到仍返回 NOT_FOUND/UNVERIFIED。
2. 只读 `docker inspect` 检查真实 Auth 声明入口是否为历史脚本、`/project` 是否只读挂载；绝不展示 Docker 环境变量/挂载源宿主机路径/启动命令原文。
3. 据 [Caddy 官方管理 API](https://caddyserver.com/docs/api) 文档，**只有管理 API 已启用时**，从 Caddy 自身容器中向回环 `127.0.0.1:2019` 发起一条只读 `GET /config/`，直接核对活动配置路径。仅输出路径是否存在，不打印 JSON、Token、路由域名；禁用代理环境。未开启的服务则返回 UNVERIFIED，**禁止为了核查而开启或修改它**。
4. 额外对包含的主 Python 与嵌入式扫描 Python 做 CI 静态编译核验，保持原有 Caddy 实例 101/403 和 Chrome 模拟对话回归。

**仍然 PRODUCTION ACCESS BLOCKED：** 新路径不存在，且实际身份与 Cloudflare 保护/实机 WSS 未验收。不得部署、重新启动现有 Auth/Caddy/Cloudflare/Open WebUI/4B、合并 PR #24 或给 P2-1 加权完成分数。专项继续 50/100。


## 十一、生产 Auth 真实源码与 Caddy 活动配置第二轮盘点

用户第二轮只读检查输出：`LEGACY_AUTH_CONTAINER=PRESENT`、`AUTH_DECLARED_ENTRYPOINT=LEGACY_WEBUI_AUTH`、`AUTH_PROJECT_MOUNT=READ_ONLY`；`LEGACY_AUTH_PROJECT_SOURCE=DIFFERENT_OR_PARTIAL`、`LEGACY_AUTH_FILE_FINGERPRINT=DIFFERENT_OR_PARTIAL`。因此**确认历史入口声明和只读挂载**，但**不能确定是哪份文件变化，也不能断言当前有效认证逻辑等于固定历史版本**。绝不能用固定历史 Auth 取代或重启当前正在运行的服务。

候选 `caddy adapt` 依然发现旧精确 `/webui/ws`、未发现新精确 `/voice/ws`。`ACTIVE_CADDY_CONFIG=READABLE_PARTIAL` 而 `ACTIVE_CADDY_VOICE_WS_EXACT=UNVERIFIED`：仅一部分可能运行的 Caddy 实例的内存配置可读取，**既不能宣称全部不存在新路径，也不能证明已有网关已接入**。

Open WebUI 不可逆基线指纹再次一致（仅保存在私有用户反馈，不复制到公开 GitHub 文档），但这只支持 Docker 对象身份未变，**不代表文字、图片、搜索、麦克风功能实测通过**。

新增精细化只读状态字段：`AUTH_MAIN_FILE`、`AUTH_HELPER_FILE` 分别报告 PINNED_MATCH、DIFFERENT、NOT_FOUND、UNREADABLE、OVERSIZE 等枚举，避免把辅助模块变更误判为认证模块变更。另有 `AUTH_STATIC_MARKERS` 使用 Python AST 仅确认旧 Auth 接口、Cookie、网关密钥和请求头等**字面标记同时存在**；即使 COMPLETE 也只是静态结构提示，不能证明运行时按期望授权、隔离浏览器会话或防重放。整个脚本不披露实际源码、Token、Cookie、身份和环境变量。

**依赖次序不变：** 先在 GitHub 上把诊断 CI 跑通；实际认证行为若偏离历史版本，继续调查成熟现成实现，不自研补丁；正式接入前必须独立证实 Cloudflare Access 对语音路径的策略覆盖和原 WebUI 基线不被破坏。PR #24 仍 Draft、P2-1 未通过、专项 50/100。


## 十二、2026-11-30 认证源码语义差异的只读分类器

本轮新的用户实机盘点进一步确定 `AUTH_MAIN_FILE=DIFFERENT`、`AUTH_HELPER_FILE=DIFFERENT`、`AUTH_STATIC_MARKERS=COMPLETE`，意味着运行容器挂载的两个 Python 源码文件均存在真实字节差异，但旧接口的 AST 字面标记仍然存在。**绝不把“接口名还在”理解为认证语义相同。**

通过 GitHub 仓库核对：2026-11-28/29 的多条历史 UI-v2/v3、webchat 搜索/图片分支仍保存 Git blob `6fbe982409e3cf1fefc4221304817d8ae7f7762b` 这一参考主文件；生产运行挂载的具体来源/修改内容无法从公共仓库推断，所以不能认定它一定属于哪个版本或认定它有漏洞。

已新增仅供安全审计的 `compare-live-auth-ast.py` 与 `compare-live-auth-ast.sh`，不启动第二套 Auth 服务、不暴露生产源码、不让生产容器访问公网：

- 从固定 GitHub 提交 `fba9f4a77a665842baade41f4c27637223e659ea` 下载**公开历史代码**到 VPS 的短期临时目录，逐字节验证两份源文件 Git blob 指纹；如失败立即终止。
- 只在 VPS 本地使用 `docker exec s3-voice-webui-auth cat /project/tools/ai/... ` 对运行容器挂载的文件进行只读读取，字节内容只进入本机 Python 进程内存；不提交到 GitHub、不打印原文、不打印 Docker 环境或密钥、不修改容器内/持久化文件。
- 使用 Python 标准库 `ast` 结构比较完整的原版 `Config`、`State` 和 `AuthHandler` 关键方法以及会话常量：WS 授权、Origin、Cookie、OTA 令牌桥接；Owner 登录/注销；GET 路由/响应；模块顶层表达式、函数集合、辅助模块 AST。
- 仅输出各类 `MATCH / DIFFERENT / MISSING / UNVERIFIED`；任何关键差异都输出 `VOICE_AUTH_AST_REUSE_DECISION=BLOCKED`，不能将受控 CI 中的历史版模拟成功迁移成生产验收。
- CI 使用两类假样本反向验收：修改 `origin_ok()` 的逻辑会触发 `WS_GATE=DIFFERENT` 与 `BLOCKED`；仅修改 `webui_text.py` 会触发 `HELPER=DIFFERENT` 与 `BLOCKED`。保持完全相同的参考样本才返回 `STATIC_EQUIVALENCE_CANDIDATE`。
- **重要限制：** AST 等价只代表所选源码的无格式结构比较，并不能证明当前 Python 进程已加载同一版本，更不能证明真实匿名 403、合法 101、跨用户隔离、现有 Open WebUI Cookie 互通、Cloudflare Access 路径覆盖或其它第三方依赖安全。即便全部 MATCH，也只可进入**后续独立候选验收**。

目前 PROD BLOCKED，P2-1 保持 Draft、未合并；专项按 P0 15/15 + P1 35/35 + P2 0/30 + P3 0/20 = **50%**。原则是：先定位有效认证控制流差异，再判断最小复用范围；不得用固定历史源码替换用户的当前稳定 Auth。


## 十三、2026-11-30 真实生产认证 AST 结果的安全边界

用户在 VPS 上运行已固定的 AST 差异检查器，返回：

- `VOICE_AUTH_REFERENCE=PINNED`：历史参考完整且固定校验通过。
- `WS_GATE=MATCH`、`LOGIN_LOGOUT=MATCH`、`SESSION_CONSTANTS=MATCH`、`METHOD_SET=MATCH`、`TOPLEVEL=MATCH`：原版 WS 鉴权、Owner 登录/注销、原版会话安全常量和类方法集合的 AST 结构与当前挂载文件一致。
- `REQUEST_ROUTING=DIFFERENT`、`HELPER=DIFFERENT`：与历史文件的差异集中在 **`do_GET` / `respond` / `deny` 组合**和 `webui_text.py`。但这些变更中究竟是哪一个方法变化、是否仍保持精确 `/internal/ws-auth` 分支，第一版比较尚不能判定。
- `REUSE_DECISION=BLOCKED`：保持正确；不可仅据 `WS_GATE=MATCH` 推断可直接把 GitHub 隔离 Caddy 配置用于 VPS。

对照历史原版源码确认：`AuthHandler.do_GET` 的第二个路由分支是 `/internal/ws-auth` → `self.ws_auth()`；之后才是模型/静态资源分支。若后续增强了 UI 模型查询或静态资源，而这个前置鉴权分支及错误响应仍字节 AST 不变，则属于可继续进行**受限候选验证**的证据；否则仍应阻断。

在同一个 Draft PR #24 内对现有**只读差异比较工具**做有限精化：新增预定公共方法名的 `ROUTE_DO_GET/RESPOND/DENY`、`WS_DISPATCH_PREFIX`；对原版 helper 仅输出 `READ_CATALOG/VALIDATE_CATALOG/STATIC_TARGET/SERVE_STATIC/VISIBLE_MODELS/FORWARD_TEXT` 及顶层/公开函数集合的 MATCH/DIFFERENT/MISSING。**不输出任何生产新增的方法名称、源码、路由值、密钥、用户数据**；也不会扩展到生产 App 的登录逻辑或改变服务。CI 注入假样本，包括改写 WS 精确 dispatch 与修改 helper read_catalog，证明分支篡改和配置处理变化不能误判 MATCH。生产实际运行进程和 Cloudflare Access 仍未通过独立门禁。

P2-1 依旧 Draft、尚未满足生产 403/101/跨会话 Access 策略验收，专项整体 50/100；**无生产部署、更无修改原有稳定 Auth/Open WebUI**。


## 十四、最终生产 AST 结果：停止源码诊断，转入隔离接入准备

**本轮用户实际 VPS 执行结果（脱敏分类数据，2026-11-30）：**

| 分类 | 结果 | 对 P2-1 接入的意义 |
|---|---|---|
| 参考源码固定性 | `REFERENCE=PINNED` | 两份公开历史代码经过 blob 完整性检查 |
| 原版 WS gate | `WS_GATE=MATCH` | `ws_auth/Origin/Cookie/Config/State` 所选方法 AST 未变 |
| 登录注销、常量、主模块顶层和方法集合 | 全部 `MATCH` | 原版会话及主程序核心控制结构未变 |
| WS 受控派发前缀 | `WS_DISPATCH_PREFIX=MATCH` | 原版 `/internal/ws-auth` 的前置分支 AST 未变 |
| 原版 `respond` 和 `deny` | 全部 `MATCH` | 原版 HTTP 响应与拒绝方法 AST 未变 |
| 完整 `do_GET` | `DIFFERENT` | 普通 HTTP GET 路由有结构差异；**不等于 WS 授权分支变化** |
| `webui_text.py` | 多项 `DIFFERENT`，原 `static_target=MISSING` | UI/文字/模型接口有实际变化；不得用历史 helper 覆盖生产 |
| 原版 helper `read_catalog` | `MATCH` | 主程序加载模型目录的原版函数 AST 未变 |
| 原版 helper `validate_catalog`、`serve_static`、`visible_models`、`forward_text`、模块顶层和函数集合 | `DIFFERENT` | 旧网页功能已演进，**不是新 WS 路由需要修改的范围** |
| 综合 `AST_REUSE_DECISION` | `BLOCKED` | 综合源码**不完全等价**；不能宣布全模块兼容或上线 |

**技术决策（仅限源码结构证据）**：现有部署的 `/internal/ws-auth` 请求分支、身份验证、Cookie、Origin、登录和 HTTP 拒绝响应都有可信的原版 AST 相等证据。后续**不再继续追查整个旧文本 UI helper 以求全文件等价**。已有文本、搜索、图片和语音转文字功能与生产源码应原封不动保留；禁止回滚其变更，也禁止新建任何自研鉴权服务。此证据足以选用**现有 Auth + 官方 Caddy `forward_auth`、`reverse_proxy`、精确路径映射**作为隔离候选路线，不足以证明已登录 Open WebUI 自动具有旧 Auth 的 `__Host-s3voice` Session，更不能证明已部署的新路径安全。

**停止诊断的硬约束**：不再增加 `compare-live-auth-ast` 的细分条目；不得以进一步源码比较为理由要求用户重复在 VPS 运行脚本。归档现有诊断结论后，本 PR 剩余开发只集中在：
1. 采用**当前已有 Auth 受控网关机制**、官方 Caddy 前置 403 与 HTTPS 同源语音入口的受控候选；所有身份头由可信 Auth 后端注入，不对旧 Auth 做源码补丁。
2. 在隔离 CI 中集中执行无 Cookie、错误 Cookie、错误 Origin、恶意头、已注销和合法短效会话的完整 WS 101/403，持续保持旧网页及 4B 安全边界。
3. 在正式部署门禁中一次性核实 Cloudflare Access 对 `/voice/` 与 `/voice/ws` 的真实路径保护，证明 **Open WebUI 官方登录和历史 Auth Session 并非可默认为同一个会话**；若共享登录无法通过官方成熟能力实现，不以自研适配绕过，保持候选阻塞。

**明确的验收分界**：P2-1 源码结构和合成 Caddy 101/403 已有 CI 证据，但真实生产路由、Cloudflare Access 策略、浏览器有效登录及多会话负向验收尚无证据。不得修改/重启现有 Open WebUI、旧 Auth、Cloudflare、A03/A04 或 4B；不得提前合并或宣布上线。P2-1 15 点尚未获得，专项保持 **50/100**，下一步以完整隔离接入候选而非新的 VPS 脚本为交付物。
