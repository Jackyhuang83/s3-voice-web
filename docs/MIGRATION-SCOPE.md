# MIGRATION_SCOPE

来源：`Jackyhuang83/s3-voice-4b-proxy`，仅迁入旧 release `62c900efbe8027139920da3d61ad39c309051573` 的成熟 Open WebUI 部署资产；不迁入自研 WebUI 代码。

保护旧 4B 文件的 SHA（源仓库）：
- `tools/ai/a03-server.sh`: `6e77c603957032b2aa2e0815061c0a61726611e2`
- `tools/ai/a04-edge.sh`: `de8ce0a8e01bf0ac09036ec21e5efb5e3750a061`
- `tools/ai/a05-config.py`: `2b3ac79333369360aa5c514f73d1d64567232816`
- `tools/ai/a06-voice.sh`: `a9bcd0e39d8a1276fb4f3d8b577cf28e20ff6662`

仅允许迁入：
1. `deploy/openwebui/compose.yaml`：Open WebUI 官方固定镜像 + Compose；
2. `deploy/openwebui/.env.example`：占位符，不含真实 Key；
3. `deploy/openwebui/.gitignore`：凭据文件忽略规则；
4. `.github/workflows/openwebui-upstream-ci.yml` 与 `openwebui-live-upstream-ci.yml`：原官方镜像 CI，触发分支适配到此仓库 main；
5. 上游使用及自动化验证文档，必须删除对旧 4B 网关和生产设备的默认依赖。

拒绝迁入：`webui/`，`tools/ai/webui*`、`tools/ai/webchat*`、`deploy/ai/webui`、`tests/ai/test_webui*`、`tests/ai/test_webchat*`、自写 Opus/WS/图片处理、原小智 A03/A04 文件、API Key、`models.json` 和 VPS 私有目录。

验证规则：保留精确来源 Git blob SHA；迁移后 GitHub CI Docker Compose 检查与真实官方镜像 `/health`；没有 VPS 访问时不声称已线上部署；用户无需参与测试。
