#!/bin/zsh
# 双击此文件即可启动整个谱芽岛网站项目：
# 1. 本地转谱工作台后端（workbench，默认端口 8010）
# 2. 本机曲谱统计服务（仅当 classroom/.env.local 配置了 PUYADAO_SCORE_METRICS_PROXY 时）
# 3. 网站前端开发服务器（classroom / Vite，默认端口 5173）
# 启动完成后会自动在默认浏览器中打开网站；按 Ctrl+C 或关闭此窗口即可停止服务。

set -u

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR" || exit 1

# 补齐常用命令行路径，避免从 Finder 双击启动时找不到 node / npm / gcloud
for dir in \
  "$HOME/google-cloud-sdk/bin" \
  "$HOME/.local/bin" \
  "/opt/homebrew/bin" \
  "/usr/local/bin"
do
  if [ -d "$dir" ] && [[ ":$PATH:" != *":$dir:"* ]]; then
    export PATH="$dir:$PATH"
  fi
done

WORKBENCH_PORT="${WORKBENCH_PORT:-8010}"
WEB_PORT="${WEB_PORT:-5173}"
export WORKBENCH_PORT
export WORKBENCH_API_PROXY="http://127.0.0.1:${WORKBENCH_PORT}"

WORKBENCH_PID=""
METRICS_PID=""
WEB_PID=""
OPENER_PID=""

pause_on_error() {
  echo ""
  read -r "?启动失败，按回车键关闭窗口..."
}

