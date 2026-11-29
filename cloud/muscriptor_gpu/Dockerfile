# MuScriptor large on a Cloud Run GPU job (scripts/deploy_muscriptor_gpu.py builds and deploys it).
# PyPI's Linux torch 2.15.0 is the CUDA 13.2 build; it runs on Cloud Run's CUDA 13.0 driver through
# CUDA minor-version compatibility. The weights are not in the image: the job copies them from the bucket.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt /srv/
RUN pip install -r /srv/requirements.txt
# Bake Demucs' htdemucs (for the vocal pass) into the image instead of downloading it at every run.
RUN python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
WORKDIR /srv
COPY workbench/__init__.py workbench/transcribe_runner.py workbench/vocals.py workbench/cloud_job.py workbench/
CMD ["python", "-m", "workbench.cloud_job"]
