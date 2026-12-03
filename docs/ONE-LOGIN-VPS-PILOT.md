# S3-Voice-web — VPS 一次登录、官方 Docker 隔离部署

仅部署官方 Open WebUI v0.13.5 新实例，默认模型线路已与 VPS 实测值 `https://opt.vpsnat.com/v1` 对齐；绝不重启现有网页、XiaoZhi Server、Cloudflare Gateway & Device Authentication、LLM Integration、ASR & TTS Services。

## 用户仅需两步

1. 使用已有 SSH 或云厂商控制台登录**希望部署新网页助手的 VPS**。须为 root；普通账号先执行 `sudo -i`。不要把登录密码、API Key 发给 ChatGPT。
2. 在 VPS 终端完整粘贴以下命令一次。它报告可用 RAM、Swap 和磁盘资源（仅警告、不阻断），检查端口和已有容器冲突，再核对从 GitHub 固定提交获取的官方 Compose 文件 SHA。确认配置有效后才会在终端**隐藏输入一次模型 API Key**，启动独立容器并自动运行健康检查。

```bash
bash <<'S3_WEB'
set -Eeuo pipefail
umask 077
project=s3-voice-openwebui-pilot
target=/opt/s3-voice-openwebui-pilot
commit=2d71b2ec2b42db040d26ce05af5c2f135c0681dd
fail() { printf 'PILOT_BLOCKED: %s\n' "$1"; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "RUN_AS_ROOT_OR_SUDO_I"
for cmd in docker curl git openssl ss df awk; do
  command -v "$cmd" >/dev/null 2>&1 || fail "MISSING_TOOL_$cmd"
done
docker compose version >/dev/null 2>&1 || fail "DOCKER_COMPOSE_UNAVAILABLE"
docker info >/dev/null 2>&1 || fail "DOCKER_DAEMON_UNAVAILABLE"
[ ! -e "$target" ] || fail "PILOT_ALREADY_EXISTS"
mem="$(awk '/^MemAvailable:/ {print $2; exit}' /proc/meminfo)"
swap_before="$(awk '/^SwapFree:/ {print $2; exit}' /proc/meminfo)"
[[ "$mem" =~ ^[0-9]+$ && "$swap_before" =~ ^[0-9]+$ ]] || fail "MEMORY_METRICS_UNAVAILABLE"
root="$(docker info --format '{{.DockerRootDir}}')"
[ -d "$root" ] || fail "DOCKER_STORAGE_NOT_FOUND"
disk="$(df -Pk "$root" | awk 'NR==2 {print $4}')"
# Diagnostic only. No invented RAM, Swap, cgroup or disk gate.
# This VPS may run Docker without cgroup Swap accounting.
printf 'PILOT_HOST_RAM_AVAILABLE_MIB=%s\n' "$((mem / 1024))"
printf 'PILOT_HOST_SWAP_FREE_MIB=%s\n' "$((swap_before / 1024))"
printf 'PILOT_DOCKER_DISK_FREE_MIB=%s\n' "$((disk / 1024))"
if [ "$mem" -lt 524288 ]; then
  printf 'PILOT_WARNING_LOW_AVAILABLE_RAM_EXISTING_SERVICES_MAY_SLOW\n'
fi
if [ "$disk" -lt 2097152 ]; then
  printf 'PILOT_WARNING_LOW_DOCKER_DISK_EXISTING_SERVICES_MAY_BE_AFFECTED\n'
fi
preexisting_ids="$(docker ps -q --no-trunc | sort)"
if ss -H -lnt '( sport = :18081 )' | grep -q .; then fail "PORT_18081_IN_USE"; fi
if docker ps -a --format '{{.Names}}' | grep -q "^$project-"; then fail "PILOT_CONTAINER_EXISTS"; fi
if docker volume ls --format '{{.Name}}' | grep -q "^$project"_ ; then fail "PILOT_VOLUME_EXISTS"; fi
printf 'PILOT_COMPATIBILITY_PREFLIGHT_PASS\n'

pilot_started=0
stage="$(mktemp -d /tmp/s3-web-pilot.XXXXXXXX)"
# Roll back only THIS pilot container if any subsequent gate fails.
cleanup_pilot() {
  result=$?
  trap - EXIT
  if [ "$result" -ne 0 ] && [ "$pilot_started" -eq 1 ]; then
    (cd "$target" && docker compose -f compose.yaml -f compose.pilot.yaml down >/dev/null 2>&1) || true
    printf 'PILOT_NEW_CONTAINER_STOPPED_ON_FAILED_GATE\n'
  fi
  rm -rf "$stage"
  exit "$result"
}
trap cleanup_pilot EXIT
url="https://raw.githubusercontent.com/Jackyhuang83/s3-voice-web/$commit/deploy/openwebui"
curl --fail --silent --show-error --location --retry 2 --proto '=https' \
  "$url/compose.yaml" -o "$stage/compose.yaml"
curl --fail --silent --show-error --location --retry 2 --proto '=https' \
  "$url/compose.pilot.yaml" -o "$stage/compose.pilot.yaml"
[ "$(git hash-object "$stage/compose.yaml")" = "4f143ede38480b43ea9e9e8a4bc4e5cac8e0e265" ] ||
  fail "OFFICIAL_COMPOSE_HASH_MISMATCH"
[ "$(git hash-object "$stage/compose.pilot.yaml")" = "d4a3d4d9b22e8f1df8fb87c8341b8feeeee0dae1" ] ||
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
pilot_started=1
docker compose -f compose.yaml -f compose.pilot.yaml up -d --no-build >/dev/null ||
  fail "OFFICIAL_CONTAINER_START_FAILED"
ready=0
for n in $(seq 1 90); do
  if curl --silent --fail --max-time 4 --noproxy '*' \
    http://127.0.0.1:18081/health >/dev/null; then ready=1; break; fi
  sleep 4
done
[ "$ready" -eq 1 ] || fail "OFFICIAL_CONTAINER_HEALTH_FAILED"
# Short settle period prevents accepting only the first healthy response.
sleep 12
mem_after="$(awk '/^MemAvailable:/ {print $2; exit}' /proc/meminfo)"
swap_after="$(awk '/^SwapFree:/ {print $2; exit}' /proc/meminfo)"
# Report host resource use after startup without false cgroup/Swap admission failures.
printf 'PILOT_POST_START_RAM_AVAILABLE_MIB=%s\n' "$((mem_after / 1024))"
printf 'PILOT_POST_START_SWAP_FREE_MIB=%s\n' "$((swap_after / 1024))"
if [ "$mem_after" -lt 262144 ]; then
  printf 'PILOT_WARNING_POST_START_LOW_RAM\n'
fi
if [ -n "$preexisting_ids" ]; then
  while IFS= read -r old_id; do
    [ -n "$old_id" ] || continue
    [ "$(docker inspect -f '{{.State.Running}}' "$old_id" 2>/dev/null)" = "true" ] ||
      fail "PREEXISTING_RUNNING_CONTAINER_CHANGED"
  done <<< "$preexisting_ids"
fi
printf 'PILOT_EXISTING_RUNNING_CONTAINERS_PRESERVED_PASS\n'
printf 'PILOT_OPENWEBUI_HEALTH_PASS\n'
printf 'PILOT_LOCAL_PORT_ONLY_127.0.0.1_18081_PASS\n'
printf 'PILOT_STABLE_WEBSITE_AND_XIAOZHI_UNCHANGED\n'
printf 'PILOT_ADMIN_PASSWORD_STORED_LOCALLY_NOT_PRINTED\n'
printf 'PILOT_REAL_MODEL_AND_VOICE_ACCEPTANCE_PENDING\n'
S3_WEB
```

