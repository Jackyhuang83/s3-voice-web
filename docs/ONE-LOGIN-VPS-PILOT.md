# S3-Voice-web — VPS 一次登录、官方 Docker 隔离部署

仅部署官方 Open WebUI v0.13.5 新实例，绝不重启现有网页、XiaoZhi Server、Cloudflare Gateway & Device Authentication、LLM Integration、ASR & TTS Services。

## 用户仅需两步

1. 使用已有 SSH 或云厂商控制台登录**希望部署新网页助手的 VPS**。须为 root；普通账号先执行 `sudo -i`。不要把登录密码、API Key 发给 ChatGPT。
2. 在 VPS 终端完整粘贴以下命令一次。它先检查剩余资源、端口和已有容器，再核对从 GitHub 固定提交获取的官方 Compose 文件 SHA。全部通过才会在终端**隐藏输入一次模型 API Key**，启动独立容器并自动运行健康检查。

```bash
bash <<'S3_WEB'
set -Eeuo pipefail
umask 077
project=s3-voice-openwebui-pilot
target=/opt/s3-voice-openwebui-pilot
commit=b2743c264ddb5a13048dceb06d5efc18c6a04b94
fail() { printf 'PILOT_BLOCKED: %s\n' "$1"; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "RUN_AS_ROOT_OR_SUDO_I"
for cmd in docker curl git openssl ss df awk; do
  command -v "$cmd" >/dev/null 2>&1 || fail "MISSING_TOOL_$cmd"
done
docker compose version >/dev/null 2>&1 || fail "DOCKER_COMPOSE_UNAVAILABLE"
docker info >/dev/null 2>&1 || fail "DOCKER_DAEMON_UNAVAILABLE"
[ ! -e "$target" ] || fail "PILOT_ALREADY_EXISTS"
mem="$(awk '/^MemAvailable:/ {print $2; exit}' /proc/meminfo)"
root="$(docker info --format '{{.DockerRootDir}}')"
[ -d "$root" ] || fail "DOCKER_STORAGE_NOT_FOUND"
disk="$(df -Pk "$root" | awk 'NR==2 {print $4}')"
[ "$mem" -ge 3145728 ] || fail "NEED_3_GIB_AVAILABLE_RAM"
[ "$disk" -ge 10485760 ] || fail "NEED_10_GIB_FREE_DOCKER_DISK"
if ss -H -lnt '( sport = :18081 )' | grep -q .; then fail "PORT_18081_IN_USE"; fi
if docker ps -a --format '{{.Names}}' | grep -q "^$project-"; then fail "PILOT_CONTAINER_EXISTS"; fi
if docker volume ls --format '{{.Name}}' | grep -q "^$project"_ ; then fail "PILOT_VOLUME_EXISTS"; fi
printf 'PILOT_READONLY_RESOURCE_GATE_PASS\n'

stage="$(mktemp -d /tmp/s3-web-pilot.XXXXXXXX)"
trap 'rm -rf "$stage"' EXIT
url="https://raw.githubusercontent.com/Jackyhuang83/s3-voice-web/$commit/deploy/openwebui"
curl --fail --silent --show-error --location --retry 2 --proto '=https' \
  "$url/compose.yaml" -o "$stage/compose.yaml"
curl --fail --silent --show-error --location --retry 2 --proto '=https' \
  "$url/compose.pilot.yaml" -o "$stage/compose.pilot.yaml"
[ "$(git hash-object "$stage/compose.yaml")" = "ecd82855697c1be6ea405dde71178446d88cc48a" ] ||
  fail "OFFICIAL_COMPOSE_HASH_MISMATCH"
[ "$(git hash-object "$stage/compose.pilot.yaml")" = "7f145b0a3997b6cfb6b417ffc3d76016e3cb7aba" ] ||
  fail "PILOT_OVERLAY_HASH_MISMATCH"
printf 'PILOT_PINNED_SOURCES_PASS\n'

[ -r /dev/tty ] || fail "SSH_INTERACTIVE_TTY_REQUIRED"
IFS= read -r -s -p "模型 API Key（不会回显，只保存在 VPS）: " api_key </dev/tty ||
  fail "API_KEY_INPUT_ABORTED"
printf '\n' >/dev/tty
if [[ ! "$api_key" =~ ^[A-Za-z0-9._/+=:~-]{12,512}$ ]]; then
  unset api_key
  fail "API_KEY_UNSUPPORTED_CHARACTER_OR_LENGTH"
fi
install -d -m 700 "$target"
install -m 600 "$stage/compose.yaml" "$target/compose.yaml"
install -m 600 "$stage/compose.pilot.yaml" "$target/compose.pilot.yaml"
admin_password="$(openssl rand -hex 24)"
session_secret="$(openssl rand -hex 32)"
printf 'OPENAI_API_KEY=%s\nWEBUI_SECRET_KEY=%s\nWEBUI_ADMIN_EMAIL=%s\nWEBUI_ADMIN_PASSWORD=%s\n' \
  "$api_key" "$session_secret" pilot.owner@example.com "$admin_password" > "$target/.env.private"
printf '%s\n' "$admin_password" > "$target/admin-password.txt"
chmod 600 "$target/.env.private" "$target/admin-password.txt"
unset api_key admin_password session_secret
cd "$target"

docker compose -f compose.yaml -f compose.pilot.yaml config --quiet ||
  fail "COMPOSE_VALIDATION_FAILED"
printf 'PILOT_COMPOSE_CONFIG_PASS\n'
docker compose -f compose.yaml -f compose.pilot.yaml pull >/dev/null ||
  fail "OFFICIAL_IMAGE_PULL_FAILED"
docker compose -f compose.yaml -f compose.pilot.yaml up -d --no-build >/dev/null ||
  fail "OFFICIAL_CONTAINER_START_FAILED"
ready=0
for n in $(seq 1 90); do
  if curl --silent --fail --max-time 4 --noproxy '*' \
    http://127.0.0.1:18081/health >/dev/null; then ready=1; break; fi
  sleep 4
done
[ "$ready" -eq 1 ] || fail "OFFICIAL_CONTAINER_HEALTH_FAILED"
printf 'PILOT_OPENWEBUI_HEALTH_PASS\n'
printf 'PILOT_LOCAL_PORT_ONLY_127.0.0.1_18081_PASS\n'
printf 'PILOT_STABLE_WEBSITE_AND_XIAOZHI_UNCHANGED\n'
printf 'PILOT_ADMIN_PASSWORD_STORED_LOCALLY_NOT_PRINTED\n'
printf 'PILOT_REAL_MODEL_AND_VOICE_ACCEPTANCE_PENDING\n'
S3_WEB
```

