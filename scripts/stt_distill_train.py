#!/usr/bin/env python3
"""Stage 3 STT knowledge distillation: sequence-level pseudo-labels + frame-level KL.

Hard targets come from the distilled manifest (Qwen3-ASR-0.6B-Cantonese-HK pseudo-labels
or human labels mapped to student factorized units). Each row may carry a `soft` path to
float16 [T_student, 683] teacher probabilities from scripts/teacher_ctc_soft.py; training
adds a temperature-scaled KL term on the student main head alongside CTC + aux CE.

Usage:
  python scripts/stt_distill_train.py --manifest D:/.../distill_train_soft.jsonl \
      --out-dir D:/.../runs/stt-distill --device cuda --epochs 20 --kd-weight 0.5
"""
from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_features import N_MELS, compute_mel_stats, log_mel  # noqa: E402
from stt_model import build_torch_model, config_from_vocab, count_params, write_model_bin  # noqa: E402
from stt_train import (SEED, collate_examples, decode_audio, evaluate, forward_loss,  # noqa: E402
                       load_manifest, make_example, set_seed)
from stt_vocab import load_vocab  # noqa: E402


def expected_student_frames(t_in: int) -> int:
    return ((t_in + 1) // 2 + 1) // 2


def collate_with_soft(examples: list[dict], device: str, n_classes: int):
    out = collate_examples(examples, device, with_feats=True)
    t_in = out["x"].shape[1]
    t_out = expected_student_frames(t_in)
    b = len(examples)
    soft = np.zeros((b, t_out, n_classes), dtype=np.float32)
    mask = np.zeros((b, t_out), dtype=np.float32)
    for i, e in enumerate(examples):
        arr = np.load(e["soft"]).astype(np.float32)
        exp = expected_student_frames(int(e["feats"].shape[0]))
        if arr.shape[0] != exp or arr.shape[1] != n_classes:
            raise ValueError(f"soft shape {arr.shape} != expected ({exp}, {n_classes}) for {e.get('sentence_id')}")
        n = min(t_out, arr.shape[0])
        soft[i, :n] = arr[:n]
        mask[i, :n] = 1.0
    import torch
    out["soft"] = torch.from_numpy(soft).to(device)
    out["soft_mask"] = torch.from_numpy(mask).to(device)
    return out


def kd_loss(logits_main, soft, soft_mask, temperature: float):
    import torch
    import torch.nn.functional as F
    logits = logits_main.float()
    if temperature != 1.0:
        logp_s = F.log_softmax(logits / temperature, dim=-1)
        p_t = soft.pow(1.0 / temperature)
        p_t = p_t / p_t.sum(dim=-1, keepdim=True).clamp_min(1e-9)
    else:
        logp_s = F.log_softmax(logits, dim=-1)
        p_t = soft / soft.sum(dim=-1, keepdim=True).clamp_min(1e-9)
    logp_t = torch.log(p_t.clamp_min(1e-9))
    kl = (p_t * (logp_t - logp_s)).sum(dim=-1)
    m = soft_mask
    return (kl * m).sum() / m.sum().clamp_min(1.0) * (temperature * temperature)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out-dir", default="D:/stt-data/runs/stt-distill")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--steps", type=int, default=0)
    ap.add_argument("--max-seconds", type=float, default=0.0)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--val-fraction", type=float, default=0.08)
    ap.add_argument("--kd-weight", type=float, default=0.5)
    ap.add_argument("--kd-temp", type=float, default=2.0)
    ap.add_argument("--max-clips", type=int, default=0)
    ap.add_argument("--export", default="")
    ap.add_argument("--no-amp", action="store_true")
    args = ap.parse_args()
    import torch
    import torch.nn.functional as F
    set_seed(args.seed)
    device = args.device if (args.device != "cuda" or torch.cuda.is_available()) else "cpu"
    vocab = load_vocab()
    cfg = config_from_vocab(vocab)
    n_classes = cfg.main_classes
    rows = load_manifest(Path(args.manifest))
    if args.max_clips:
        rows = rows[: args.max_clips]
    input_mean, input_std = cfg.input_mean, cfg.input_std
    srng = random.Random(args.seed)
    sample_rows = srng.sample(rows, min(24, len(rows)))
    waves = []
    for r in sample_rows:
        try:
            waves.append(decode_audio(Path(r["path"])))
        except Exception:
            pass
    if waves:
        input_mean, input_std = compute_mel_stats(waves)
    examples = []
    dropped = {"bad_labels": 0, "no_soft": 0, "decode": 0, "empty": 0}
    t0 = time.time()
    for idx, r in enumerate(rows):
        e = make_example(r, vocab, None)
        if e is None:
            dropped["bad_labels"] += 1; continue
        if not r.get("soft") or not Path(r["soft"]).exists():
            dropped["no_soft"] += 1; continue
        try:
            w = decode_audio(Path(e["path"]))
        except Exception:
            dropped["decode"] += 1; continue
        feats = log_mel(w, input_mean, input_std)
        if feats.shape[0] == 0:
            dropped["empty"] += 1; continue
        e["feats"] = feats
        e["soft"] = r["soft"]
        e["sentence_id"] = r.get("sentence_id", "")
        e["duration_ms"] = int(r.get("duration_ms", 0))
        e.pop("path", None)
        examples.append(e)
        if idx % 200 == 0:
            print(f"featurize {idx}/{len(rows)} kept={len(examples)} t={time.time()-t0:.0f}s", flush=True)
    if not examples:
        raise SystemExit("no usable examples with soft targets")
    rng = random.Random(args.seed); rng.shuffle(examples)
    nval = max(1, min(len(examples) // 5, int(len(examples) * args.val_fraction))) if len(examples) > 1 else 0
    val_ex, train_ex = examples[:nval], examples[nval:]
    print(f"featurized {len(examples)} train={len(train_ex)} val={len(val_ex)} mean={input_mean:.3f} std={input_std:.3f}", flush=True)

    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    model = build_torch_model(cfg).to(device)
    nparams = count_params(model)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    use_amp = device == "cuda" and not args.no_amp
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    step = 0; epoch_losses = []; kd_history = []; history = []; stop_reason = "epochs"
    t_start = time.time()
    for epoch in range(args.epochs):
        random.Random(args.seed + epoch).shuffle(train_ex)
        ep_losses, ep_kd = [], []
        for start in range(0, len(train_ex), args.batch):
            batch_ex = train_ex[start:start + args.batch]
            if not batch_ex:
                continue
            batch = collate_with_soft(batch_ex, device, n_classes)
            opt.zero_grad(set_to_none=True)
            if use_amp:
                with torch.amp.autocast("cuda", dtype=torch.float16):
                    loss, main_loss, aux_loss, logits, out_lens = forward_loss(model, batch, device)
                    kd = kd_loss(logits["main"], batch["soft"], batch["soft_mask"], args.kd_temp)
                    total = loss + args.kd_weight * kd
                scaler.scale(total).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                scaler.step(opt); scaler.update()
            else:
                loss, main_loss, aux_loss, logits, out_lens = forward_loss(model, batch, device)
                kd = kd_loss(logits["main"], batch["soft"], batch["soft_mask"], args.kd_temp)
                total = loss + args.kd_weight * kd
                total.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                opt.step()
            step += 1
            li = float(total.item()); ep_losses.append(li); epoch_losses.append(li)
            ep_kd.append(float(kd.item())); kd_history.append(float(kd.item()))
            elapsed = time.time() - t_start
            if step % 10 == 0 or step == 1:
                print(f"epoch={epoch} step={step} loss={li:.4f} ctc={float(loss.item()):.4f} kd={float(kd.item()):.4f} elapsed={elapsed:.1f}s", flush=True)
            if args.steps and step >= args.steps:
                stop_reason = "steps"; break
            if args.max_seconds and elapsed >= args.max_seconds:
                stop_reason = "max_seconds"; break
        val = evaluate(model, val_ex, device, batch_size=args.batch) if val_ex else {}
        rec = {"epoch": epoch + 1, "step": step, "train_loss_mean": float(np.mean(ep_losses)) if ep_losses else None,
               "kd_mean": float(np.mean(ep_kd)) if ep_kd else None, **val}
        history.append(rec)
        print("epoch_eval", json.dumps(rec), flush=True)
        ckpt = {"state_dict": model.state_dict(), "optimizer": opt.state_dict(),
                "step": step, "epoch": epoch + 1, "history": history,
                "config": asdict(cfg), "input_mean": input_mean, "input_std": input_std,
                "vocab_sha256": vocab["vocab_sha256"], "token_version": vocab["token_version"],
                "dataset": f"distill manifest={args.manifest}", "seed": args.seed}
        torch.save(ckpt, out_dir / "checkpoint.pt")
        torch.save(ckpt, out_dir / f"epoch_{epoch + 1:03d}.pt")
        if stop_reason != "epochs":
            break
    elapsed = time.time() - t_start
    summary = {
        "script": "stt_distill_train.py", "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "manifest": args.manifest, "device": device, "torch": torch.__version__,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "params": nparams, "steps_executed": step, "epochs_requested": args.epochs,
        "train_seconds": round(elapsed, 3), "input_mean": input_mean, "input_std": input_std,
        "dropped": dropped, "train_items": len(train_ex), "val_items": len(val_ex),
        "kd_weight": args.kd_weight, "kd_temp": args.kd_temp,
        "loss_first": epoch_losses[0] if epoch_losses else None,
        "loss_last": epoch_losses[-1] if epoch_losses else None,
        "kd_first": kd_history[0] if kd_history else None,
        "kd_last": kd_history[-1] if kd_history else None,
        "stop_reason": stop_reason, "history": history,
        "checkpoint": str(out_dir / "checkpoint.pt"),
        "is_gate_pass": False,
        "status": "distillation run; M0 gate still FAIL/BLOCKED (not an M1/M3 gate pass)",
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.export:
        ex = write_model_bin(model, cfg, vocab, Path(args.export), input_mean, input_std)
        summary["export"] = ex
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("device", "params", "steps_executed", "train_seconds",
                                               "loss_first", "loss_last", "kd_first", "kd_last",
                                               "stop_reason")}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
