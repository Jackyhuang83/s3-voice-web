# 官方 Open WebUI 运行结构

直接复用 `ghcr.io/open-webui/open-webui:v0.13.4` 原版标准镜像，未分叉、未嵌入自制网页、搜索、图片处理或 Opus 声音程序。

- Compose：`deploy/openwebui/compose.yaml`
- 无密钥示例：`deploy/openwebui/.env.example`；服务器真实值仅保存在被 Git 忽略的 `.env.private`，**不得上传**。
- 内置搜索：Open WebUI 的 DDGS（`ENABLE_WEB_SEARCH=true`, `WEB_SEARCH_ENGINE=duckduckgo`），没有额外爬虫；实际结果可能受搜索服务和模型工具调用能力影响。
- 图片：Open WebUI 原生上传与多模态调用，前提是所选 LLM 有图像能力；不是所有兼容 API 都支持图片。
- 语音：直接使用 Open WebUI 自带录音/语音功能，不接入或重写 XiaoZhi A03/A04 专有 WS/Opus 协议。
- 模型：`https://ai.vpsnat.com/v1` 是此前使用过的候选 OpenAI 兼容地址；可用性与模型/密钥应由实际生产探针确认。
- 容器：自有网络和 named volume，无宿主机端口暴露，不连接旧设备网络；只在隔离环境部署，生产切换未经验证不得执行。
- 官方参考：https://docs.openwebui.com/getting-started/quick-start/ 、https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/ 、https://docs.openwebui.com/getting-started/advanced-topics/hardening/

原配置按 Git blob 原样迁自 `Jackyhuang83/s3-voice-4b-proxy` 的 `62c900efbe8027139920da3d61ad39c309051573`。迁移保留上游软件许可证及 Branding，不更换 Logo 或克隆源码。
