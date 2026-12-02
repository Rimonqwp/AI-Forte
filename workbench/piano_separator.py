"""Mel-Band RoFormer, inference only (architecture: arXiv 2310.01809; parameter names as in the public checkpoints).

Splits a song into the lead singer and everything else, harmony singers included. piano_cloud.py uploads this file
beside piano_runner.py, which runs it as a process of its own: a GPU fault would take everything else in its process down.
It runs only on the Google Cloud GPU job. Standalone on purpose: the image has no copy of it.
"""
import hashlib
import sys
import wave

import torch
import torch.nn.functional as F
from torch import nn


class Norm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale, self.gamma = dim**.5, nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.normalize(x, dim=-1)*self.scale*self.gamma


class Rotary(nn.Module):
    def __init__(self, dim=64):
        super().__init__()
        self.freqs = nn.Parameter(1/10000**(torch.arange(0, dim, 2).float()/dim), requires_grad=False)

    def forward(self, x):
        angle = (torch.arange(x.shape[-2], device=x.device).float()[:, None]*self.freqs.float()).repeat_interleave(2, dim=-1)
        turned = torch.stack((-x[..., 1::2], x[..., ::2]), dim=-1).flatten(-2)
        return (x.float()*angle.cos()+turned.float()*angle.sin()).type(x.dtype)


