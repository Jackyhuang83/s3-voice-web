# 正式网站只读安全验收 — 2026-11-29

## 范围与证据等级

这是一项独立的 **Cloudflare Gateway & Device Authentication（安全网关及设备认证）/ WebUI 公网入口** 无密钥外部验收，不是新的 WebUI 功能研发。

- 正式生产入口（现有旧 WebUI）：`https://webvoice.cncloudx.com/webui/`。此域名在本项目此前已使用；并不意味着当前运行的应用已经换成 Open WebUI。
- 仅从 GitHub Runner 对 `/webui/`、`/webui/api/models`、`/webui/api/session`、`/webui/api/chat` 发起 **四次不带 Cookie、不带 token 的 HTTPS GET**。
- TLS 使用系统 CA 校验且不允许绕过校验。检查 DNS、状态码及重定向是否指向 Cloudflare Access；**不跟随认证链接**、不尝试绕过 Access。
- 401、403 或者明确指向 Cloudflare Access 登录的重定向才算请求受保护；公开 200 或无法确认的 404/405/异常跳转均判为失败。只打印路径、状态与 PASS/BLOCKED，不输出 Location 查询参数、Set-Cookie、Header、用户信息及服务器返回正文。
- **绝不登录、不提交密钥、不 POST、不改 Caddy/Cloudflare 路由、不触碰 XiaoZhi Server、LLM Integration、ASR & TTS Services、4B 设备和正在运行的 VPS 容器。**
- CI 仍只使用 GitHub Actions 的现成 shell、curl 和系统证书，不新增自制 WebUI 搜索、图片、音频、发布器或代理。
- 如果 GitHub Runner 无法解析/连通域名或 Cloudflare Access 公开边缘返回错误，结论是 **PUBLIC_EDGE_BLOCKED**；不能称线上服务器已宕机，也不能关闭原有保护。

## 正式验收的证据分层

1. **源码核对**：官方 Open WebUI v0.13.5 只由 Docker Compose 配置（已通过）。
2. **隔离官方容器 CI**：`/health`、首位管理员登录、二次注册 403、DDGS 实际 HTTPS 结果、PNG 文件上传及重启数据库持久化（已通过）。
3. **正式公网未授权可见性**：以本 PR 真实 GitHub Runner 输出为准。只能证明此测试时刻的 DNS/TLS 和未授权拦截是否安全。
4. **正式 VPS / Cloudflare Access 合法用户访问**：不可使用匿名 GET 验证，需要真实 Access 会话和经授权的远程执行；当前不可宣称通过。
5. **真实 LLM Integration**：真实模型调用、联网引用生成、识图、语音输入/播放需要可用生产密钥及受控权限；目前不可宣称通过。

没有 VPS 执行通道时，项目仍维持上线准备 80%，真实生产验收 20% BLOCKED。用户不参与手工测试，不能通过要求反复执行 VPS 脚本来假冒自动化交付。稳定旧服务保持运行。
