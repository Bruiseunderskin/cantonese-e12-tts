#!/usr/bin/env python3
"""Local CV-yue 10 h preflight (M1 preparation; NOT an M1 gate pass).

Data stays on this Mac:
  ~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue/clips
  ~/data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl

No CV transcript/audio is copied into the repository. `--check-only` validates
the manifest and decodes a few clips with ffmpeg; it needs no torch. Training
requires torch + numpy in the chosen Python environment.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HOME = Path.home()
DEFAULT_MANIFEST = HOME / "data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl"
DEFAULT_CLIPS = HOME / "data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue/clips"
DEFAULT_OUT = HOME / "data/cantonese-stt/preflight"
SEED = 123
SR = 16000
N_MELS = 80
N_FFT = 512
WIN_LEN = 400
HOP = 160


def load_manifest(path: Path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if not r.get("path") or not isinstance(r.get("jyutping"), list):
                raise ValueError("manifest row missing path/jyutping")
            rows.append(r)
    return rows


def decode_audio(path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(path),
        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-",
    ]
    raw = subprocess.check_output(cmd)
    x = np.frombuffer(raw, dtype=np.float32)
    if x.size == 0:
        raise RuntimeError(f"empty audio: {path}")
    return x


def manifest_summary(rows, clips_dir: Path, decode_n: int = 5):
    labels = set()
    missing = 0
    total_ms = 0
    latin = 0
    for r in rows:
        total_ms += int(r.get("duration_ms", 0))
        labels.update(r["jyutping"])
        if any(ord(c) < 128 for c in r.get("sentence", "")):
            latin += 1
        if not (clips_dir / r["path"]).exists():
            missing += 1
    decoded = []
    t0 = time.time()
    for r in rows[:decode_n]:
        p = clips_dir / r["path"]
        if p.exists():
            x = decode_audio(p)
            decoded.append({"samples": int(x.size), "seconds": round(x.size / SR, 3)})
    return {
        "rows": len(rows),
        "hours": round(total_ms / 3600000, 4),
        "unique_syllables": len(labels),
        "missing_clips": missing,
        "latin_rows": latin,
        "decode_sample": decoded,
        "decode_sample_wall_s": round(time.time() - t0, 3),
        "complete": missing == 0 and len(rows) > 0,
    }


def check_only(args):
    rows = load_manifest(Path(args.manifest).expanduser())
    clips = Path(args.clips).expanduser()
    result = manifest_summary(rows, clips)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["complete"]:
        return 1
    if args.evidence_out:
        Path(args.evidence_out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def run_training(args):
    try:
        import torch
        import torch.nn as nn
        import torch.nn.functional as F
    except ModuleNotFoundError as exc:
        print(f"missing training dependency: {exc.name}; create a venv and install torch + numpy first")
        return 2

    torch.manual_seed(SEED)
    random.seed(SEED)
    np.random.seed(SEED)
    device = torch.device(args.device)
    print(f"device={device} torch={torch.__version__} threads={torch.get_num_threads()}", flush=True)

    rows = load_manifest(Path(args.manifest).expanduser())
    clips = Path(args.clips).expanduser()
    clips.exists() or (_ for _ in ()).throw(FileNotFoundError(clips))
    vocab = sorted({s for r in rows for s in r["jyutping"]})
    stoi = {s: i + 1 for i, s in enumerate(vocab)}
    random.Random(SEED).shuffle(rows)
    val, train = rows[: args.val_n], rows[args.val_n :]
    print(f"rows={len(rows)} train={len(train)} val={len(val)} vocab={len(vocab)}", flush=True)

    class ConvBlock(nn.Module):
        def __init__(self, d):
            super().__init__()
            self.dw = nn.Conv1d(d, d, 5, padding=2, groups=d)
            self.pw = nn.Conv1d(d, d, 1)
            self.ln = nn.LayerNorm(d)

        def forward(self, x):
            y = self.pw(self.dw(x))
            return F.gelu(self.ln((x + y).transpose(1, 2)).transpose(1, 2))

    class JyutpingCTC(nn.Module):
        def __init__(self):
            super().__init__()
            d = 160
            self.proj = nn.Conv1d(N_MELS, d, 5, padding=2)
            self.blocks = nn.ModuleList([ConvBlock(d) for _ in range(4)])
            self.down1 = nn.Conv1d(d, d, 5, stride=2, padding=2)
            self.down2 = nn.Conv1d(d, d, 5, stride=2, padding=2)
            self.gru = nn.GRU(d, 160, num_layers=2, batch_first=True, bidirectional=True)
            self.head = nn.Linear(320, len(vocab) + 1)

        def forward(self, feats, lengths):
            x = F.gelu(self.proj(feats.transpose(1, 2)))
            for b in self.blocks:
                x = b(x)
            x = F.gelu(self.down1(x))
            x = F.gelu(self.down2(x)).transpose(1, 2)
            x, _ = self.gru(x)
            return self.head(x), torch.div(lengths + 3, 4, rounding_mode="floor")

    def make_mel_basis():
        n_stft = N_FFT // 2 + 1
        hz2mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
        mel2hz = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
        mels = np.linspace(hz2mel(0.0), hz2mel(SR / 2), N_MELS + 2)
        hz = mel2hz(mels)
        bins = np.floor((N_FFT + 1) * hz / SR).astype(int)
        fb = np.zeros((N_MELS, n_stft), dtype=np.float32)
        for m in range(1, N_MELS + 1):
            l, c, r = bins[m - 1], bins[m], bins[m + 1]
            for k in range(max(0, l), min(n_stft, c)):
                if c > l:
                    fb[m - 1, k] = (k - l) / (c - l)
            for k in range(max(0, c), min(n_stft, r)):
                if r > c:
                    fb[m - 1, k] = (r - k) / (r - c)
        return torch.from_numpy(fb)

    mel_basis = make_mel_basis()
    window = torch.hann_window(WIN_LEN)

    def log_mel(path: Path):
        x = decode_audio(path)
        w = torch.from_numpy(x)
        if len(w) < WIN_LEN:
            w = F.pad(w, (0, WIN_LEN - len(w)))
        stft = torch.stft(
            w, n_fft=N_FFT, hop_length=HOP, win_length=WIN_LEN,
            window=window, center=True, return_complex=True,
        )
        mel = torch.matmul(mel_basis, stft.abs().pow(2))
        log = torch.log(mel + 1e-6)
        log = (log - log.mean()) / (log.std() + 1e-5)
        return log.transpose(0, 1)

    def collate(batch):
        feats, targets, tlen = [], [], []
        for r in batch:
            f = log_mel(clips / r["path"])
            ids = [stoi[s] for s in r["jyutping"] if s in stoi]
            if not ids:
                ids = [1]
            feats.append(f)
            targets.extend(ids)
            tlen.append(len(ids))
        flen = torch.tensor([f.shape[0] for f in feats], dtype=torch.long)
        x = torch.zeros(len(feats), int(flen.max()), N_MELS, dtype=torch.float32)
        for i, f in enumerate(feats):
            x[i, : f.shape[0]] = f
        return (
            x,
            flen,
            torch.tensor(targets, dtype=torch.long),
            torch.tensor(tlen, dtype=torch.long),
        )

    def greedy(ids):
        out, prev = [], None
        for i in ids:
            if i == 0 or i == prev:
                prev = i
                continue
            out.append(int(i))
            prev = i
        return out

    def edit_distance(a, b):
        prev = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            cur = [i]
            for j, y in enumerate(b, 1):
                cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + (x != y)))
            prev = cur
        return prev[-1]

    model = JyutpingCTC().to(device)
    params = sum(p.numel() for p in model.parameters())
    print(f"params={params} max_steps={args.max_steps} max_seconds={args.max_seconds}", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3)
    ctc = nn.CTCLoss(blank=0, zero_infinity=True)
    t0 = time.time()
    step = 0
    losses = []
    while step < args.max_steps and time.time() - t0 < args.max_seconds:
        random.shuffle(train)
        for start in range(0, len(train) - args.batch + 1, args.batch):
            x, flen, targets, tlen = collate(train[start : start + args.batch])
            logits, out_len = model(x.to(device), flen)
            logp = F.log_softmax(logits, dim=-1).transpose(0, 1)
            loss = ctc(logp, targets.to(device), out_len, tlen)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            step += 1
            losses.append(float(loss.item()))
            if step % 10 == 0:
                print(f"step={step} loss={float(loss.item()):.4f} elapsed={time.time() - t0:.1f}s", flush=True)
            if step >= args.max_steps or time.time() - t0 >= args.max_seconds:
                break

    model.eval()
    val_losses, cer_ed, cer_ref = [], 0, 0
    with torch.no_grad():
        for start in range(0, len(val), args.batch):
            batch = val[start : start + args.batch]
            x, flen, targets, tlen = collate(batch)
            logits, out_len = model(x.to(device), flen)
            logp = F.log_softmax(logits, dim=-1).transpose(0, 1)
            val_losses.append(float(ctc(logp, targets.to(device), out_len, tlen).item()))
            pred = logits.argmax(-1).cpu().tolist()
            target_ids = targets.tolist()
            off = 0
            for i, r in enumerate(batch):
                n = int(out_len[i].item())
                hyp = greedy(pred[i][:n])
                ref = [stoi[s] for s in r["jyutping"] if s in stoi]
                cer_ed += edit_distance(hyp, ref)
                cer_ref += len(ref)

    summary = {
        "preflight_only": True,
        "status": "M1 preflight only; M0 still FAIL; not M1 gate pass",
        "dataset": "CV yue 28.0 local extracted; manifest train10h-v1.jyutping.jsonl",
        "device": str(device),
        "torch": torch.__version__,
        "subset_items": len(rows),
        "subset_hours": round(sum(int(r.get("duration_ms", 0)) for r in rows) / 3600000, 4),
        "train_items": len(train),
        "val_items": len(val),
        "vocab_syllables": len(vocab),
        "params": params,
        "model": "Jyutping syllable+tone CTC preflight (not factorized heads; not 2M gate)",
        "steps": step,
        "train_seconds": round(time.time() - t0, 2),
        "loss_mean_first_20": round(sum(losses[:20]) / max(1, min(20, len(losses))), 4) if losses else None,
        "loss_mean_last_20": round(sum(losses[-20:]) / max(1, min(20, len(losses))), 4) if losses else None,
        "val_loss_mean": round(sum(val_losses) / max(1, len(val_losses)), 4) if val_losses else None,
        "val_syllable_cer": round(cer_ed / max(1, cer_ref), 4),
    }
    out = Path(args.out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    ckpt = out / "m1_cv_local.pt"
    torch.save({"state_dict": model.state_dict(), "vocab": vocab, "summary": summary}, ckpt)
    (out / "m1_cv_local_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    print("saved", ckpt, flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--clips", default=str(DEFAULT_CLIPS))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--evidence-out", default="")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--max-steps", type=int, default=300)
    ap.add_argument("--max-seconds", type=int, default=600)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--val-n", type=int, default=200)
    args = ap.parse_args()
    if args.check_only:
        return check_only(args)
    # Check the manifest before importing torch so missing clips fail clearly.
    rows = load_manifest(Path(args.manifest).expanduser())
    summary = manifest_summary(rows, Path(args.clips).expanduser())
    if not summary["complete"]:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 1
    return run_training(args)


if __name__ == "__main__":
    raise SystemExit(main())
