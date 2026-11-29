"""Deploy the MuScriptor RTX PRO 6000 Cloud Run job that the workbench's "Google Cloud" device uses.

    python scripts/deploy_muscriptor_gpu.py puyadao-75dd0 --write-env

A Cloud Run job only runs (and is only billed) while a song is being transcribed: the workbench starts one
execution per song and it exits when done. Creates, if missing: a private bucket (weights under models/,
per-song files under jobs/ deleted after 7 days), the job's own service account with access to that bucket
only, an Artifact Registry repository, the image (built by Cloud Build) and the job. Running it again
rebuilds the image and updates the job.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# float16 copy: half the 5.4 GB to download at every start (Cloud Run reads the bucket at ~50 MB/s, and that
# time is billed). The values equal what the Mac's MPS run uses; the job still computes like the other GPUs.
WEIGHTS_OBJECT = 'models/muscriptor-large-fp16.safetensors'
LOCAL_WEIGHTS = Path.home()/'Library'/'Caches'/'puyadao-workbench'/'models'/'muscriptor-large.safetensors'


def gcloud_command():
    found = os.environ.get('WORKBENCH_GCLOUD') or shutil.which('gcloud.cmd') or shutil.which('gcloud')
    home = Path.home()/'google-cloud-sdk'/'bin'/'gcloud'
    if not found and home.exists():
        found = str(home)
    if not found:
        raise SystemExit('先安装并登录 Google Cloud CLI（gcloud auth login）。')
    if 'CLOUDSDK_PYTHON' not in os.environ and sys.version_info >= (3, 10):
        os.environ['CLOUDSDK_PYTHON'] = sys.executable  # gcloud needs Python 3.10+; macOS ships 3.9.
    return found


def float16_copy(source, folder):
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file
    with safe_open(str(source), 'pt') as f:
        meta = f.metadata()
        tensors = {k: (t.half() if t.dtype == torch.float32 else t) for k in f.keys() for t in [f.get_tensor(k)]}
    target = Path(folder)/'muscriptor-large-fp16.safetensors'
    save_file(tensors, str(target), metadata=meta)
    return target


def main():
    p = argparse.ArgumentParser()
    p.add_argument('project')
    p.add_argument('--region', default='asia-southeast1', help='RTX PRO 6000: asia-southeast1, asia-south2, europe-west4, us-central1')
    p.add_argument('--job', default='muscriptor-gpu')
    p.add_argument('--weights', type=Path, default=LOCAL_WEIGHTS, help='model.safetensors; a float16 copy is uploaded when the bucket has none')
    p.add_argument('--skip-build', action='store_true', help='redeploy the job with the last image')
    p.add_argument('--write-env', action='store_true')
    args = p.parse_args()
    gcloud = gcloud_command()
    project, region = args.project, args.region

    def run(*cmd, capture=False, check=True):
        done = subprocess.run([gcloud, *cmd, '--project', project, '--quiet'], cwd=ROOT, capture_output=capture, text=True)
        if check and done.returncode:
            raise SystemExit(f'gcloud {" ".join(cmd[:3])} 失败（{done.returncode}）'+(f'：{done.stderr.strip()[-400:]}' if capture else ''))
        return done.stdout.strip() if capture else done.returncode

    bucket = f'{project}-muscriptor'
    account = f'muscriptor-job@{project}.iam.gserviceaccount.com'
    builder = f'projects/{project}/serviceAccounts/puyadao-build@{project}.iam.gserviceaccount.com'
    repository = f'{region}-docker.pkg.dev/{project}/muscriptor'
    image = f'{repository}/job:{time.strftime("%Y%m%d-%H%M%S")}'

    run('services', 'enable', 'run.googleapis.com', 'cloudbuild.googleapis.com', 'artifactregistry.googleapis.com', 'storage.googleapis.com')
    if run('storage', 'buckets', 'describe', f'gs://{bucket}', capture=True, check=False) == '':
        run('storage', 'buckets', 'create', f'gs://{bucket}', '--location', region, '--uniform-bucket-level-access', '--public-access-prevention')
    with tempfile.TemporaryDirectory() as tmp:
        lifecycle = Path(tmp)/'lifecycle.json'
        lifecycle.write_text(json.dumps({'rule': [{'action': {'type': 'Delete'}, 'condition': {'age': 7, 'matchesPrefix': ['jobs/']}}]}))
        run('storage', 'buckets', 'update', f'gs://{bucket}', '--lifecycle-file', str(lifecycle))
    if not run('storage', 'objects', 'describe', f'gs://{bucket}/{WEIGHTS_OBJECT}', '--format=value(size)', capture=True, check=False):
        if not args.weights.exists():
            raise SystemExit(f'桶里还没有权重，本机也找不到 {args.weights}：用 --weights 指定 model.safetensors')
        with tempfile.TemporaryDirectory() as tmp:
            half = float16_copy(args.weights, tmp)
            print(f'上传 float16 权重（{half.stat().st_size >> 20} MB）')
            run('storage', 'cp', str(half), f'gs://{bucket}/{WEIGHTS_OBJECT}')

    if run('iam', 'service-accounts', 'describe', account, capture=True, check=False) == '':
        run('iam', 'service-accounts', 'create', 'muscriptor-job', '--display-name', 'MuScriptor GPU job')
    run('storage', 'buckets', 'add-iam-policy-binding', f'gs://{bucket}', '--member', f'serviceAccount:{account}',
        '--role', 'roles/storage.objectAdmin', capture=True)

    if not args.skip_build:
        if run('artifacts', 'repositories', 'describe', 'muscriptor', '--location', region, capture=True, check=False) == '':
            run('artifacts', 'repositories', 'create', 'muscriptor', '--repository-format=docker', '--location', region)
        with tempfile.TemporaryDirectory() as tmp:
            context = Path(tmp)
            shutil.copy(ROOT/'cloud'/'muscriptor_gpu'/'Dockerfile', context)
            shutil.copy(ROOT/'cloud'/'muscriptor_gpu'/'requirements.txt', context)
            (context/'workbench').mkdir()
            for name in ('__init__.py', 'transcribe_runner.py', 'vocals.py', 'cloud_job.py'):
                shutil.copy(ROOT/'workbench'/name, context/'workbench')
            (context/'cloudbuild.yaml').write_text(json.dumps({
                'steps': [{'name': 'gcr.io/cloud-builders/docker', 'args': ['build', '-t', image, '.']}],
                'images': [image], 'timeout': '3600s', 'options': {'logging': 'CLOUD_LOGGING_ONLY', 'machineType': 'E2_HIGHCPU_8'}}))
            run('builds', 'submit', str(context), '--config', str(context/'cloudbuild.yaml'), '--region', region,
                '--service-account', builder, '--default-buckets-behavior=regional-user-owned-bucket')
    else:
        image = run('run', 'jobs', 'describe', args.job, '--region', region, '--format=value(spec.template.spec.template.spec.containers[0].image)', capture=True)

    run('run', 'jobs', 'deploy', args.job, '--image', image, '--region', region, '--service-account', account,
        '--cpu', '20', '--memory', '80Gi', '--gpu', '1', '--gpu-type', 'nvidia-rtx-pro-6000', '--no-gpu-zonal-redundancy',
        '--tasks', '1', '--parallelism', '1', '--max-retries', '0', '--task-timeout', '3600s',
        '--set-env-vars', f'BUCKET={bucket},WEIGHTS_OBJECT={WEIGHTS_OBJECT}')
    text = f'WORKBENCH_GCP_JOB=projects/{project}/locations/{region}/jobs/{args.job}\nWORKBENCH_GCP_BUCKET={bucket}\n'
    if args.write_env:
        path = ROOT/'.env'
        old = path.read_text(encoding='utf-8') if path.exists() else ''
        lines = [line for line in old.splitlines() if not line.startswith(('WORKBENCH_GCP_JOB=', 'WORKBENCH_GCP_BUCKET='))]
        path.write_text('\n'.join(lines).rstrip('\n')+'\n'+text, encoding='utf-8')
    print('\n部署完成。工作台 .env：\n'+text)


if __name__ == '__main__':
    main()
