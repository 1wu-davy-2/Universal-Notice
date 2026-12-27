#!/usr/bin/env bash
# ============================================================================
# 万能通知 Universal Notice · 一键部署脚本（Linux / macOS，Docker Compose v2）
#
# 用法：
#   bash deploy/install.sh                 # 拉 GHCR 镜像部署
#   bash deploy/install.sh --build         # 从本地源码构建镜像 universal-notice:local
#   bash deploy/install.sh --dir /opt/unotify-deploy   # 指定部署目录（默认 ./universal-notice-deploy）
#
# 模式选择（由 .env 里的 UNOTIFY_DOMAIN 决定，也可先导出环境变量）：
#   - UNOTIFY_DOMAIN 非空 → deploy/docker-compose.ghcr.yml（server + Caddy，自动 HTTPS）
#   - UNOTIFY_DOMAIN 为空 → deploy/docker-compose.http.yml（单容器，直接暴露 8080）
#
# 产物：部署目录下的 .env（含随机管理员密码，权限 600）；数据落在命名卷 unotify-data。
# 退出码：0 成功；1 环境/依赖/就绪检查失败；2 参数错误。
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

BUILD_LOCAL=0
DEPLOY_DIR=""
DOMAIN="${UNOTIFY_DOMAIN:-}"

usage() {
  cat <<'EOF'
用法：bash deploy/install.sh [--build] [--dir <部署目录>]

  --build            从仓库根 Dockerfile 本地构建镜像 universal-notice:local（默认拉 GHCR 镜像）
  --dir <目录>       部署目录（存放 .env；默认 当前目录/universal-notice-deploy）
  --help             显示本帮助

环境变量（可在执行前导出，或由生成的 .env 固化）：
  UNOTIFY_DOMAIN          非空走有域名 + Caddy 的 HTTPS 模式；留空走单容器 HTTP 模式
  UNOTIFY_IMAGE           镜像地址（默认 ghcr.io/1wu-davy-2/universal-notice:latest；--build 时为 universal-notice:local）
  UNOTIFY_ADMIN_PASSWORD  管理员密码（留空则随机生成 16 位并写入 .env）
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --build)
      BUILD_LOCAL=1
      shift
      ;;
    --dir)
      DEPLOY_DIR="${2:-}"
      if [ -z "${DEPLOY_DIR}" ]; then
        echo "错误：--dir 需要一个目录参数" >&2
        exit 2
      fi
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "错误：未知参数 $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

DEPLOY_DIR="${DEPLOY_DIR:-$PWD/universal-notice-deploy}"
ENV_FILE="${DEPLOY_DIR}/.env"

# ---------- 1. 依赖检查 ----------
if ! command -v docker >/dev/null 2>&1; then
  echo "错误：未找到 docker，请先安装 Docker Engine 24+ 与 compose v2 插件。" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "错误：未找到 docker compose v2 插件（`docker compose version` 失败）。" >&2
  echo "      请安装 docker-compose-plugin，或升级 Docker Engine。" >&2
  exit 1
fi

# ---------- 2. 生成随机密码 ----------
gen_password() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 16
  else
    tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 16
  fi
}

# ---------- 3. 写入 .env（不存在才生成；已存在则保留原配置） ----------
mkdir -p "${DEPLOY_DIR}"
if [ ! -f "${ENV_FILE}" ]; then
  ADMIN_PASSWORD="${UNOTIFY_ADMIN_PASSWORD:-$(gen_password)}"
  if [ "${BUILD_LOCAL}" = "1" ]; then
    IMAGE="universal-notice:local"
  else
    IMAGE="${UNOTIFY_IMAGE:-ghcr.io/1wu-davy-2/universal-notice:latest}"
  fi
  cat > "${ENV_FILE}" <<EOF
UNOTIFY_DOMAIN=${DOMAIN}
UNOTIFY_ADMIN_USERNAME=admin
UNOTIFY_ADMIN_PASSWORD=${ADMIN_PASSWORD}
UNOTIFY_IMAGE=${IMAGE}
UNOTIFY_RETENTION_DAYS=30
UNOTIFY_RATE_LIMIT_PER_MIN=60
UNOTIFY_MAX_BODY_BYTES=65536
UNOTIFY_CORS_ORIGINS=*
UNOTIFY_PUBLIC_BASE_URL=
EOF
  chmod 600 "${ENV_FILE}" 2>/dev/null || true
  echo "==> 已生成 ${ENV_FILE}（管理员密码为随机强密码，见文件内 UNOTIFY_ADMIN_PASSWORD）"
