#!/bin/sh
# Start the local transcription workbench API on 127.0.0.1:8010.
# The virtual environment lives on the local disk: venv symlinks do not work on the network share,
# and torch imports much faster from a local disk.
set -e
cd "$(dirname "$0")/.."
VENV="${WORKBENCH_VENV:-$HOME/Library/Caches/puyadao-workbench/venv}"
if [ ! -x "$VENV/bin/python" ]; then
  PYTHON="${WORKBENCH_PYTHON:-python3.12}"
  if [ -z "${WORKBENCH_PYTHON:-}" ] && ! command -v "$PYTHON" >/dev/null 2>&1; then
    UV_PYTHON_ROOT="${UV_PYTHON_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/uv/python}"
    for candidate in "$UV_PYTHON_ROOT"/cpython-3.12*/bin/python3.12; do
      if [ -x "$candidate" ]; then
        PYTHON="$candidate"
        break
      fi
    done
  fi
  if ! command -v "$PYTHON" >/dev/null 2>&1; then
    printf '错误：找不到工作台所需的 Python（%s）。请安装 Python 3.12，或通过 WORKBENCH_PYTHON 指定路径。\n' "$PYTHON" >&2
    exit 127
  fi
  "$PYTHON" -m venv "$VENV"
  "$VENV/bin/pip" install --upgrade pip
  "$VENV/bin/pip" install -r requirements-workbench.txt
elif ! "$VENV/bin/python" -c 'from importlib.metadata import version; assert version("dettato") == "2.0.0" and version("onnxruntime") == "1.32.0"' 2>/dev/null; then
  "$VENV/bin/pip" install -r requirements-workbench.txt
elif ! "$VENV/bin/python" -c 'from google.oauth2 import id_token; import uvicorn' 2>/dev/null; then
  "$VENV/bin/python" -m pip install -r requirements-workbench.txt
fi
exec "$VENV/bin/python" -m uvicorn workbench.main:app --host 127.0.0.1 --port "${WORKBENCH_PORT:-8010}"