## 安全与验收范围

- **完全移除我之前人为设置的 RAM、Swap、cgroup v2 和 10 GiB 磁盘空间准入门槛。** 脚本只显示当前 RAM/Swap/Docker 存储剩余量和过低时的风险提示，不因缺少 `memory.swap.max` 而停止。Docker 如果真实无法运行则以其自身报错为准；低资源 VPS 使用 Swap 可能导致现有语音服务变慢。不会新建 Swap 文件或修改系统参数。
- **自动保护旧服务**：启动后只读报告 RAM/Swap 使用情况并检查原有运行中的 Docker 容器仍然处于 Running；若实例启动或存活检查失败、发现旧容器停止，则只停止本次创建的隔离实例，保留其配置/数据卷以便核对。无法保证旧服务性能不受影响，因此观察到显著卡顿时应主动停止 pilot。
- Compose 的唯一新增部署配置是独立测试实例的 127.0.0.1:18081 回环端口、**不设置任何 Docker RAM/Swap/pids 限额**（兼容没有 cgroup Swap controller 的 VPS），保留上游原生 Responses API 模式。不公开服务端口、不修改旧 Caddy/Cloudflare Tunnel/Access，也不加入任何自写搜索、识图或语音功能。
- API Key 只保存在 VPS 上新目录的 .env.private，权限 600；独立管理员是 pilot.owner@example.com，随机密码仅保存在 /opt/s3-voice-openwebui-pilot/admin-password.txt，权限 600。**脚本不会打印这两项秘密**。
- 兼容性检查、官方镜像启动以及本地 /health 是自动验收；只能证明独立实例正常，不等于模型真实回复、图片理解、新闻引用、浏览器麦克风或正式网站切换已经通过。
- 如果配置中的模型网关没有可发现的 /models 列表，可在 Open WebUI 官方 Connections 里设置 Model IDs；本部署没有自制 API 兼容代理。上游 v0.13.5 官方源码支持 `OPENAI_API_CONFIGS` 的 `api_type=responses`。

## 访问与回退

新实例不对公网开放。Mac 本地如需打开，使用 SSH 本地端口转发 `ssh -L 18081:127.0.0.1:18081 root@YOUR_VPS_IP`，然后访问 `http://127.0.0.1:18081`。这不是正式域名切换。

仅停止这个独立测试实例的命令：

```bash
cd /opt/s3-voice-openwebui-pilot && docker compose -f compose.yaml -f compose.pilot.yaml down
```

停止命令不会删除数据卷，**不要添加 `-v` 或对原有生产 Compose 执行此操作**。

如果需要反馈，只粘贴最后的 `PILOT_...` 状态行。不要发 API Key、管理员密码、models.json 或全量 Docker 环境。历史旧网页及设备语音服务全部保持原样。

GDGS：P3-1 是零权重的 VPS 兼容性修复 PR，下一项 P3-2（20%）仍须真实的生产模型及入口验收；GitHub CI 不等于生产验收。
## 已部署实例与配置一致性（2026-11-29）

已在 VPS 实测：管理员登录、Open WebUI 连接配置持久化、四模型列表、上游及 WebUI Responses/Chat 转发 HTTP 200、DDGS 搜索三条实际 HTTPS 结果、图片上传/清理 PASS。生产实例已在本地通过官方管理 API 切换 `https://opt.vpsnat.com/v1`，无需对正在运行的 pilot 重复执行上述首次安装命令。模型正文/图片理解、真正带引用的聊天、iPhone Safari 语音及 Cloudflare Access 正式入口仍须验收，不能以 HTTP 200 代替。见 [P3-2 验收记录](P3-2-LIVE-ACCEPTANCE.md)。
