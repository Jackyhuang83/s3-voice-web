# S3-Voice-web 独立迁移 / 交接验收证据

日期：2026-11-29。**本报告仅确认 GitHub 仓库迁移与官方镜像 CI，不代表生产 VPS 已部署或 Safari/语音用户体验已实测。**

## 原因及项目职责
- **目标仓库：** https://github.com/Jackyhuang83/s3-voice-web — 独立 iPhone/iPad 网页 AI 助手，唯一新增运行方案是官方原版 Open WebUI `ghcr.io/open-webui/open-webui:v0.13.4`。
- **旧仓库：** https://github.com/Jackyhuang83/s3-voice-4b-proxy — 专用于微雪 4B 设备、固件和代理，不应继续含 WebUI 项目文件。
- 目标用户明确要求：**所有自写的 WebUI 搜索/图片/声音处理和发布代码一个不留；复用成熟产品；用户不参与测试。**

## P0～P3 八项迁移 PR / 权重（共 100%）

| 阶段 | 权重 | PR | 源码验收证据 |
|---|---:|---|---|
| P0 双仓库审计 | 15% | [Web #1](https://github.com/Jackyhuang83/s3-voice-web/pull/1), [Web #2](https://github.com/Jackyhuang83/s3-voice-web/pull/2) | 已合并；旧/new main 与独立生产边界、允许复制文件明确 |
| P1 成熟组件迁移 | 50% | [Web #3](https://github.com/Jackyhuang83/s3-voice-web/pull/3), [Web #4](https://github.com/Jackyhuang83/s3-voice-web/pull/4) | 3 个配置文件的 Git Blob SHA 与旧 release 一致；Docker Compose 检查和官方 v0.13.4 容器 `/health` + 内置 DDGS CI 均 SUCCESS |
| P2 旧仓库清理 | 25% | [4B #67](https://github.com/Jackyhuang83/s3-voice-4b-proxy/pull/67), [4B #68](https://github.com/Jackyhuang83/s3-voice-4b-proxy/pull/68) | 已合并。旧 main 删除 32 个自研 WebUI 文件；旧 release 删除迁走的 9 个官方 Open WebUI 文件/CI/旧审计文档 |
| P3 双仓库验收 | 10% | [Web #5](https://github.com/Jackyhuang83/s3-voice-web/pull/5), [Web #6](https://github.com/Jackyhuang83/s3-voice-web/pull/6) | #5 已合并，防自写代码与密钥范围工作流 PASS；#6 本文件提供最终跨仓库清单与可逆证据 |

## Git SHA / 文件树验收

以下三份分支已由 GitHub API 直接读取并核实，均非 VPS 推断：

| 仓库 / 分支 | 检查提交 | 剩余 WebUI/部署内容 |
|---|---|---|
| `s3-voice-web/main` | `8c1ee15ec33fdfdf2d2cd8d491c36c1bd0b7478e`（本报告前） | `deploy/openwebui/compose.yaml`, `.env.example`, `.gitignore`，两份 Open WebUI CI；另外有 repo 权限/迁移文档 |
| `s3-voice-4b-proxy/main` | `a46b29738c3cab779eddaaea6c416a59d11f41fb` | **0 个 WebUI/WEBCHAT/官方 WebUI 部署文件** |
| `s3-voice-4b-proxy/release/s3-voice-ui-v3-20261128` | `86d0f20456b0fc29638acab000fc07c0be4bbc7f` | **0 个 WebUI/WEBCHAT/官方 WebUI 部署文件** |

4B 两分支受保护文件 Git Blob 与原基线精确相等：
- A03 `6e77c603957032b2aa2e0815061c0a61726611e2`
- A04 `de8ce0a8e01bf0ac09036ec21e5efb5e3750a061`
- A05 `2b3ac79333369360aa5c514f73d1d64567232816`
- A06 `a9bcd0e39d8a1276fb4f3d8b577cf28e20ff6662`

官方三个配置 Git Blob 由源 release 直接复制并双侧校验：
- `deploy/openwebui/compose.yaml`: `267a25a6ef929f536a484fd12db4469872cbfad0`
- `deploy/openwebui/.env.example`: `9fd9d6cc9d2eae2be245d25f38c6a7b9b0976cad`
- `deploy/openwebui/.gitignore`: `5656c154f963f2f278ee2f7fbd3f69488c2ab9a5`

## 证据等级

1. **源码/迁移核验：PASS**。目的分支仅保留成熟镜像配置与 CI，旧仓库两个开发分支没有自研网页。
2. **GitHub CI：PASS（适用项）**。Docker Compose、原版镜像 `/health`、DDGS 内置模块、文件归属/不含 4B 源码的策略检查均通过。
3. **真实模型 / 图片 / 搜索 / 语音功能：UNVERIFIED**。第三方兼容 API 是否真正支持某模型图像与模型搜索工具，不可仅凭健康检查推断。
4. **VPS 生产 / Cloudflare / iPhone Safari：NOT DEPLOYED / UNVERIFIED**。本轮无 VPS SSH 管理能力，用户无需参与测试，原有生产 WebUI 保持现状。不可宣布上线或强行删除旧生产容器。

## 回退与维护

所有迁移均以 Git PR 提交，原 4B 的两个分支保留提交历史；旧 4B 生产 A03/A04/4B 设备完全未触及，迁移不含刷机或生产发布。将来如需 VPS 切换，只允许单独建立经授权的远程执行路径，先备份旧私有数据和容器版本，再隔离部署成熟 Open WebUI。不得新建自写发布器、搜索引擎或音频编解码代理。

**迁移项目源码/CI 状态：P0 15/15、P1 50/50、P2 25/25、P3 10/10（本 PR 合并且归属 CI 通过后），合计 100%。生产上线为单独未完成门禁。**