fi

# 加载 .env 到当前环境（不覆盖已导出的同名变量）
set -a
# shellcheck disable=SC1090
. "${ENV_FILE}"
set +a

# ---------- 4. 选择 compose 文件 ----------
if [ -n "${UNOTIFY_DOMAIN:-}" ]; then
  COMPOSE_FILE="${REPO_ROOT}/deploy/docker-compose.ghcr.yml"
  BASE_URL="https://${UNOTIFY_DOMAIN}"
  HEALTH_URL="https://${UNOTIFY_DOMAIN}/healthz"
  READY_TIMEOUT=120
  MODE="HTTPS（Caddy 自动证书，域名 ${UNOTIFY_DOMAIN}）"
else
  COMPOSE_FILE="${REPO_ROOT}/deploy/docker-compose.http.yml"
  BASE_URL="http://127.0.0.1:8080"
  HEALTH_URL="http://127.0.0.1:8080/healthz"
  READY_TIMEOUT=60
  MODE="HTTP 单容器（http://127.0.0.1:8080，无域名/无证书）"
fi

COMPOSE="docker compose --env-file ${ENV_FILE} -p unotify -f ${COMPOSE_FILE}"

# ---------- 5. 可选：本地源码构建 ----------
if [ "${BUILD_LOCAL}" = "1" ]; then
  echo "==> 从源码构建镜像 universal-notice:local（上下文 ${REPO_ROOT}）"
  docker build -t universal-notice:local "${REPO_ROOT}"
fi

# ---------- 6. 启动 ----------
echo "==> 启动服务（模式：${MODE}）"
${COMPOSE} up -d

# ---------- 7. 等待健康检查就绪 ----------
echo "==> 等待服务就绪（${HEALTH_URL}，最长 ${READY_TIMEOUT}s）"
ready=0
for i in $(seq 1 "${READY_TIMEOUT}"); do
  if curl -fsS "${HEALTH_URL}" >/dev/null 2>&1; then
    echo "==> 服务就绪（${i}s）"
    ready=1
    break
  fi
  # HTTPS 模式下 Caddy 申请证书期间域名可能暂时不通；先看 server 容器是否已健康
  if [ "${UNOTIFY_DOMAIN:-}" != "" ]; then
    if docker inspect --format '{{.State.Health.Status}}' unotify-server-1 2>/dev/null | grep -q healthy; then
      echo "==> server 容器已健康（域名证书可能仍在签发，稍候访问 ${BASE_URL}）"
      ready=1
      break
    fi
  fi
  sleep 1
done

if [ "${ready}" != "1" ]; then
  echo "错误：服务在 ${READY_TIMEOUT}s 内未就绪，最近日志：" >&2
  ${COMPOSE} logs --tail=50 >&2 || true
  exit 1
fi

# ---------- 8. 输出访问信息与推送示例 ----------
ADMIN_PASSWORD="${UNOTIFY_ADMIN_PASSWORD:-}"
cat <<EOF

============================================================
万能通知 Universal Notice 部署完成
访问地址：${BASE_URL}
管理员账号：${UNOTIFY_ADMIN_USERNAME:-admin}
管理员密码：${ADMIN_PASSWORD}
（若上面密码为空：查看启动日志里的 INITIAL ADMIN PASSWORD：
  ${COMPOSE} logs server | grep "INITIAL ADMIN PASSWORD"）

推送测试（依次执行，把 <...> 替换为实际值）：

# 1) 登录，拿会话 Token（响应 JSON 里的 token 字段，un_ 开头）
curl -s -X POST ${BASE_URL}/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"${UNOTIFY_ADMIN_USERNAME:-admin}","password":"<管理员密码>"}'

# 2) 登录态创建来源（响应 JSON 里的 token 字段，uns_ 开头，仅显示一次）
curl -s -X POST ${BASE_URL}/api/v1/sources \
  -H "Authorization: Bearer <会话Token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"测试来源","slug":"test"}'

# 3) 用来源 Token 推送一条通知
curl -s -X POST ${BASE_URL}/api/v1/notify \
  -H "Authorization: Bearer uns_<来源Token>" \
  -H "Content-Type: application/json" \
  -d '{"title":"Hello","body":"万能通知部署成功","format":"text","priority":"high"}'

备份：备份命名卷 unotify-data（容器内 /data，含 SQLite unotify.db 与 WAL 文件）。
卸载：${COMPOSE} down   （加 -v 会一并删除数据卷，谨慎）
============================================================
EOF
