# 官方 Open WebUI 小内存 VPS 配置与发布门禁（2026-11-29）

本仓库只有官方 Open WebUI v0.13.5 的 Docker Compose，没有自写搜索、语音、图片或发布程序。

## 已验证官方方案
- 上游正式性能文档 https://docs.openwebui.com/troubleshooting/performance/ 针对小内存 SQLite 容器推荐 `DATABASE_POOL_SIZE=8`、`DATABASE_SQLITE_PRAGMA_CACHE_SIZE=-2000`、`DATABASE_SQLITE_PRAGMA_MMAP_SIZE=0`；这是**官方配置**，不是自研数据库或缓存系统。
- 对应 v0.13.5 官方 `backend/open_webui/env.py`（Git SHA `aa4575468e83c3675feee71577e71f34992f7695`）明确从环境读取上述变量，记录为 pinned-source 证据。
- GitHub CI 只通过 `docker compose config --format json` + `jq` 核实 Compose 输出，实际容器仍使用官方构建镜像；绝不增加私有 Python 服务。
- 这些变量降低 SQLite 单连接缓存/映射资源，不代表整个服务只需 1 GiB，也不保证原本多容器 VPS 有足够物理内存。

## 生产发布硬条件

1. **有权访问目标 VPS 的自动化连接**。当前 ChatGPT 会话只连 GitHub，无 VPS SSH/Cloudflare 管理。不能用 GitHub 上游 CI 代替 VPS 上线，更不能要求用户反复手动试脚本。
2. **实时资源检查**：在真实 VPS 获取 MemAvailable、Swap 增量、磁盘空闲及其他容器资源，估算标准 Open WebUI 镜像、SQLite/embedding/Whisper 需求。历史 VPS 报告 ~3.6 GiB 物理内存、~1.5 GiB 可用，已过期；其上**不能仅凭 CI 直接部署**。官方推荐小容器留足约 2 GiB 以上内存，具体以实际工作负载/资源为准。
3. **零覆盖隔离**：Docker Compose pilot 独立 project/network/named volume；未批准前零 published host ports、不改 Cloudflare Tunnel 路由、Access、A03/A04、现有 VPS WebUI 文件。
4. **密钥只留目标机**：使用本地私有 `.env.private` 或官方支持的 Secret store。不可从旧 `models.json` 打印/复制到 GitHub。API 网关 `https://ai.vpsnat.com/v1` 的模型列表、文本、搜索、图片能力目前不能用 CI 伪造通过。
5. **先自动验证后切换**：管理员身份验证、禁注册、文字 SSE、模型搜索引用/图片识别与语音能力分开判定；绝不将 /health 或 DDGS 包存在当成真实能力通过。
6. **保持可回退**：旧 WebUI、Caddy/Access 路由、数据库和设备服务都在改路由前保留；回滚优先调整新独立映射，严禁重新启动 4B 的 A03/A04 或刷写固件。不得删除或覆盖旧站的状态数据。

## 当前验收结论
- 上游源码/官方配置方案：SOURCE CONFIRMED。
- 新仓库 Docker 容器 health、DDGS、管理员 CI：由对应 PR 的实际检查结果判定。
- 生产 VPS：BLOCKED (no authorized remote connection).
- 物理 iPhone Safari 语音：UNVERIFIED，不能以浏览器自动化模拟取代实测；用户不会参与手动测试，因此不以此作为本次 GitHub 代码迁移阶段必须完成的任务。

## 稳定与回退锚点
Web GitHub 迁移基线：`22f2591366cab4bb2705fd736a66ef2a7ca09b9a`。旧 4B 受保护 A03/A04 的 Git blob 未更改，生产服务维持现状。