cleanup() {
  trap - EXIT INT TERM HUP
  echo ""
  echo "正在停止网站服务..."
  for pid in "$OPENER_PID" "$WEB_PID" "$METRICS_PID" "$WORKBENCH_PID"; do
    if [ -n "$pid" ]; then
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
  echo "已停止所有由本窗口启动的服务。"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

workbench_ready() {
  curl -fsS --connect-timeout 1 --max-time 2 "http://127.0.0.1:${WORKBENCH_PORT}/api/workbench/health" >/dev/null 2>&1
}

# 正在运行的后端启动之后，workbench 的代码有没有改过。改过的话它仍在跑旧代码，新功能不会出现。
workbench_pid() {
  local pid
  for pid in $(lsof -nP -tiTCP:"$WORKBENCH_PORT" -sTCP:LISTEN 2>/dev/null); do
    if [[ "$(ps -o command= -p "$pid" 2>/dev/null)" == *"uvicorn workbench.main:app"* ]]; then
      echo "$pid"
      return 0
    fi
  done
  return 1
}

workbench_outdated() {
  local pid started newest
  pid="$(workbench_pid)" || return 1
  started="$(LC_ALL=C date -j -f '%a %b %d %T %Y' "$(LC_ALL=C ps -o lstart= -p "$pid" | xargs)" +%s 2>/dev/null)" || return 1
  newest="$(find "$ROOT_DIR/workbench" -name '*.py' ! -name '._*' -exec stat -f %m {} + 2>/dev/null | sort -n | tail -n 1)"
  [ -n "$newest" ] && (( newest > started ))
}

# 查不到任务列表时当作有任务，不去停它。
workbench_busy() {
  local list
  list="$(curl -fsS --max-time 20 "http://127.0.0.1:${WORKBENCH_PORT}/api/workbench/jobs?limit=200" 2>/dev/null)" || return 0
  [[ "$list" =~ '"state": ?"(running|queued)"' ]]
}

stop_workbench() {
  local pid
  pid="$(workbench_pid)" || return 1
  kill -TERM "$pid" 2>/dev/null || return 1
  for _ in {1..60}; do
    kill -0 "$pid" 2>/dev/null || return 0
    sleep 0.5
  done
  return 1
}

metrics_ready() {
  curl -fsS --connect-timeout 1 --max-time 2 "${METRICS_URL}/health" >/dev/null 2>&1
}

echo "=========================================="
echo "  谱芽岛网站 · 一键启动脚本"
echo "  项目目录: $ROOT_DIR"
echo "=========================================="
echo ""

if ! command -v node >/dev/null 2>&1; then
  echo "错误：未找到 node，请先安装 Node.js。" >&2
  pause_on_error
  exit 1
fi

# 1. 启动本地转谱工作台后端 (127.0.0.1:8010)
if workbench_ready && workbench_outdated; then
  if workbench_busy; then
    echo "提示：正在运行的转谱后端还是旧代码，但有任务在转换，暂不重启。任务完成后请再次打开此文件。"
  elif echo "[1/3] 正在运行的转谱后端还是旧代码，先停止它再启动新的……"; ! stop_workbench; then
    echo "警告：旧的转谱后端没有停下来，请关闭之前的启动窗口后再次打开此文件。" >&2
  fi
fi
if workbench_ready; then
  echo "[1/3] 转谱工作台后端已在 http://127.0.0.1:${WORKBENCH_PORT} 运行，直接复用。"
else
  echo "[1/3] 正在启动转谱工作台后端 (http://127.0.0.1:${WORKBENCH_PORT})..."
  /bin/sh "$ROOT_DIR/scripts/start_workbench.sh" &
  WORKBENCH_PID=$!
  echo "      正在等待后端就绪，首次安装依赖可能需要几分钟。"
  until workbench_ready; do
    if ! kill -0 "$WORKBENCH_PID" 2>/dev/null; then
      if wait "$WORKBENCH_PID"; then
        STATUS=1
      else
        STATUS=$?
      fi
      WORKBENCH_PID=""
      echo "错误：转谱工作台后端未通过启动检查（退出码 $STATUS）。请查看上方的后端日志。" >&2
      pause_on_error
      exit "$STATUS"
    fi
    sleep 0.5
  done
  echo "      转谱工作台后端已就绪。"
fi

# 2. 启动本机曲谱统计服务：前端会把曲库请求转发给它，不启动则曲库接口全部报 ECONNREFUSED
METRICS_URL="${PUYADAO_SCORE_METRICS_PROXY-$(sed -n 's/^PUYADAO_SCORE_METRICS_PROXY=//p' "$ROOT_DIR/classroom/.env.local" 2>/dev/null | tail -n 1 | tr -d '\r"'"' "'')}"
METRICS_URL="${METRICS_URL%/}"
if [[ ! "$METRICS_URL" =~ '^http://(127\.0\.0\.1|localhost):([0-9]+)$' ]]; then
  echo "[2/3] 未配置本机曲谱统计服务，跳过。"
elif metrics_ready; then
  echo "[2/3] 本机曲谱统计服务已在 ${METRICS_URL} 运行，直接复用。"
else
  echo "[2/3] 正在启动本机曲谱统计服务 (${METRICS_URL})..."
  SCORE_METRICS_PORT="${match[2]}" /bin/sh "$ROOT_DIR/scripts/start_score_metrics.sh" &
  METRICS_PID=$!
  until metrics_ready; do
    if ! kill -0 "$METRICS_PID" 2>/dev/null; then
      METRICS_PID=""
      # 空值会覆盖 .env.local，让前端直接读取线上曲库
      export PUYADAO_SCORE_METRICS_PROXY=""
      echo "警告：本机曲谱统计服务启动失败，请查看上方日志。本次改为直接读取线上曲库，练习次数和评分不可用。" >&2
      break
    fi
    sleep 0.5
  done
  if [ -n "$METRICS_PID" ]; then
    echo "      本机曲谱统计服务已就绪。"
  fi
fi

# 3. 检查前端依赖并启动 Vite 前端 (http://localhost:5173)
if [ ! -d "$ROOT_DIR/classroom/node_modules" ]; then
  echo "未检测到 classroom/node_modules，正在安装前端依赖..."
  (cd "$ROOT_DIR/classroom" && npm install) || {
    echo "错误：前端依赖安装失败。" >&2
    pause_on_error
    exit 1
  }
fi

if curl -fsS "http://127.0.0.1:${WEB_PORT}" >/dev/null 2>&1; then
  echo "[3/3] 网站前端已在 http://localhost:${WEB_PORT} 运行，正在打开浏览器..."
  open "http://localhost:${WEB_PORT}"
  if [ -n "$WORKBENCH_PID$METRICS_PID" ]; then
    echo ""
    echo "服务运行中。按 Ctrl+C 或关闭此窗口即可停止后端服务。"
    wait
  else
    echo ""
    echo "前后端服务均已在运行中，无需重复启动。"
    read -r "?按回车键关闭窗口..."
  fi
  exit 0
fi

# 后台等待前端就绪后自动打开浏览器
(
  for _ in {1..60}; do
    if curl -fsS "http://127.0.0.1:${WEB_PORT}" >/dev/null 2>&1; then
      open "http://localhost:${WEB_PORT}"
      exit 0
    fi
    sleep 0.5
  done
) &
OPENER_PID=$!

echo "[3/3] 正在启动网站前端 (http://localhost:${WEB_PORT})..."
echo "      就绪后将自动在浏览器打开；按 Ctrl+C 或关闭此窗口即可停止全部服务。"
echo ""

(
  cd "$ROOT_DIR/classroom" || exit 1
  if [ -f "./node_modules/vite/bin/vite.js" ]; then
    exec node ./node_modules/vite/bin/vite.js --port "$WEB_PORT"
  else
    exec npm run dev -- --port "$WEB_PORT"
  fi
) &
WEB_PID=$!

wait "$WEB_PID"
STATUS=$?
if [ "$STATUS" -ne 0 ]; then
  pause_on_error
  exit "$STATUS"
fi
