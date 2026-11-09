#!/bin/sh
# Start the local transcription workbench API on 127.0.0.1:8010.
# The virtual environment lives on the local disk: venv symlinks do not work on the network share,
# and torch imports much faster from a local disk.
set -e
cd "$(dirname "$0")/.."
VENV="${WORKBENCH_VENV:-$HOME/Library/Caches/puyadao-workbench/venv}"
if [ ! -x "$VENV/bin/python" ]; then
  PYTHON="${WORKBENCH_PYTHON:-python3.12}"
  "$PYTHON" -m venv "$VENV"
  "$VENV/bin/pip" install --upgrade pip
  "$VENV/bin/pip" install -r requirements-workbench.txt
fi
exec "$VENV/bin/python" -m uvicorn workbench.main:app --host 127.0.0.1 --port "${WORKBENCH_PORT:-8010}"