## 安全与验收范围

- 最低可用内存为 3 GiB，Docker 数据盘至少 10 GiB 空闲；不满足则在拉取镜像前退出。历史上约 3.6 GiB 物理内存的旧 VPS 很可能无法满足，优先选择有足够余量的 VPS。
- Compose 的唯一新增部署配置是独立测试实例的 127.0.0.1:18081 回环端口、2 GiB 容器内存上限及上游内置 Responses API 模式。不公开服务端口、不修改旧 Caddy/Cloudflare Tunnel/Access，也不加入任何自写搜索、识图或语音功能。
- API Key 只保存在 VPS 上新目录的 .env.private，权限 600；独立管理员是 pilot.owner@example.com，随机密码仅保存在 /opt/s3-voice-openwebui-pilot/admin-password.txt，权限 600。**脚本不会打印这两项秘密**。
- 资源门禁、官方镜像启动以及本地 /health 是自动验收；只能证明独立实例正常，不等于模型真实回复、图片理解、新闻引用、浏览器麦克风或正式网站切换已经通过。
- 如果配置中的模型网关没有可发现的 /models 列表，可在 Open WebUI 官方 Connections 里设置 Model IDs；本部署没有自制 API 兼容代理。上游 v0.13.5 官方源码支持 `OPENAI_API_CONFIGS` 的 `api_type=responses`。

## 访问与回退

新实例不对公网开放。Mac 本地如需打开，使用 SSH 本地端口转发 `ssh -L 18081:127.0.0.1:18081 root@YOUR_VPS_IP`，然后访问 `http://127.0.0.1:18081`。这不是正式域名切换。

仅停止这个独立测试实例的命令：

```bash
cd /opt/s3-voice-openwebui-pilot && docker compose -f compose.yaml -f compose.pilot.yaml down
```

停止命令不会删除数据卷，**不要添加 `-v` 或对原有生产 Compose 执行此操作**。

如果需要反馈，只粘贴最后的 `PILOT_...` 状态行。不要发 API Key、管理员密码、models.json 或全量 Docker 环境。历史旧网页及设备语音服务全部保持原样。

GDGS：既定 P2-2 范围内仅新增一次零权重的 Compose/运维手册 PR，生产 20% 验收仍以真实上线证据为准。