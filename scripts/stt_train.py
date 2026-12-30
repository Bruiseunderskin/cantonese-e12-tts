#!/usr/bin/env python3
"""Stage 3 STT training (M1 smoke / M2 full): factorized CTC with auxiliary
onset/final/tone heads at forced-aligned frames, per-epoch checkpoints, resume,
wall/GPU budget cap, and a deterministic synthetic fixture for host smoke tests.

Manifest rows (JSONL): {"path": "...", "jyutping": ["nei5", ...], "units": optional,
"duration_ms": optional, "slice": optional}. Audio stays outside the repo.

Examples:
  python scripts/stt_train.py --fixture synthetic --device cuda --epochs 3 --steps 120
  python scripts/stt_train.py --manifest ~/data/.../train10h-v1.jyutping.jsonl \
      --clips ~/data/.../yue/clips --device cuda --epochs 10 --out-dir runs/stt-m1
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_features import HOP_LEN, N_MELS, SR, WIN_LEN, compute_mel_stats, log_mel, log_mel_torch  # noqa: E402
from stt_model import (STTConfig, build_torch_model, config_from_vocab, count_params,  # noqa: E402
                       write_model_bin)
from stt_vocab import labels_from_row, load_vocab  # noqa: E402

SEED = 123


def set_seed(seed: int) -> None:
    import torch
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def decode_audio(path: Path) -> np.ndarray:
    """Decode any audio to 16 kHz mono float32 without requiring a heavy backend."""
    p = str(path)
    try:
        import soundfile as sf  # optional
        x, sr = sf.read(p, dtype="float32", always_2d=False)
        if x.ndim > 1:
            x = x.mean(axis=1)
        if sr != SR:
            x = resample_linear(x, sr, SR)
        return x.astype(np.float32)
    except Exception:
        pass
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", p, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
        return np.frombuffer(raw, dtype=np.float32).copy()
    if p.lower().endswith(".wav") or p.lower().endswith(".wave"):
        with wave.open(p, "rb") as w:
            sr = w.getframerate(); ch = w.getnchannels(); sw = w.getsampwidth(); n = w.getnframes()
            raw = w.readframes(n)
        if sw != 2:
            raise RuntimeError(f"unsupported wav sample width {sw} in {p}")
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        if ch > 1:
            x = x.reshape(-1, ch).mean(axis=1)
        if sr != SR:
            x = resample_linear(x, sr, SR)
        return x.astype(np.float32)
    raise RuntimeError(f"no audio backend for {path} (install ffmpeg or soundfile, or use WAV)")


def resample_linear(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or x.size == 0:
        return x
    n_out = max(1, int(round(x.size * sr_out / sr_in)))
    t_in = np.arange(x.size, dtype=np.float64)
    t_out = np.linspace(0, x.size - 1, n_out)
    return np.interp(t_out, t_in, x.astype(np.float64)).astype(np.float32)


def load_manifest(path: Path) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    if not rows:
        raise SystemExit(f"empty manifest: {path}")
    return rows


def forced_align(logp: np.ndarray, targets: list[int]) -> list[int] | None:
    """Return one frame index per target token (async CTC Viterbi). logp: [T, C]."""
    T = logp.shape[0]
    L = len(targets)
    if L == 0 or T < L:
        return None
    ext = [0] * (2 * L + 1)
    for i, tok in enumerate(targets):
        ext[2 * i + 1] = tok
    S = len(ext)
    NEG = -1e30
    dp = np.full((T, S), NEG, dtype=np.float64)
    bp = np.full((T, S), -1, dtype=np.int32)
    dp[0, 0] = logp[0, ext[0]]
    if S > 1:
        dp[0, 1] = logp[0, ext[1]]
    for t in range(1, T):
        for s in range(S):
            best = dp[t - 1, s]; arg = s
            if s >= 1 and dp[t - 1, s - 1] > best:
                best = dp[t - 1, s - 1]; arg = s - 1
            if s >= 2 and ext[s] != 0 and ext[s] != ext[s - 2] and dp[t - 1, s - 2] > best:
                best = dp[t - 1, s - 2]; arg = s - 2
            if best > NEG / 2:
                dp[t, s] = best + logp[t, ext[s]]
                bp[t, s] = arg
    finals = [S - 1]
    if S >= 2 and dp[T - 1, S - 2] > dp[T - 1, S - 1]:
        finals.append(S - 2)
    s = max(finals, key=lambda x: dp[T - 1, x])
    if dp[T - 1, s] <= NEG / 2:
        return None
    path = [0] * T
    path[T - 1] = s
    for t in range(T - 1, 0, -1):
        s = int(bp[t, s])
        if s < 0:
            return None
        path[t - 1] = s
    frames = {}
    for t, st in enumerate(path):
        if st % 2 == 1:
            frames.setdefault((st - 1) // 2, t)
    if len(frames) != L:
        return None
    return [frames[i] for i in range(L)]


def make_example(row: dict, vocab: dict, clips: Path | None = None) -> dict | None:
    try:
        lab = labels_from_row(row, vocab)
    except ValueError as exc:
        return None
    if not lab["main"]:
        return None
    out = {
        "main": lab["main"], "onset": lab["onset"], "final": lab["final"],
        "tone": lab["tone"], "aux_mask": lab["aux_mask"],
        "duration_ms": int(row.get("duration_ms", 0)),
        "slice": row.get("slice", "unspecified"),
    }
    if row.get("path"):
        p = Path(row["path"])
        if not p.is_absolute():
            p = (clips if clips is not None else Path(".")) / p
        if not p.exists():
            return None
        out["path"] = str(p)
    return out


class SyntheticFixture:
    """Deterministic learnable log-mel-like sequences for host smoke tests."""

    def __init__(self, vocab: dict, n_train: int = 64, n_val: int = 16, seed: int = SEED):
        self.vocab = vocab
        rng = np.random.default_rng(seed)
        # Pick a small closed inventory with valid syllables and English chars.
        syls = []
        for full in vocab["syllables"]:
            base = full[:-1]
            if len(syls) >= 20:
                break
            if len(base) >= 2 and base.isalpha():
                syls.append(full)
        self.syllables = syls
        self.english = list("abcde")
        self.protos = {}
        for s in syls:
            self.protos[("syl", s)] = rng.normal(0, 1.0, N_MELS).astype(np.float32) * 0.5
        for ch in self.english:
            self.protos[("eng", ch)] = rng.normal(0, 1.0, N_MELS).astype(np.float32) * 0.5
        self.rng = rng
        self.n_train, self.n_val = n_train, n_val

    def _sample(self, rng):
        k = int(rng.integers(2, 5))
        units = []
        for _ in range(k):
            if rng.random() < 0.25:
                units.append(("english", str(rng.choice(self.english))))
            else:
                units.append(("syllable", str(rng.choice(self.syllables))))
        lab = labels_from_row({"units": [list(u) for u in units]}, self.vocab)
        T = 5 * len(units)
        x = rng.normal(0, 0.05, (T, N_MELS)).astype(np.float32)
        for i, (kind, val) in enumerate(units):
            proto = self.protos[(("syl", val) if kind == "syllable" else ("eng", val))]
            x[5 * i + 1:5 * i + 4] += proto[None, :]
            x[5 * i + 4] -= proto * 0.2  # deterministic distractor
        return {
            "feats": x, "length": T, "main": lab["main"], "onset": lab["onset"],
            "final": lab["final"], "tone": lab["tone"], "aux_mask": lab["aux_mask"],
            "duration_ms": int(T * 40), "slice": "synthetic", "units": units,
        }

    def split(self):
        rng = np.random.default_rng(SEED + 7)
        train = [self._sample(rng) for _ in range(self.n_train)]
        val = [self._sample(rng) for _ in range(self.n_val)]
        return train, val


def collate_examples(examples: list[dict], device: str, with_feats: bool = False) -> dict:
    import torch
    maxT = max(e["feats"].shape[0] for e in examples) if with_feats else 0
    batch = {"main": [], "onset": [], "final": [], "tone": [], "aux_mask": [],
             "main_t": [], "onset_t": [], "final_t": [], "tone_t": [], "aux_t": [], "mask_t": []}
    if with_feats:
        x = torch.zeros(len(examples), maxT, N_MELS, dtype=torch.float32)
        lens = torch.zeros(len(examples), dtype=torch.long)
    for i, e in enumerate(examples):
        if with_feats:
            tlen = int(e["feats"].shape[0])
            x[i, :tlen] = torch.from_numpy(e["feats"])
            lens[i] = tlen
        batch["main_t"].extend(e["main"]); batch["onset_t"].extend(e["onset"])
        batch["final_t"].extend(e["final"]); batch["tone_t"].extend(e["tone"])
        batch["aux_t"].extend(e["aux_mask"])
        batch["main"].append(len(e["main"]))
    out = {
        "main_t": torch.tensor(batch["main_t"], dtype=torch.long),
        "main_l": torch.tensor(batch["main"], dtype=torch.long),
        "onset_t": torch.tensor(batch["onset_t"], dtype=torch.long),
        "final_t": torch.tensor(batch["final_t"], dtype=torch.long),
        "tone_t": torch.tensor(batch["tone_t"], dtype=torch.long),
        "aux_mask_t": torch.tensor(batch["aux_t"], dtype=torch.long),
        "examples": examples,
    }
    if with_feats:
        out["x"] = x.to(device); out["lens"] = lens
    return out


def forward_loss(model, batch: dict, device: str):
    import torch
    import torch.nn.functional as F
    x = batch["x"]; lens = batch["lens"]
    logits = model(x)
    logp_main = F.log_softmax(logits["main"], dim=-1).transpose(0, 1)  # T,B,C
    T = logp_main.shape[0]
    # Exact encoder output length: ceil(ceil(T/2)/2)
    out_lens = torch.tensor([max(1, (int(l) + 1) // 2) for l in lens.tolist()], dtype=torch.long)
    out_lens = (out_lens + 1) // 2
    out_lens = torch.clamp(out_lens, min=1, max=T)
    ctc = torch.nn.CTCLoss(blank=0, zero_infinity=True)
    main_loss = ctc(logp_main, batch["main_t"], out_lens, batch["main_l"])
    # Auxiliary cross-entropy at forced-aligned frames (Cantonese tokens only).
    aux_sum = logp_main.new_zeros(())
    aux_n = 0
    main_logp_np = logp_main.detach().cpu().numpy()
    main_l = batch["main_l"].cpu().numpy()
    offset = 0
    onset_t = batch["onset_t"].cpu().numpy(); final_t = batch["final_t"].cpu().numpy()
    tone_t = batch["tone_t"].cpu().numpy(); mask_t = batch["aux_mask_t"].cpu().numpy()
    onset_lp = F.log_softmax(logits["onset"], dim=-1)
    final_lp = F.log_softmax(logits["final"], dim=-1)
    tone_lp = F.log_softmax(logits["tone"], dim=-1)
    for b in range(len(main_l)):
        n = int(main_l[b]); olen = int(out_lens[b])
        tgt = batch["main_t"][offset:offset + n].cpu().tolist()
        frames = forced_align(main_logp_np[:olen, b, :], tgt)
        if frames is None:
            offset += n
            continue
        idx = []
        ot, ft, tt = [], [], []
        for j, f in enumerate(frames):
            if mask_t[offset + j]:
                idx.append(f)
                ot.append(int(onset_t[offset + j])); ft.append(int(final_t[offset + j])); tt.append(int(tone_t[offset + j]))
        if idx:
            it = torch.tensor(idx, dtype=torch.long, device=device)
            aux_sum = aux_sum - (
                onset_lp[b, it, torch.tensor(ot, device=device)].mean()
                + final_lp[b, it, torch.tensor(ft, device=device)].mean()
                + tone_lp[b, it, torch.tensor(tt, device=device)].mean()
            )
            aux_n += 1
        offset += n
    aux_loss = aux_sum / max(1, aux_n)
    loss = main_loss + 0.3 * aux_loss
    return loss, main_loss.detach(), aux_loss.detach(), logits, out_lens


def greedy_unit_ids(logits_main: torch.Tensor, lengths: torch.Tensor) -> list[list[int]]:
    out = []
    am = logits_main.argmax(-1).cpu().tolist()
    for i, n in enumerate(lengths.tolist()):
        ids, prev = [], None
        for v in am[i][:n]:
            if v != 0 and v != prev:
                ids.append(v)
            prev = v
        out.append(ids)
    return out


def edit_distance(a: list[int], b: list[int]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def evaluate(model, examples: list[dict], device: str, batch_size: int = 8) -> dict:
    import torch
    model.eval()
    losses = []
    ed = ref = 0
    with torch.no_grad():
        for start in range(0, len(examples), batch_size):
            batch_ex = examples[start:start + batch_size]
            batch = collate_examples(batch_ex, device, with_feats=True)
            loss, mloss, aloss, logits, out_lens = forward_loss(model, batch, device)
            losses.append(float(loss.item()))
            preds = greedy_unit_ids(logits["main"], out_lens)
            for p, e in zip(preds, batch_ex):
                ed += edit_distance(p, e["main"]); ref += len(e["main"])
    model.train()
    return {"val_loss": float(np.mean(losses)) if losses else None,
            "val_unit_cer": float(ed / max(1, ref)),
            "val_units": int(ref)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", choices=["none", "synthetic"], default="none")
    ap.add_argument("--manifest", default="")
    ap.add_argument("--clips", default="")
    ap.add_argument("--out-dir", default="runs/stt")
    ap.add_argument("--device", default="cuda" if False else "cpu")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--steps", type=int, default=0, help="max optimizer steps total (0 = unlimited)")
    ap.add_argument("--max-seconds", type=float, default=0.0, help="wall-clock budget (0 = unlimited)")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--val-fraction", type=float, default=0.1)
    ap.add_argument("--max-clips", type=int, default=0)
    ap.add_argument("--input-mean", type=float, default=None)
    ap.add_argument("--input-std", type=float, default=None)
    ap.add_argument("--resume", default="")
    ap.add_argument("--max-gpu-hours", type=float, default=25.0)
    ap.add_argument("--full-hours", type=float, default=196.657)
    ap.add_argument("--export", default="", help="also export int8 model bin after training")
    ap.add_argument("--no-amp", action="store_true")
    args = ap.parse_args()

    import torch
    import torch.nn.functional as F
    set_seed(args.seed)
    device = args.device if (args.device != "cuda" or torch.cuda.is_available()) else "cpu"
    if args.device == "cuda" and device != "cuda":
        print("CUDA requested but not available; using cpu", flush=True)
    vocab = load_vocab()
    cfg = config_from_vocab(vocab)
    resume_ck = None
    input_mean, input_std = cfg.input_mean, cfg.input_std
    have_resume_stats = False
    if args.resume:
        resume_ck = torch.load(args.resume, map_location="cpu", weights_only=True)
        if "input_mean" in resume_ck and "input_std" in resume_ck:
            input_mean = float(resume_ck["input_mean"])
            input_std = float(resume_ck["input_std"])
            have_resume_stats = True
    if args.input_mean is not None:
        input_mean = float(args.input_mean)
    if args.input_std is not None:
        input_std = float(args.input_std)
    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)

    all_examples = []
    subset_hours = None
    dropped_rows = {"bad_labels": 0, "missing_audio": 0, "decode_failed": 0, "empty_features": 0}
    if args.fixture == "synthetic":
        fx = SyntheticFixture(vocab)
        train_ex, val_ex = fx.split()
        input_mean, input_std = 0.0, 1.0
        dataset_desc = "synthetic prototype fixture (NOT speech; smoke only)"
    else:
        if not args.manifest:
            raise SystemExit("--manifest required unless --fixture synthetic")
        rows = load_manifest(Path(args.manifest))
        if args.max_clips:
            rows = rows[: args.max_clips]
        clips = Path(args.clips).expanduser() if args.clips else None
        wanted = [r for r in rows]
        # Compute normalization stats from a bounded audio sample before featurizing,
        # unless resumed weights already define the normalization contract.
        if not have_resume_stats and (args.input_mean is None or args.input_std is None):
            srng = random.Random(args.seed)
            sample_rows = srng.sample(wanted, min(24, len(wanted)))
            waves = []
            for r in sample_rows:
                p = Path(r["path"]); p = p if p.is_absolute() or clips is None else clips / p
                if p.exists():
                    try:
                        waves.append(decode_audio(p))
                    except Exception:
                        pass
            if waves:
                input_mean, input_std = compute_mel_stats(waves)
        import tempfile  # noqa: F401
        cached = {}
        for idx, r in enumerate(wanted):
            e = make_example(r, vocab, clips)
            if e is None:
                dropped_rows["bad_labels"] += 1
                continue
            p_audio = Path(e["path"])
            if not p_audio.exists():
                dropped_rows["missing_audio"] += 1
                continue
            try:
                w = decode_audio(p_audio)
            except Exception as exc:
                if dropped_rows["decode_failed"] == 0:
                    print(f"audio decode failed: {exc}", flush=True)
                dropped_rows["decode_failed"] += 1
                continue
            feats = log_mel(w, input_mean, input_std)
            if feats.shape[0] == 0:
                dropped_rows["empty_features"] += 1
                continue
            e["feats"] = feats
            e.pop("path", None)
            all_examples.append(e)
        if any(dropped_rows.values()):
            print(f"dropped rows: {dropped_rows}", flush=True)
        if not all_examples:
            raise SystemExit("no usable audio examples (check --clips/--manifest and ffmpeg/soundfile)")
        rng = random.Random(args.seed); rng.shuffle(all_examples)
        nval = max(1, min(len(all_examples) // 5, int(len(all_examples) * args.val_fraction))) if len(all_examples) > 1 else 0
        val_ex, train_ex = all_examples[:nval], all_examples[nval:]
        total_ms = sum(e["duration_ms"] for e in all_examples)
        subset_hours = total_ms / 3600000.0 if total_ms > 0 else None
        dataset_desc = f"manifest={args.manifest} clips={len(all_examples)}"

    model = build_torch_model(cfg).to(device)
    nparams = count_params(model)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    start_step = 0
    history = []
    if resume_ck is not None:
        ck = resume_ck
        model.load_state_dict(ck["state_dict"])
        if "optimizer" in ck:
            opt.load_state_dict(ck["optimizer"])
        start_step = int(ck.get("step", 0))
        history = ck.get("history", [])
        print(f"resumed {args.resume} step={start_step} input_mean={input_mean:.4f} input_std={input_std:.4f}", flush=True)

    use_amp = (device == "cuda" and not args.no_amp)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    t0 = time.time()
    step = start_step
    epoch_losses = []
    stop_reason = "epochs"
    for epoch in range(args.epochs):
        if args.fixture == "synthetic":
            random.Random(args.seed + epoch).shuffle(train_ex)
        else:
            random.Random(args.seed + epoch).shuffle(train_ex)
        ep_losses = []
        for start in range(0, len(train_ex), args.batch):
            batch_ex = train_ex[start:start + args.batch]
            if not batch_ex:
                continue
            batch = collate_examples(batch_ex, device, with_feats=True)
            opt.zero_grad(set_to_none=True)
            if use_amp:
                with torch.amp.autocast("cuda", dtype=torch.float16):
                    loss, main_loss, aux_loss, logits, out_lens = forward_loss(model, batch, device)
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                scaler.step(opt); scaler.update()
            else:
                loss, main_loss, aux_loss, logits, out_lens = forward_loss(model, batch, device)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                opt.step()
            step += 1
            ep_losses.append(float(loss.item())); epoch_losses.append(float(loss.item()))
            elapsed = time.time() - t0
            if step % 10 == 0 or step == 1:
                print(f"epoch={epoch} step={step} loss={float(loss.item()):.4f} main={float(main_loss):.4f} aux={float(aux_loss):.4f} elapsed={elapsed:.1f}s", flush=True)
            if args.steps and step >= args.steps:
                stop_reason = "steps"; break
            if args.max_seconds and elapsed >= args.max_seconds:
                stop_reason = "max_seconds"; break
        val = evaluate(model, val_ex, device, batch_size=args.batch) if val_ex else {}
        rec = {"epoch": epoch + 1, "step": step, "train_loss_mean": float(np.mean(ep_losses)) if ep_losses else None, **val}
        history.append(rec)
        print("epoch_eval", json.dumps(rec), flush=True)
        ckpt = {
            "state_dict": model.state_dict(), "optimizer": opt.state_dict(),
            "step": step, "epoch": epoch + 1, "history": history,
            "config": asdict(cfg), "input_mean": input_mean, "input_std": input_std,
            "vocab_sha256": vocab["vocab_sha256"], "token_version": vocab["token_version"],
            "dataset": dataset_desc, "seed": args.seed,
        }
        torch.save(ckpt, out_dir / "checkpoint.pt")
        torch.save(ckpt, out_dir / f"epoch_{epoch + 1:03d}.pt")
        if stop_reason != "epochs":
            break
        if args.max_gpu_hours and device == "cuda":
            gpu_h = (time.time() - t0) / 3600.0
            if gpu_h >= args.max_gpu_hours:
                stop_reason = "max_gpu_hours"; print("stop: max_gpu_hours", flush=True); break

    elapsed = time.time() - t0
    val = history[-1] if history else {}
    summary = {
        "script": "stt_train.py",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": dataset_desc,
        "fixture": args.fixture != "none",
        "device": device,
        "torch": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "params": nparams,
        "epochs_requested": args.epochs,
        "steps_executed": step,
        "train_seconds": round(elapsed, 3),
        "input_mean": input_mean, "input_std": input_std,
        "dropped_rows": dropped_rows,
        "train_items": len(train_ex), "val_items": len(val_ex),
        "loss_first": epoch_losses[0] if epoch_losses else None,
        "loss_last": epoch_losses[-1] if epoch_losses else None,
        "loss_mean_last_20": float(np.mean(epoch_losses[-20:])) if epoch_losses else None,
        "stop_reason": stop_reason,
        "history": history,
        "checkpoint": str(out_dir / "checkpoint.pt"),
        "is_gate_pass": False,
        "status": "synthetic smoke only; NOT speech/M1 gate" if args.fixture != "none" else "training run; gate requires M0 PASS + real data",
    }
    if subset_hours and elapsed > 0 and args.fixture == "none" and device == "cuda":
        spd = subset_hours / (elapsed / 3600.0) if elapsed else None
        summary["subset_hours"] = round(subset_hours, 4)
        summary["projected_full_train_gpu_hours"] = round(args.full_hours / spd, 2) if spd else None
        summary["projection_note"] = "linear projection from this subset wall time; estimate, not a measured full-train time"
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.export:
        ex = write_model_bin(model, cfg, vocab, Path(args.export), input_mean, input_std)
        summary["export"] = ex
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("device", "params", "steps_executed", "train_seconds",
                                                "loss_first", "loss_last", "stop_reason", "status")}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
