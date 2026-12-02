#!/bin/sh
# Start the local score metrics proxy (scripts/dev_score_metrics.py) on 127.0.0.1.
# It shares the workbench virtual environment, so run scripts/start_workbench.sh first on a new machine.
set -e
cd "$(dirname "$0")/.."
PYTHON="${WORKBENCH_VENV:-$HOME/Library/Caches/puyadao-workbench/venv}/bin/python"
if [ ! -x "$PYTHON" ]; then
  printf '错误：找不到工作台的 Python 环境（%s）。请先运行 scripts/start_workbench.sh。\n' "$PYTHON" >&2
  exit 127
fi
# The workbench requirements do not include SQLAlchemy.
if ! "$PYTHON" -c 'import sqlalchemy; assert sqlalchemy.__version__.startswith("2.")' 2>/dev/null; then
  "$PYTHON" -m pip install 'SQLAlchemy>=2.0,<3'
fi
exec "$PYTHON" scripts/dev_score_metrics.py --port "${SCORE_METRICS_PORT:-8029}"
