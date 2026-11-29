# S3-Voice-web — 独立网页助手 / 两仓库迁移路线图

日期：2026-11-29。目标仓库 [Jackyhuang83/s3-voice-web](https://github.com/Jackyhuang83/s3-voice-web)，仅含原有 README；源仓库 [Jackyhuang83/s3-voice-4b-proxy](https://github.com/Jackyhuang83/s3-voice-4b-proxy) 是微雪 4B 固件/代理项目，不能混用。

## 基线（已通过 GitHub API 只读核对）
- 目标 main 初始：`b485d2e51ca4e11cffc7e8d40cee41969531b1e6`；README 未覆盖前需核对。
- 旧 4B main：`e5032490e5b1556676cde055fa02e6260297086f`，仍存早期自研 WebUI。
- 旧 WebUI release：`62c900efbe8027139920da3d61ad39c309051573`，已删除自研网页功能，只剩成熟 Open WebUI 的 `deploy/openwebui/`、专用 CI 与迁移文档。
- 原始 WebUI 运行版的历史 Git 锚点：`fba9f4a77a665842baade41f4c27637223e659ea`。仅用于 Git 历史恢复，不作为新仓库代码或运行时回退。
- 项目强制约束：**成熟方案直接复用，不自写联网搜索、图片处理、语音 Opus/WS 或发布器；用户不参与测试，不要求提供 API Key；不得操作现有 VPS。**

## 完整 GDGS 路线图

| 阶段 | 权重 | PR 数 / 各权重 | 依赖 | 交付与验收 |
|---|---:|---|---|---|
| P0 双仓库审计 | 15% | P0-1 8%、P0-2 7% | 无 | 源/目标分支、文件和保留范围核对；README 和保护边界；无生产修改 |
| P1 迁入成熟 Open WebUI | 50% | P1-1 30%、P1-2 20% | P0 | 迁入源 `deploy/openwebui/` 的三个文件和 upstream-only CI，适配目标 main 工作流；Compose 验证和官方标准镜像实际健康检查 PASS |
| P2 清理源仓库 | 25% | P2-1 13%、P2-2 12% | P1 | 从旧 main 删除所有自研 WebUI；旧 release 删除仅属于网页助手的 Open WebUI Docker 配置、CI 和迁移文档；两个分支均不影响 A03/A04、4B 原生文件 |
| P3 双仓库验收 | 10% | P3-1 6%、P3-2 4% | P2 | 新仓库防残留/密钥门禁，源仓库双分支零 WebUI 文件核对，发布证据与 Git 回退锚点汇总 |

**8 PR、每阶段 2 PR；PR 失败在原 PR 修复。** 只对源码与 CI 的可验收项计分；VPS/真实模型/语音生产验收必须另有实际证据，不能将 GitHub CI 等同生产上线。

## 官方成熟方案

- Open WebUI 官方稳定版 `v0.13.4`，GitHub release 发布于 2026-11-17。只用 `ghcr.io/open-webui/open-webui:v0.13.4` 标准镜像，不 fork。
- 官方内置 DDGS：`ENABLE_WEB_SEARCH=true`、`WEB_SEARCH_ENGINE=duckduckgo`。参考 https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/
- 官方原生图片附件、浏览器语音和模型功能直接使用，**不**重建自制网页音频栈；原小智 A03/A04 的设备语音服务继续独立运行，不承诺与 Open WebUI 音频协议相同。
- 现有兼容网关 `https://ai.vpsnat.com/v1` 通过 Open WebUI 官方 OpenAI-compatible 连接配置使用；是否支持具体模型、识图、工具调用须有真实凭据/环境证据，不作未经实测的承诺。
- 权限/数据：Open WebUI 采用独立 admin、数据库卷和隐私环境文件，不复制旧 WebUI `models.json`、主人密码、Cloudflare 密钥、4B Device-ID。
- 官方环境参考：https://docs.openwebui.com/reference/env-configuration/；官方许可及品牌条款：https://docs.openwebui.com/license/

## 保护与删除

保留源仓库 `components/`、`patches/`、固件和 `deploy/ai/a03`、`deploy/ai/a04`、`tools/ai/a03-server.sh`、`a04-edge.sh`、`a05-config.py`、`a06-voice.sh`。只删除明确属于旧浏览器 WebUI 的 `webui/`、`deploy/ai/webui/`、`tools/ai/webui*`、`tools/ai/webchat*`、对应测试/文档/工作流。保留全部历史提交可逆。

**本迁移不等于生产部署。** 当前可用 GitHub 连接不含 VPS shell；不要求用户提供服务器文件、手工验收或密钥；如无法获得非交互 VPS 授权，线上状态保持原样并明确记录未验收。
