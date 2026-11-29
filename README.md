# S3-Voice-web

**独立的 iPhone/iPad/Mac 网页 AI 助手仓库**。与 [s3-voice-4b-proxy](https://github.com/Jackyhuang83/s3-voice-4b-proxy)（微雪 ESP32-S3 4B 固件/代理）严格分离。

技术方案：直接使用官方 [Open WebUI](https://github.com/open-webui/open-webui) 稳定镜像，内置聊天、DDGS 联网搜索、图片附件及语音组件；**不保留自研 WebUI 搜索/图片/音频/认证代理/发布器。**

- [完整 GDGS 迁移路线图](docs/GDGS-MIGRATION-PLAN.md)
- 迁移完成后配置位于 `deploy/openwebui/`，仅提供成熟镜像的 Compose 配置和自动化 CI。
- 旧 4B 的 A03/A04/固件/Cloudflare 保持不变。原 VPS 网站当前独立运行，**此仓库文件合并不意味着已部署**。
- 凭据只留在服务器私有 `.env.private`，不要提交 GitHub。
