#!/bin/bash
# Copy to /etc/autodl.sh: AutoDL runs it at every instance start (see /init/bin/customer.cmd.sh).
# 谱芽岛 MuScriptor transcription worker. /root/puyadao is the current place; /root/autodl-tmp/puyadao is
# where the first server kept it.
for h in /root/puyadao /root/autodl-tmp/puyadao; do
  if [ -x "$h/venv/bin/python" ] && [ -f "$h/start.sh" ]; then
    PUYADAO_HOME="$h" bash "$h/start.sh"
    break
  fi
done
