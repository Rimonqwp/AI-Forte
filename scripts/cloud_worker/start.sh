#!/bin/bash
# Start the MuScriptor worker in the background, restarting it if it stops.
# Listens on 127.0.0.1:8011 only; the Mac workbench reaches it through an SSH tunnel.
# Run at every boot from /etc/autodl.sh (AutoDL runs that file when the instance starts).
H="${PUYADAO_HOME:-/root/autodl-tmp/puyadao}"
if pgrep -f 'workbench[.]gpu_worker' >/dev/null; then
  echo "worker already running"
  exit 0
fi
cd "$H/app" || exit 1
export GPU_WORKER_HOME="$H" GPU_WORKER_BIND=127.0.0.1 GPU_WORKER_ANNOUNCE="$H/announce.json" \
       MUSCRIPTOR_WEIGHTS="$H/models/muscriptor-large.safetensors" PYTHONUNBUFFERED=1
setsid nohup bash -c 'while true; do "$1/venv/bin/python" -m workbench.gpu_worker; echo "$(date) worker exited ($?), restarting in 10 s"; sleep 10; done' \
  _ "$H" >> "$H/worker.log" 2>&1 < /dev/null &
echo "worker started, log: $H/worker.log"
