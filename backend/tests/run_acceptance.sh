#!/usr/bin/env bash
# 一键运行王家候补转正 HTTP 验收：用独立临时数据库启动后端 -> 跑验收脚本 -> 清理。
# 用法：bash tests/run_acceptance.sh
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BACKEND_DIR"

PYTHON=".venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="$(command -v python3)"
UVICORN=".venv/bin/uvicorn"
[ -x "$UVICORN" ] || UVICORN="$PYTHON -m uvicorn"

DB_FILE="$(mktemp /tmp/wang-accept-XXXXXX.sqlite3)"
export WORKBENCH_DB="$DB_FILE"
export BASE_URL="${BASE_URL:-http://127.0.0.1:8011}"
PORT="${BASE_URL##*:}"

cleanup() {
  if [ -n "${SERVER_PID:-}" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -f "$DB_FILE"
}
trap cleanup EXIT

echo "[acceptance] 启动后端（WORKBENCH_DB=$DB_FILE, PORT=$PORT）"
# shellcheck disable=SC2086
$UVICORN app.main:app --host 127.0.0.1 --port "$PORT" >/tmp/wang-accept-server.log 2>&1 &
SERVER_PID=$!

for i in $(seq 1 60); do
  if curl -fsS "$BASE_URL/api/health" >/dev/null 2>&1; then
    echo "[acceptance] 后端就绪"
    break
  fi
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "[acceptance] 后端启动失败，日志：" >&2
    cat /tmp/wang-accept-server.log >&2 || true
    exit 1
  fi
  sleep 0.5
done

curl -fsS "$BASE_URL/api/health" >/dev/null || {
  echo "[acceptance] 健康检查超时，日志：" >&2
  cat /tmp/wang-accept-server.log >&2 || true
  exit 1
}

set +e
"$PYTHON" tests/acceptance_wang.py
RESULT=$?
set -e

if [ "$RESULT" -ne 0 ]; then
  echo "[acceptance] 验收失败，后端日志尾部：" >&2
  tail -n 80 /tmp/wang-accept-server.log >&2 || true
fi
exit "$RESULT"
