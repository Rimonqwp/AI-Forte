#!/bin/bash
# Run on the Mac: download the MuScriptor large weights straight onto the cloud server, then start its worker.
#   bash scripts/cloud_worker/fetch_weights.sh root@connect.westc.seetacloud.com:43809
# The weights repo on Hugging Face is gated, so this asks for a Hugging Face read token of an account that has
# accepted the model's terms (https://huggingface.co/settings/tokens). The token is typed without echo, goes to
# the server through ssh's stdin and is kept there only in memory (/dev/shm) until the download ends.
# huggingface.co is blocked from AutoDL, so the server downloads from hf-mirror.com, then checks the SHA-256.
set -e
SPEC="${1:?用法: bash scripts/cloud_worker/fetch_weights.sh root@主机:端口}"
TARGET="$SPEC"; PORT=22
[[ "$SPEC" =~ ^(.+):([0-9]+)$ ]] && TARGET="${BASH_REMATCH[1]}" PORT="${BASH_REMATCH[2]}"
KEY="${WORKBENCH_CLOUD_KEY:-$HOME/.ssh/puyadao_cloud}"; KEY="${KEY/#\~/$HOME}"
H="${PUYADAO_HOME:-/root/puyadao}"
read -rsp "Hugging Face token（hf_ 开头，输入时不显示）: " T; echo
[ -n "$T" ] || { echo "没有输入 token"; exit 1; }

REMOTE='set -e
umask 077; A=/dev/shm/puyadao-hf.$$; trap "rm -f $A" EXIT
printf "Authorization: Bearer %s" "$(cat)" > $A
H='"$H"'; D=$H/models; mkdir -p $D; cd $D
WANT=ac4eb6ea87dfc26b6ca6b954c6b967ab87ad4c7d08e078b25214f13ed051f397
B=${HF_ENDPOINT:-https://hf-mirror.com}/MuScriptor/muscriptor-large/resolve/main
if [ -f muscriptor-large.safetensors ] && [ "$(sha256sum muscriptor-large.safetensors | cut -c1-64)" = $WANT ]; then
  echo "服务器上已有正确的权重"
else
  code=$(curl -s -o /dev/null -H @$A -w "%{http_code}" $B/config.json)
  [ "$code" = 200 ] || { echo "Hugging Face 拒绝访问（HTTP $code）：token 无效，或这个账号还没在模型页面同意使用条款"; exit 2; }
  for i in 1 2 3 4 5; do
    curl -fL --progress-bar -C - --retry 3 -H @$A -o muscriptor-large.safetensors.part $B/model.safetensors && break
    echo "下载中断，5 秒后续传（第 $i 次）"; sleep 5
  done
  echo "正在校验 SHA-256…"
  [ "$(sha256sum muscriptor-large.safetensors.part | cut -c1-64)" = $WANT ] || { echo "校验不一致，已删除不完整的文件"; rm -f muscriptor-large.safetensors.part; exit 3; }
  mv muscriptor-large.safetensors.part muscriptor-large.safetensors
  echo "权重下载完成并校验通过"
fi
rm -f $A
[ -x $H/venv/bin/python ] || { echo "Python 环境还没装好：先在服务器上运行 bash $H/install.sh"; exit 4; }
PUYADAO_HOME=$H bash $H/start.sh'

printf %s "$T" | ssh -i "$KEY" -p "$PORT" -o ServerAliveInterval=30 "$TARGET" "$REMOTE"
