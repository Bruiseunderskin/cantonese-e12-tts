#!/usr/bin/env python3
"""Stage 3 STT model: ~1.78M-parameter causal conv (Zipformer-lite/TCN) with
factorized Jyutping + English heads, int8 per-channel weight export, and a
numpy reference of the quantized on-device forward pass.

Architecture (identical in firmware/main/stt/stt_model.c):
  log-mel 80 x T (100 fps)
  -> causal Conv1d(80->256, k=3, stride=2) + LayerNorm + GELU   (50 fps)
  -> causal Conv1d(256->256, k=3, stride=2) + LayerNorm + GELU  (25 fps)
  -> x5 residual blocks: LN -> causal DWConv(k=5) -> PW(256->512) -> GELU -> PW(512->256)
  -> LayerNorm -> heads: main [blank+644 toneless+38 English], onset, final, tone

Weights are int8 per-output-channel; activations and LayerNorm remain float32.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_vocab import load_vocab, vocab_hash  # noqa: E402

MODEL_MAGIC = 0x31545453
FORMAT_VERSION = 1
MODEL_VERSION = 1
TOKEN_VERSION = 1
HEADER_BYTES = 256
HEADER_FMT = "<33I32s32s60s"
HEADER_FIELDS = [
    "magic", "format_version", "model_version", "token_version",
    "sample_rate", "n_mels", "win_len", "hop_len", "n_fft",
    "d_model", "n_blocks", "kernel", "expansion",
    "main_classes", "onset_classes", "final_classes", "tone_classes",
    "toneless_offset", "english_offset", "toneless_count", "english_count",
    "total_params", "weights_offset", "weights_bytes", "scales_offset", "scales_bytes",
    "ln_offset", "ln_bytes", "vocab_offset", "vocab_bytes", "total_size",
    "input_mean_bits", "input_std_bits",
]


@dataclass(frozen=True)
class STTConfig:
    d_model: int = 256
    n_blocks: int = 5
    kernel: int = 5
    expansion: int = 2
    sample_rate: int = 16000
    n_mels: int = 80
    win_len: int = 400
    hop_len: int = 160
    n_fft: int = 512
    input_mean: float = -6.0
    input_std: float = 4.0
    main_classes: int = 683
    onset_classes: int = 21
    final_classes: int = 55
    tone_classes: int = 7
    toneless_offset: int = 1
    english_offset: int = 645
    toneless_count: int = 644
    english_count: int = 38
    dropout: float = 0.1


def config_from_vocab(vocab: dict) -> STTConfig:
    return STTConfig(
        main_classes=vocab["main"]["size"],
        onset_classes=vocab["onset"]["size"],
        final_classes=vocab["final"]["size"],
        tone_classes=vocab["tone"]["size"],
        toneless_offset=vocab["main"]["toneless_offset"],
        english_offset=vocab["main"]["english_offset"],
        toneless_count=len(vocab["main"]["toneless"]),
        english_count=len(vocab["main"]["english"]),
        sample_rate=vocab["audio"]["sample_rate"],
        n_mels=vocab["audio"]["n_mels"],
        win_len=vocab["audio"]["win"],
        hop_len=vocab["audio"]["hop"],
        n_fft=vocab["audio"]["n_fft"],
    )


def build_torch_model(cfg: STTConfig):
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class CausalConv1d(nn.Module):
        def __init__(self, cin: int, cout: int, k: int, stride: int = 1, groups: int = 1):
            super().__init__()
            self.k = k
            self.stride = stride
            self.conv = nn.Conv1d(cin, cout, k, stride=stride, groups=groups, bias=False)

        def forward(self, x):
            return self.conv(F.pad(x, (self.k - 1, 0)))

    class Block(nn.Module):
        def __init__(self, d: int, expansion: int, k: int):
            super().__init__()
            self.ln1 = nn.LayerNorm(d)
            self.dw = CausalConv1d(d, d, k, groups=d)
            self.pw1 = CausalConv1d(d, d * expansion, 1)
            self.pw2 = CausalConv1d(d * expansion, d, 1)

        def forward(self, x):  # x: B,C,T
            h = self.ln1(x.transpose(1, 2)).transpose(1, 2)
            h = self.dw(h)
            h = F.gelu(self.pw1(h), approximate="tanh")
            return x + self.pw2(h)

    class FactorizedCTC(nn.Module):
        def __init__(self):
            super().__init__()
            d = cfg.d_model
            self.conv1 = CausalConv1d(cfg.n_mels, d, 3, stride=2)
            self.ln_stem = nn.LayerNorm(d)
            self.conv2 = CausalConv1d(d, d, 3, stride=2)
            self.ln_down = nn.LayerNorm(d)
            self.blocks = nn.ModuleList([Block(d, cfg.expansion, cfg.kernel) for _ in range(cfg.n_blocks)])
            self.drop = nn.Dropout(float(cfg.dropout))
            self.ln_final = nn.LayerNorm(d)
            self.head_main = nn.Linear(d, cfg.main_classes, bias=False)
            self.head_onset = nn.Linear(d, cfg.onset_classes, bias=False)
            self.head_final = nn.Linear(d, cfg.final_classes, bias=False)
            self.head_tone = nn.Linear(d, cfg.tone_classes, bias=False)

        def forward(self, x):  # x: B,T,80
            x = x.transpose(1, 2)
            x = F.gelu(self.ln_stem(self.conv1(x).transpose(1, 2)).transpose(1, 2), approximate="tanh")
            x = F.gelu(self.ln_down(self.conv2(x).transpose(1, 2)).transpose(1, 2), approximate="tanh")
            for b in self.blocks:
                x = self.drop(b(x))
            x = self.ln_final(x.transpose(1, 2))
            return {
                "main": self.head_main(x),
                "onset": self.head_onset(x),
                "final": self.head_final(x),
                "tone": self.head_tone(x),
            }

    return FactorizedCTC()


def count_params(model) -> int:
    return int(sum(p.numel() for p in model.parameters()))


def quant_tensor(w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    w = np.asarray(w, dtype=np.float32)
    out_ch = w.shape[0]
    flat = w.reshape(out_ch, -1)
    amax = np.max(np.abs(flat), axis=1)
    scale = np.maximum(amax / 127.0, 1e-8).astype(np.float32)
    q = np.clip(np.rint(flat / scale[:, None]), -127, 127).astype(np.int8)
    return q.reshape(w.shape), scale


def quantize_state_dict(state: dict, cfg: STTConfig) -> dict:
    """Return ordered quantized tensors, scales and LN float params matching stt_format.h."""
    import torch

    def np_w(name):
        return state[name].detach().cpu().numpy().astype(np.float32)

    tensors = []
    scales = []
    names = []
    for name in ("conv1.conv.weight", "conv2.conv.weight"):
        q, s = quant_tensor(np_w(name)); tensors.append(q); scales.append(s); names.append(name)
    for i in range(cfg.n_blocks):
        for p in ("dw.conv.weight", "pw1.conv.weight", "pw2.conv.weight"):
            name = f"blocks.{i}.{p}"
            q, s = quant_tensor(np_w(name)); tensors.append(q); scales.append(s); names.append(name)
    for name in ("head_main.weight", "head_onset.weight", "head_final.weight", "head_tone.weight"):
        q, s = quant_tensor(np_w(name)); tensors.append(q); scales.append(s); names.append(name)
    ln = []
    for name in ("ln_stem", "ln_down"):
        ln.append(np_w(name + ".weight")); ln.append(np_w(name + ".bias"))
    for i in range(cfg.n_blocks):
        ln.append(np_w(f"blocks.{i}.ln1.weight")); ln.append(np_w(f"blocks.{i}.ln1.bias"))
    ln.append(np_w("ln_final.weight")); ln.append(np_w("ln_final.bias"))
    return {"names": names, "weights": tensors, "scales": scales, "ln": ln}


def model_param_count(cfg: STTConfig) -> int:
    d, k, e = cfg.d_model, cfg.kernel, cfg.expansion
    w = cfg.n_mels * d * 3 + d * d * 3
    w += cfg.n_blocks * (d * k + e * d * d + d * e * d)
    w += (cfg.main_classes + cfg.onset_classes + cfg.final_classes + cfg.tone_classes) * d
    ln = (2 + 2 + 2 * cfg.n_blocks + 2) * d
    return w + ln


def write_model_bin(model, cfg: STTConfig, vocab: dict, out_path: Path, input_mean: float, input_std: float) -> dict:
    import torch
    state = model.state_dict()
    q = quantize_state_dict(state, cfg)
    w_bytes = b"".join(t.astype(np.int8).tobytes() for t in q["weights"])
    s_arr = np.concatenate(q["scales"]).astype(np.float32)
    s_bytes = s_arr.tobytes()
    ln_arr = np.concatenate([x.reshape(-1) for x in q["ln"]]).astype(np.float32)
    ln_bytes = ln_arr.tobytes()
    weights_offset = HEADER_BYTES
    scales_offset = weights_offset + len(w_bytes)
    ln_offset = scales_offset + len(s_bytes)
    total_size = ln_offset + len(ln_bytes)
    all_data = w_bytes + s_bytes + ln_bytes
    weights_sha = hashlib.sha256(all_data).digest()
    hdr = {
        "magic": MODEL_MAGIC,
        "format_version": FORMAT_VERSION,
        "model_version": MODEL_VERSION,
        "token_version": vocab["token_version"],
        "sample_rate": cfg.sample_rate,
        "n_mels": cfg.n_mels,
        "win_len": cfg.win_len,
        "hop_len": cfg.hop_len,
        "n_fft": cfg.n_fft,
        "d_model": cfg.d_model,
        "n_blocks": cfg.n_blocks,
        "kernel": cfg.kernel,
        "expansion": cfg.expansion,
        "main_classes": cfg.main_classes,
        "onset_classes": cfg.onset_classes,
        "final_classes": cfg.final_classes,
        "tone_classes": cfg.tone_classes,
        "toneless_offset": cfg.toneless_offset,
        "english_offset": cfg.english_offset,
        "toneless_count": cfg.toneless_count,
        "english_count": cfg.english_count,
        "total_params": count_params(model),
        "weights_offset": weights_offset,
        "weights_bytes": len(w_bytes),
        "scales_offset": scales_offset,
        "scales_bytes": len(s_bytes),
        "ln_offset": ln_offset,
        "ln_bytes": len(ln_bytes),
        "vocab_offset": 0,
        "vocab_bytes": 0,
        "total_size": total_size,
        "input_mean_bits": struct.unpack("<I", struct.pack("<f", float(input_mean)))[0],
        "input_std_bits": struct.unpack("<I", struct.pack("<f", float(input_std)))[0],
    }
    header = struct.pack(
        HEADER_FMT,
        *[int(hdr[f]) for f in HEADER_FIELDS],
        bytes.fromhex(vocab["vocab_sha256"]),
        weights_sha,
        b"\0" * 60,
    )
    assert len(header) == HEADER_BYTES
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + all_data)
    return {
        "path": str(out_path),
        "bytes": total_size,
        "header": hdr,
        "weights_bytes": len(w_bytes),
        "scales_bytes": len(s_bytes),
        "ln_bytes": len(ln_bytes),
        "weights_sha256": weights_sha.hex(),
        "tensor_count": len(q["weights"]),
        "scales_count": int(s_arr.size),
        "vocab_sha256": vocab["vocab_sha256"],
    }


def read_header(blob: bytes) -> tuple[dict, bytes]:
    if len(blob) < HEADER_BYTES:
        raise ValueError("model blob shorter than header")
    vals = struct.unpack_from(HEADER_FMT, blob, 0)
    hdr = dict(zip(HEADER_FIELDS, vals[: len(HEADER_FIELDS)]))
    hdr["vocab_sha256"] = vals[len(HEADER_FIELDS)].hex()
    hdr["weights_sha256"] = vals[len(HEADER_FIELDS) + 1].hex()
    return hdr, blob[HEADER_BYTES:]


def load_model_bin(path: Path) -> dict:
    blob = Path(path).read_bytes()
    hdr, data = read_header(blob)
    if hdr["magic"] != MODEL_MAGIC:
        raise ValueError("bad STT model magic")
    if hdr["format_version"] != FORMAT_VERSION:
        raise ValueError("unsupported STT model format")
    if hdr["total_size"] != len(blob):
        raise ValueError(f"model size mismatch header={hdr['total_size']} file={len(blob)}")
    payload = blob[hdr["weights_offset"]:hdr["weights_offset"] + hdr["weights_bytes"] + hdr["scales_bytes"] + hdr["ln_bytes"]]
    if hashlib.sha256(payload).digest().hex() != hdr["weights_sha256"]:
        raise ValueError("STT model payload sha256 mismatch")
    weights = np.frombuffer(blob, dtype=np.int8, count=hdr["weights_bytes"], offset=hdr["weights_offset"])
    scales = np.frombuffer(blob, dtype=np.float32, count=hdr["scales_bytes"] // 4, offset=hdr["scales_offset"])
    ln = np.frombuffer(blob, dtype=np.float32, count=hdr["ln_bytes"] // 4, offset=hdr["ln_offset"])
    return {"header": hdr, "weights": weights, "scales": scales, "ln": ln, "blob": blob}


class QuantizedReference:
    """Numpy mirror of the on-device fp32-activation / int8-weight forward pass."""

    def __init__(self, bundle: dict):
        h = bundle["header"]
        self.h = h
        self.d = h["d_model"]
        self.weights = bundle["weights"]
        self.scales = bundle["scales"]
        self.ln = bundle["ln"]
        self.wpos = 0
        self.spos = 0
        self.lnpos = 0
        self.mean = struct.unpack("<f", struct.pack("<I", h["input_mean_bits"]))[0]
        self.std = struct.unpack("<f", struct.pack("<I", h["input_std_bits"]))[0]

    def _take(self, shape):
        n = int(np.prod(shape))
        w = self.weights[self.wpos:self.wpos + n].reshape(shape)
        self.wpos += n
        out_ch = shape[0]
        s = self.scales[self.spos:self.spos + out_ch]
        self.spos += out_ch
        return w.astype(np.float32) * s.reshape((out_ch,) + (1,) * (len(shape) - 1))

    def _take_ln(self):
        d = self.d
        gamma = self.ln[self.lnpos:self.lnpos + d]; self.lnpos += d
        beta = self.ln[self.lnpos:self.lnpos + d]; self.lnpos += d
        return gamma, beta

    @staticmethod
    def _ln(x, gamma, beta, eps=1e-5):
        # x: [T, C]
        mu = x.mean(axis=-1, keepdims=True)
        var = ((x - mu) ** 2).mean(axis=-1, keepdims=True)
        return (x - mu) / np.sqrt(var + eps) * gamma + beta

    @staticmethod
    def _gelu(x):
        return 0.5 * x * (1.0 + np.tanh(0.7978845608028654 * (x + 0.044715 * x * x * x)))

    @staticmethod
    def _causal_conv(x, w, stride=1, groups=1):
        # x: [T, Cin]; w: [Cout, Cin/groups, k]
        T = x.shape[0]
        k = w.shape[2]
        xp = np.concatenate([np.zeros((k - 1, x.shape[1]), dtype=np.float32), x], axis=0)
        Tout = (T + k - 1 - k) // stride + 1
        out = np.zeros((Tout, w.shape[0]), dtype=np.float32)
        if groups == 1:
            for o in range(Tout):
                seg = xp[o * stride:o * stride + k].T.reshape(-1)  # [Cin, k] matches W[Cout, Cin, k]
                out[o] = w.reshape(w.shape[0], -1) @ seg
        else:
            cin_g = w.shape[1]
            for o in range(Tout):
                seg = xp[o * stride:o * stride + k]  # [k, C]
                for c in range(w.shape[0]):
                    out[o, c] = float(np.dot(w[c, 0], seg[:, c]))
        return out

    @staticmethod
    def _pw(x, w):
        # x: [T, Cin]; w: [Cout, Cin, 1]
        return x @ w[:, :, 0].T

    def forward(self, feats: np.ndarray) -> dict:
        """feats: [T, 80] already normalized -> dict of [T', classes] arrays."""
        self.wpos = self.spos = self.lnpos = 0
        x = np.asarray(feats, dtype=np.float32)
        gamma, beta = self._take_ln()
        w_conv1 = self._take((self.d, 80, 3))
        x = self._causal_conv(x, w_conv1, stride=2)
        x = self._gelu(self._ln(x, gamma, beta))
        gamma, beta = self._take_ln()
        w_conv2 = self._take((self.d, self.d, 3))
        x = self._causal_conv(x, w_conv2, stride=2)
        x = self._gelu(self._ln(x, gamma, beta))
        for _ in range(self.h["n_blocks"]):
            gamma, beta = self._take_ln()
            w_dw = self._take((self.d, 1, self.h["kernel"]))
            w_pw1 = self._take((self.d * self.h["expansion"], self.d, 1))
            w_pw2 = self._take((self.d, self.d * self.h["expansion"], 1))
            h = self._ln(x, gamma, beta)
            h = self._causal_conv(h, w_dw, groups=self.d)
            h = self._pw(h, w_pw1)
            h = self._gelu(h)
            h = self._pw(h, w_pw2)
            x = x + h
        gamma, beta = self._take_ln()
        x = self._ln(x, gamma, beta)
        out = {}
        for name, cls_key in (("main", "main_classes"), ("onset", "onset_classes"),
                              ("final", "final_classes"), ("tone", "tone_classes")):
            w = self._take((self.h[cls_key], self.d, 1))
            out[name] = self._pw(x, w)
        return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if not args.selftest and not args.out:
        ap.error("pass --selftest or --out")
    import torch
    vocab = load_vocab()
    cfg = config_from_vocab(vocab)
    torch.manual_seed(123)
    model = build_torch_model(cfg).eval()
    nparams = count_params(model)
    assert nparams == model_param_count(cfg), (nparams, model_param_count(cfg))
    if args.out:
        summary = write_model_bin(model, cfg, vocab, Path(args.out), cfg.input_mean, cfg.input_std)
        print(json.dumps(summary, indent=2))
    if args.selftest:
        x = torch.randn(2, 37, 80)
        with torch.no_grad():
            logits = model(x)
        Ts = [v.shape[1] for v in logits.values()]
        assert Ts == [10, 10, 10, 10], Ts  # ceil(ceil(37/2)/2) = 10
        print("stt_model_selftest_ok params=%d T'=%d classes main=%d onset=%d final=%d tone=%d" % (
            nparams, Ts[0], cfg.main_classes, cfg.onset_classes, cfg.final_classes, cfg.tone_classes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
