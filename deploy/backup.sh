#!/usr/bin/env bash
# ============================================================================
# 万能通知 Universal Notice · SQLite 在线热备份
#
# 用法：
#   bash deploy/backup.sh [DB_PATH] [DEST_DIR]
#   默认：DB_PATH=/data/unotify.db（Docker 容器内路径；裸机请传 /var/lib/unotify/unotify.db）
#         DEST_DIR=/var/backups/unotify
#
# 原理：用 python3 的 sqlite3.Connection.backup() 做在线备份（WAL 模式下也安全，不会拿到半写状态的库）。
# 命名：unotify-YYYYmmdd-HHMMSS.db；备份完成后自动清理 DEST_DIR 中超过 14 天的同名备份。
# 退出码：0 成功；1 参数/源库错误；2 python3 备份失败。
#
# 典型用法：
#   裸机：  bash deploy/backup.sh /var/lib/unotify/unotify.db /var/backups/unotify   （cron 每天跑，见 docs/03 §4.2）
#   Docker：镜像里没有 deploy/ 目录，用 docker compose exec server python -c "..." 在容器内做热备份再 docker cp 出来，
#           或直接备份命名卷（见 docs/03 §4.3）。
# ============================================================================
set -euo pipefail

DB_PATH="${1:-/data/unotify.db}"
DEST_DIR="${2:-/var/backups/unotify}"
KEEP_DAYS=14

if [ ! -f "${DB_PATH}" ]; then
  echo "错误：找不到数据库文件 ${DB_PATH}" >&2
  echo "用法：bash deploy/backup.sh [DB_PATH] [DEST_DIR]" >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：需要 python3 才能执行 SQLite 在线备份" >&2
  exit 2
fi

mkdir -p "${DEST_DIR}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="${DEST_DIR%/}/unotify-${STAMP}.db"

# 用 sqlite3.Connection.backup() 做在线备份（源库以只读 URI 打开，备份过程中不影响服务写入）
if ! python3 - "${DB_PATH}" "${OUT}" <<'PY'
import sqlite3
import sys

src_path, out_path = sys.argv[1], sys.argv[2]
# mode=ro：只读打开源库（不会创建 -wal/-shm 以外的东西）；backup() 会复制一致快照（含 WAL 中未 checkpoint 的页）
src = sqlite3.connect("file:%s?mode=ro" % src_path.replace("?", "%3F").replace("#", "%23"), uri=True, timeout=30)
try:
    dst = sqlite3.connect(out_path)
    try:
        src.backup(dst)          # pages=-1：一次拷完整个库
        dst.commit()
        # 快速校验备份可读
        row = dst.execute("PRAGMA integrity_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise SystemExit("integrity_check 失败: %r" % (row,))
    finally:
        dst.close()
finally:
    src.close()
PY
then
  echo "错误：备份失败（${DB_PATH} -> ${OUT}）" >&2
  rm -f "${OUT}"
  exit 2
fi

chmod 600 "${OUT}" 2>/dev/null || true
SIZE="$(du -h "${OUT}" | cut -f1)"
echo "备份完成：${OUT}（${SIZE}）"

# 清理超过 KEEP_DAYS 天的旧备份（只匹配本脚本生成的文件名）
if [ "${KEEP_DAYS}" -gt 0 ]; then
  find "${DEST_DIR}" -maxdepth 1 -type f -name 'unotify-*.db' -mtime +$((KEEP_DAYS - 1)) -print -delete 2>/dev/null || true
fi

echo "当前保留的备份（最多 ${KEEP_DAYS} 天）："
ls -lh "${DEST_DIR}" 2>/dev/null | grep -E 'unotify-.*\.db$' || echo "  （无）"