class Feed(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.net = nn.Sequential(Norm(dim), nn.Linear(dim, dim*4), nn.GELU(), nn.Identity(), nn.Linear(dim*4, dim), nn.Identity())

    def forward(self, x):
        return self.net(x)


class Attention(nn.Module):
    def __init__(self, dim, heads, rotary):
        super().__init__()
        self.heads, self.rotary_embed = heads, rotary
        self.norm = Norm(dim)
        self.to_qkv = nn.Linear(dim, 64*heads*3, bias=False)
        self.to_gates = nn.Linear(dim, heads)
        self.to_out = nn.Sequential(nn.Linear(64*heads, dim, bias=False), nn.Identity())

    def forward(self, x):
        x = self.norm(x)
        b, n, _ = x.shape
        q, k, v = self.to_qkv(x).view(b, n, 3, self.heads, 64).permute(2, 0, 3, 1, 4)
        out = F.scaled_dot_product_attention(self.rotary_embed(q), self.rotary_embed(k), v)
        out = out*self.to_gates(x).transpose(1, 2)[..., None].sigmoid()
        return self.to_out(out.transpose(1, 2).reshape(b, n, -1))


class Transformer(nn.Module):
    def __init__(self, dim, heads, rotary):
        super().__init__()
        self.layers = nn.ModuleList([nn.ModuleList([Attention(dim, heads, rotary), Feed(dim)])])
        self.norm = Norm(dim)

    def forward(self, x):
        for attention, feed in self.layers:
            x = attention(x)+x
            x = feed(x)+x
        return self.norm(x)


def mel_bands(rate=44100, n_fft=2048, bands=60):
    """Which STFT bins each band covers: Slaney's mel triangles, as librosa builds them."""
    import numpy as np
    def to_hz(m):
        return np.where(m < 15, m*200/3, 1000*np.exp(np.log(6.4)/27*(m-15)))
    top = 15+np.log(rate/2/1000)/(np.log(6.4)/27)
    edges, freqs = to_hz(np.linspace(0, top, bands+2)), np.linspace(0, rate/2, n_fft//2+1)
    ramps = edges[:, None]-freqs[None]
    weights = np.maximum(0, np.minimum(-ramps[:-2]/np.diff(edges)[:-1, None], ramps[2:]/np.diff(edges)[1:, None])).astype('float32')
    weights[0, 0] = weights[-1, -1] = 1
    return torch.from_numpy(weights > 0)


class Split(nn.Module):
    def __init__(self, dim, sizes):
        super().__init__()
        self.sizes = sizes
        self.to_features = nn.ModuleList([nn.Sequential(Norm(s), nn.Linear(s, dim)) for s in sizes])

    def forward(self, x):
        return torch.stack([f(part) for f, part in zip(self.to_features, x.split(self.sizes, dim=-1))], dim=-2)


class Mask(nn.Module):
    def __init__(self, dim, sizes, depth):
        super().__init__()
        def mlp(size):
            dims, net = (dim, *(dim*4,)*depth, size*2), []
            for a, b in zip(dims, dims[1:]):
                net += [nn.Linear(a, b), nn.Tanh()]
            return nn.Sequential(nn.Sequential(*net[:-1]), nn.GLU(dim=-1))
        self.to_freqs = nn.ModuleList([mlp(s) for s in sizes])

    def forward(self, x):
        return torch.cat([f(band) for f, band in zip(self.to_freqs, x.unbind(dim=-2))], dim=-1)


class MelBandRoformer(nn.Module):
    def __init__(self, stems, dim=384, depth=6, heads=8, n_fft=2048, hop=441):
        super().__init__()
        self.stems, self.n_fft, self.hop = stems, n_fft, hop
        time, freq = Rotary(), Rotary()
        self.layers = nn.ModuleList([nn.ModuleList([Transformer(dim, heads, time), Transformer(dim, heads, freq)]) for _ in range(depth)])
        covered = mel_bands(n_fft=n_fft)
        assert covered.any(dim=0).all()
        index = torch.arange(n_fft//2+1).expand(60, -1)[covered]
        self.register_buffer('index', (index[:, None]*2+torch.arange(2)).flatten(), persistent=False)
        self.register_buffer('times', covered.sum(0).repeat_interleave(2).float(), persistent=False)
        sizes = [4*int(c) for c in covered.sum(1)]
        self.band_split = Split(dim, sizes)
        self.mask_estimators = nn.ModuleList([Mask(dim, sizes, 2) for _ in range(stems)])

    def forward(self, audio):
        """[batch, 2, samples] -> [batch, stems, 2, samples]"""
        batch, channels, length = audio.shape
        window = torch.hann_window(self.n_fft, device=audio.device)
        spec = torch.stft(audio.reshape(-1, length), self.n_fft, self.hop, window=window, return_complex=True)
        spec = spec.view(batch, channels, *spec.shape[1:]).permute(0, 2, 1, 3).flatten(1, 2)  # b, bins*channels, t
        x = torch.view_as_real(spec[:, self.index]).permute(0, 2, 1, 3).flatten(2)
        with torch.autocast('cuda', torch.bfloat16, enabled=audio.is_cuda):
            x = self.band_split(x)  # b t bands d
            for time, freq in self.layers:
                b, t, f, d = x.shape
                x = time(x.transpose(1, 2).reshape(b*f, t, d)).view(b, f, t, d).transpose(1, 2)
                x = freq(x.reshape(b*t, f, d)).view(b, t, f, d)
            masks = [m(x) for m in self.mask_estimators]
        out = []
        for m in masks:
            m = torch.view_as_complex(m.float().unflatten(-1, (-1, 2)).contiguous()).transpose(1, 2)  # b, index, t
            total = torch.zeros_like(spec).index_add_(1, self.index, m)/self.times[:, None]
            made = (spec*total).view(batch, -1, channels, spec.shape[-1]).permute(0, 2, 1, 3).flatten(0, 1).contiguous()
            made[:, 0] = 0
            out.append(torch.istft(made, self.n_fft, self.hop, window=window, length=length).view(batch, channels, length))
        return torch.stack(out, dim=1)


FILE = 'mel_band_roformer_karaoke_becruily.ckpt'
URL = 'https://huggingface.co/becruily/mel-band-roformer-karaoke/resolve/93a5634182cd8a291e0c4177505d5761c7e6dfe6/'+FILE
SHA256 = 'd3aa262ac01df870b9fc033e9c7b6cad33fe04fc9c148b6c40841326a515a0e0'
STORED = 'models/separation/'+FILE
STEMS, CHUNK, OVERLAP, BATCH = 2, 485100, 4, 4
RATE = 44100


def fetch(bucket, path):
    """The weights from the bucket, where the first run leaves them."""
    from google.cloud.storage import transfer_manager
    blob = bucket.blob(STORED)
    stored = blob.exists()
    if stored:
        blob.reload()
        transfer_manager.download_chunks_concurrently(blob, str(path), chunk_size=32 << 20, max_workers=16,
                                                      worker_type=transfer_manager.THREAD)
    else:
        import requests
        with requests.get(URL, stream=True, timeout=(15, 120), headers={'User-Agent': 'python-client'}) as answer, path.open('wb') as out:
            answer.raise_for_status()
            for block in answer.iter_content(1 << 22):
                out.write(block)
    found = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 22), b''):
            found.update(block)
    if found.hexdigest() != SHA256:
        raise RuntimeError('the lead separation weights differ from the pinned ones')
    if not stored:
        blob.upload_from_filename(str(path))


def load(path):
    # Tensors only: a checkpoint is data, not code to run.
    state = torch.load(path, map_location='cpu', weights_only=True)
    model = MelBandRoformer(STEMS)
    model.load_state_dict(state.get('state_dict', state), strict=True)
    return model.to('cuda').eval()


@torch.inference_mode()
def lead(model, song):
    """The lead singer in song [2, samples] (CPU, at RATE), from overlapping faded pieces."""
    step = CHUNK//OVERLAP
    border = CHUNK-step
    length = song.shape[-1]
    mode = 'reflect' if length > border else 'constant'
    x = F.pad(song[None], (border, border), mode=mode)[0]
    fade = CHUNK//10
    window = torch.ones(CHUNK)
    window[:fade] = torch.linspace(0, 1, fade)
    window[-fade:] = torch.linspace(1, 0, fade)
    total, weight = torch.zeros_like(x), torch.zeros(x.shape[-1])
    starts = list(range(0, x.shape[-1], step))
    for i in range(0, len(starts), BATCH):
        parts = [x[:, s:s+CHUNK] for s in starts[i:i+BATCH]]
        # Always a full batch: with a single piece in it the GPU faults.
        full = torch.zeros(BATCH, x.shape[0], CHUNK)
        for k, p in enumerate(parts):
            full[k, :, :p.shape[-1]] = p
        made = model(full.to('cuda'))[:, 0].cpu()
        for s, p, out in zip(starts[i:i+BATCH], parts, made):
            n = p.shape[-1]
            total[:, s:s+n] += out[:, :n]*window[:n]
            weight[s:s+n] += window[:n]
    return (total/weight.clamp(min=1e-6))[:, border:border+length]


def separate(song, weights, out, rate, careful=False):
    """Write the lead singer of a song as a mono wave. careful: slower, without the fused kernels."""
    import soxr
    import sphn
    data, found = sphn.read(song)
    if data.shape[0] == 1:
        data = data.repeat(2, axis=0)
    data = data[:2]
    if found != RATE:
        data = soxr.resample(data.T, found, RATE).T
    if careful:
        torch.backends.cuda.enable_flash_sdp(False)
        torch.backends.cuda.enable_mem_efficient_sdp(False)
    sung = lead(load(weights), torch.from_numpy(data.copy()).float())
    mono = soxr.resample(sung.mean(dim=0).numpy(), RATE, rate)
    with wave.open(out, 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes((mono.clip(-1, 1)*32767).astype('<i2').tobytes())


if __name__ == '__main__':
    separate(*sys.argv[1:4], int(sys.argv[4]), careful=sys.argv[5:] == ['careful'])
