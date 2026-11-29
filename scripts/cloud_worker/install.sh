#!/bin/bash
# Build the MuScriptor worker environment on a rented Linux GPU server (tested on AutoDL, Ubuntu 22.04).
# Expects the code in $H/app (workbench/gpu_worker.py, transcribe_runner.py) and the weights in $H/models.
# $H is on the system disk so that an AutoDL image of this instance carries the code, venv and weights to
# a new instance (images do not include the data disk /root/autodl-tmp).
set -e
H="${PUYADAO_HOME:-/root/puyadao}"
PY="${PUYADAO_PYTHON:-/root/miniconda3/bin/python3.12}"
cd "$H"
[ -x venv/bin/python ] || "$PY" -m venv venv
# PyPI's Linux build of torch 2.15.0 is the CUDA 13.2 build (same as the cu132 index), and the server's
# PyPI mirror is far faster than download.pytorch.org from inside China.
venv/bin/pip install --progress-bar off torch==2.15.0 torchaudio==2.11.1
venv/bin/pip install --progress-bar off -r app/requirements-gpu-worker.txt
venv/bin/python -c "import torch, muscriptor; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0))"
echo INSTALL_OK
