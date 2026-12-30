#!/usr/bin/env python3
"""Stage 3 STT v2 trainer: combined FLEURS+CV data, no frame-KD, anti-overfitting.

Key changes vs stt_distill_train.py (per Gemini-4-Neon / Muse advice, 2026-12-30):
- mixed manifests with weighted repeats (FLEURS 2x, FLEURS Latin rows 8x, CV 1x)
- SpecAugment (freq/time masks), feature Gaussian noise, random speed perturbation
  of the feature axis, dropout in encoder blocks
- CTC + low-weight aux CE (default 0.1), no noisy wav2vec2 frame KL
- AdamW + warmup + cosine decay, gradient clipping, EMA weights
- external speaker-disjoint dev eval every epoch, save best checkpoint
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import random
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_features import N_MELS, compute_mel_stats, log_mel  # noqa: E402
from stt_model import build_torch_model, config_from_vocab, count_params, write_model_bin  # noqa: E402
from stt_train import (SEED, collate_examples, decode_audio, evaluate, forced_align,  # noqa: E402
                       greedy_unit_ids, load_manifest, make_example, set_seed)
from stt_vocab import load_vocab  # noqa: E402


def forced_align_peak(logp: np.ndarray, targets: list[int]):
    """Viterbi forced align; return peak main-logp frame inside each token segment."""
    T, L = logp.shape[0], len(targets)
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
        for s_i in range(S):
            best = dp[t - 1, s_i]; arg = s_i
            if s_i >= 1 and dp[t - 1, s_i - 1] > best:
                best = dp[t - 1, s_i - 1]; arg = s_i - 1
            if s_i >= 2 and ext[s_i] != 0 and ext[s_i] != ext[s_i - 2] and dp[t - 1, s_i - 2] > best:
                best = dp[t - 1, s_i - 2]; arg = s_i - 2
            if best > NEG / 2:
                dp[t, s_i] = best + logp[t, ext[s_i]]
                bp[t, s_i] = arg
    finals = [S - 1]
    if S >= 2 and dp[T - 1, S - 2] > dp[T - 1, S - 1]:
        finals.append(S - 2)
    s_i = max(finals, key=lambda x: dp[T - 1, x])
    if dp[T - 1, s_i] <= NEG / 2:
        return None
    path = [0] * T
    path[T - 1] = s_i
    for t in range(T - 1, 0, -1):
        s_i = int(bp[t, s_i])
        if s_i < 0:
            return None
        path[t - 1] = s_i
    groups: dict[int, list[int]] = {}
    for t, st in enumerate(path):
        if st % 2 == 1:
            groups.setdefault((st - 1) // 2, []).append(t)
    if len(groups) != L:
        return None
    return [max(groups[i], key=lambda t: logp[t, targets[i]]) for i in range(L)]


def forward_loss_v2(model, batch: dict, device: str, aux_weight: float, tone_ctc_weight: float = 0.0, peak_align: bool = False):
    import torch
    import torch.nn.functional as F
    x = batch["x"]; lens = batch["lens"]
    logits = model(x)
    logp_main = F.log_softmax(logits["main"], dim=-1).transpose(0, 1)
    T = logp_main.shape[0]
    out_lens = torch.tensor([max(1, (int(l) + 1) // 2) for l in lens.tolist()], dtype=torch.long)
    out_lens = (out_lens + 1) // 2
    out_lens = torch.clamp(out_lens, min=1, max=T)
    ctc = torch.nn.CTCLoss(blank=0, zero_infinity=True)
    main_loss = ctc(logp_main, batch["main_t"], out_lens, batch["main_l"])
    aux_loss = logp_main.new_zeros(())
    if aux_weight > 0:
        aux_sum = logp_main.new_zeros(()); aux_n = 0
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
            frames = (forced_align_peak if peak_align else forced_align)(main_logp_np[:olen, b, :], tgt)
            if frames is None:
                offset += n; continue
            idx, ot, ft, tt = [], [], [], []
            for j, f in enumerate(frames):
                if mask_t[offset + j]:
                    idx.append(f); ot.append(int(onset_t[offset + j]))
                    ft.append(int(final_t[offset + j])); tt.append(int(tone_t[offset + j]))
            if idx:
                it = torch.tensor(idx, dtype=torch.long, device=device)
                aux_sum = aux_sum - (
                    onset_lp[b, it, torch.tensor(ot, device=device)].mean()
                    + final_lp[b, it, torch.tensor(ft, device=device)].mean())
                if tone_ctc_weight <= 0:
                    aux_sum = aux_sum - tone_lp[b, it, torch.tensor(tt, device=device)].mean()
                aux_n += 1
            offset += n
        aux_loss = aux_sum / max(1, aux_n)
    tone_ctc = logp_main.new_zeros(())
    if tone_ctc_weight > 0:
        logp_tone = F.log_softmax(logits["tone"], dim=-1).transpose(0, 1)
        tone_ctc = ctc(logp_tone, batch["tone_ctc_t"], out_lens, batch["tone_ctc_l"])
    loss = main_loss + aux_weight * aux_loss + tone_ctc_weight * tone_ctc
    return loss, main_loss.detach(), aux_loss.detach(), logits, out_lens


def augment_features(feats16: np.ndarray, args, rng: random.Random):
    import torch
    import torch.nn.functional as F
    f = feats16.astype(np.float32)
    T = f.shape[0]
    if args.speed_perturb:
        factor = rng.choice([0.9, 0.95, 1.0, 1.05, 1.1])
        if factor != 1.0:
            new_t = max(8, int(round(T / factor)))
            if new_t >= 2 * max(1, 4):  # keep at least 2 frames per rough token budget
                t = torch.from_numpy(f).T.unsqueeze(0)  # [1,80,T]
                f = F.interpolate(t, size=new_t, mode="linear", align_corners=False)[0].T.numpy()
    if args.specaug:
        # frequency masks
        for _ in range(args.freq_mask):
            w = rng.randint(0, args.freq_width)
            if w > 0:
                f0 = rng.randint(0, max(0, N_MELS - w))
                f[:, f0:f0 + w] = 0.0
        # time masks
        Tn = f.shape[0]
        for _ in range(args.time_mask):
            w = rng.randint(0, max(1, int(Tn * args.time_frac)))
            if w > 0:
                t0 = rng.randint(0, max(0, Tn - w))
                f[t0:t0 + w, :] = 0.0
    if args.feat_noise > 0 and rng.random() < args.noise_prob:
        f = f + np.array(np.random.default_rng(rng.randint(0, 2**31 - 1)).normal(0, args.feat_noise, f.shape), dtype=np.float32)
    return f


def collate_v2(examples: list[dict], device: str, args, train: bool, rng: random.Random):
    import torch
    fmax = max(int(e["feats16"].shape[0]) if "feats16" in e else int(e["feats"].shape[0]) for e in examples)
    if train and args.speed_perturb:
        fmax = int(fmax / 0.9) + 8
    x = np.zeros((len(examples), fmax, N_MELS), dtype=np.float32)
    lens = []
    for i, e in enumerate(examples):
        if train:
            f = augment_features(e["feats16"], args, rng)
        else:
            f = e["feats"].astype(np.float32)
        n = min(fmax, f.shape[0])
        x[i, :n] = f[:n]
        lens.append(n)
    batch = {
        "x": torch.from_numpy(x).to(device),
        "lens": torch.tensor(lens, dtype=torch.long),
        "main_t": torch.tensor([v for e in examples for v in e["main"]], dtype=torch.long),
        "main_l": torch.tensor([len(e["main"]) for e in examples], dtype=torch.long),
        "onset_t": torch.tensor([v for e in examples for v in e["onset"]], dtype=torch.long),
        "final_t": torch.tensor([v for e in examples for v in e["final"]], dtype=torch.long),
        "tone_t": torch.tensor([v for e in examples for v in e["tone"]], dtype=torch.long),
        "aux_mask_t": torch.tensor([v for e in examples for v in e["aux_mask"]], dtype=torch.long),
    }
    tone_ctc_t = []; tone_ctc_l = []
    for e in examples:
        seq = [t for t, m in zip(e["tone"], e["aux_mask"]) if m]
        tone_ctc_t.extend(seq); tone_ctc_l.append(len(seq))
    batch["tone_ctc_t"] = torch.tensor(tone_ctc_t, dtype=torch.long)
    batch["tone_ctc_l"] = torch.tensor(tone_ctc_l, dtype=torch.long)
    return batch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifests", required=True, help="comma-separated JSONL manifests")
    ap.add_argument("--eval-manifest", default="D:/stt-data/fleurs-yue/prepared/validation_units.jsonl")
    ap.add_argument("--eval-limit", type=int, default=100)
    ap.add_argument("--out-dir", default="D:/stt-data/runs/stt-v2")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--steps", type=int, default=0)
    ap.add_argument("--max-seconds", type=float, default=0.0)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--grad-accum", type=int, default=1)
    ap.add_argument("--lr", type=float, default=7e-4)
    ap.add_argument("--weight-decay", type=float, default=0.02)
    ap.add_argument("--warmup-steps", type=int, default=600)
    ap.add_argument("--min-lr-frac", type=float, default=0.05)
    ap.add_argument("--aux-weight", type=float, default=0.1)
    ap.add_argument("--tone-ctc-weight", type=float, default=0.0)
    ap.add_argument("--peak-align", action="store_true", help="supervise aux at main CTC peak frame per token")
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--specaug", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--freq-mask", type=int, default=2)
    ap.add_argument("--freq-width", type=int, default=12)
    ap.add_argument("--time-mask", type=int, default=2)
    ap.add_argument("--time-frac", type=float, default=0.15)
    ap.add_argument("--feat-noise", type=float, default=0.08)
    ap.add_argument("--noise-prob", type=float, default=0.5)
    ap.add_argument("--speed-perturb", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--repeat-fleurs", type=int, default=2)
    ap.add_argument("--repeat-fleurs-english", type=int, default=8)
    ap.add_argument("--repeat-cv", type=int, default=1)
    ap.add_argument("--ema-decay", type=float, default=0.999)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--max-clips", type=int, default=0, help="debug: limit unique rows per manifest")
    ap.add_argument("--export", default="")
    ap.add_argument("--init-checkpoint", default="", help="load model weights (fine-tune)")
    ap.add_argument("--input-mean", type=float, default=None)
    ap.add_argument("--input-std", type=float, default=None)
    args = ap.parse_args()
    import torch
    set_seed(args.seed)
    device = args.device if (args.device != "cuda" or torch.cuda.is_available()) else "cpu"
    vocab = load_vocab()
    cfg = replace(config_from_vocab(vocab), dropout=args.dropout)
    n_classes = cfg.main_classes
    manifest_paths = [Path(p) for p in args.manifests.split(",") if p.strip()]
    rows = []
    for mp in manifest_paths:
        rr = load_manifest(mp)
        if args.max_clips:
            rr = rr[: args.max_clips]
        rows.extend(rr)
    print(f"manifests={[str(p) for p in manifest_paths]} rows={len(rows)}", flush=True)
    # Compute mel normalization stats from a bounded sample.
    srng = random.Random(args.seed)
    sample_rows = srng.sample(rows, min(32, len(rows)))
    waves = []
    for r in sample_rows:
        try:
            waves.append(decode_audio(Path(r["path"])))
        except Exception:
            pass
    input_mean, input_std = compute_mel_stats(waves) if waves else (cfg.input_mean, cfg.input_std)
    if args.input_mean is not None:
        input_mean = float(args.input_mean)
    if args.input_std is not None:
        input_std = float(args.input_std)
    print(f"input_mean={input_mean:.4f} input_std={input_std:.4f} device={device}", flush=True)
    examples = []
    dropped = {"bad_labels": 0, "decode": 0, "empty": 0, "short": 0}
    t0 = time.time()
    for i, r in enumerate(rows):
        e = make_example(r, vocab, None)
        if e is None:
            dropped["bad_labels"] += 1; continue
        try:
            w = decode_audio(Path(e["path"]))
        except Exception:
            dropped["decode"] += 1; continue
        if w.size < 1600:  # < 0.1 s
            dropped["short"] += 1; continue
        feats = log_mel(w, input_mean, input_std)
        if feats.shape[0] < 4:
            dropped["empty"] += 1; continue
        e["feats16"] = feats.astype(np.float16)
        e["duration_ms"] = int(r.get("duration_ms", 0))
        e["sentence_id"] = r.get("sentence_id", "")
        e["has_english"] = any(m == 0 for m in e["aux_mask"])
        e.pop("path", None)
        examples.append(e)
        if i % 1000 == 0:
            print(f"featurize {i}/{len(rows)} kept={len(examples)} t={time.time()-t0:.0f}s", flush=True)
    if not examples:
        raise SystemExit("no usable examples")
    # Weighted repeats by source/slice.
    train_list = []
    for e in examples:
        sid = e.get("sentence_id", "")
        if sid.startswith("fleurs_yue_train"):
            rep = args.repeat_fleurs_english if e.get("has_english") else args.repeat_fleurs
        elif sid.startswith("fleurs_en_train"):
            rep = args.repeat_fleurs_english
        elif sid.startswith("cv_yue_"):
            rep = args.repeat_cv
        else:
            rep = 1
        train_list.extend([e] * max(1, rep))
    hours_unique = sum(e["duration_ms"] for e in examples) / 3600000.0
    print(f"featurized unique={len(examples)} ({hours_unique:.2f}h) train_list={len(train_list)} dropped={dropped} "
          f"elapsed={time.time()-t0:.0f}s", flush=True)
    # External eval examples (float32 feats, no augmentation).
    eval_examples = []
    if args.eval_manifest:
        erows = load_manifest(Path(args.eval_manifest))
        if args.eval_limit:
            erows = erows[: args.eval_limit]
        for r in erows:
            e = make_example(r, vocab, None)
            if e is None:
                continue
            try:
                w = decode_audio(Path(e["path"]))
            except Exception:
                continue
            f = log_mel(w, input_mean, input_std)
            if f.shape[0] < 4:
                continue
            e["feats"] = f.astype(np.float32)
            e.pop("path", None)
            eval_examples.append(e)
        print(f"eval examples={len(eval_examples)}", flush=True)

    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    model = build_torch_model(cfg).to(device)
    if args.init_checkpoint:
        ck0 = torch.load(args.init_checkpoint, map_location="cpu", weights_only=False)
        model.load_state_dict(ck0["state_dict"])
        print(f"initialized from {args.init_checkpoint} step={ck0.get('step')} epoch={ck0.get('epoch')}", flush=True)
    nparams = count_params(model)
    ema_model = copy.deepcopy(model).to(device)
    ema_model.eval()
    ema = {k: v.detach().clone() for k, v in model.state_dict().items()}
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    use_amp = device == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    steps_per_epoch = max(1, math.ceil(len(train_list) / (args.batch * args.grad_accum)))
    total_steps = args.steps if args.steps else args.epochs * steps_per_epoch

    def lr_at(step_idx: int) -> float:
        if args.warmup_steps and step_idx < args.warmup_steps:
            return args.lr * (step_idx + 1) / args.warmup_steps
        prog = (step_idx - args.warmup_steps) / max(1, total_steps - args.warmup_steps)
        prog = min(1.0, max(0.0, prog))
        return args.lr * (args.min_lr_frac + (1.0 - args.min_lr_frac) * 0.5 * (1.0 + math.cos(math.pi * prog)))

    step = 0; epoch_losses = []; history = []; best_cer = 999.0
    t_start = time.time(); stop_reason = "epochs"; rng = random.Random(args.seed)
    for epoch in range(args.epochs):
        model.train()
        order = list(range(len(train_list)))
        rng.shuffle(order)
        # length-bucket batches: sort by frame length within chunks of 64 batches? sort globally, then shuffle batches
        order.sort(key=lambda j: train_list[j]["feats16"].shape[0])
        batches = [order[k:k + args.batch * args.grad_accum] for k in range(0, len(order), args.batch * args.grad_accum)]
        random.Random(args.seed + epoch).shuffle(batches)
        ep_losses = []
        opt.zero_grad(set_to_none=True)
        for bi, chunk in enumerate(batches):
            micro_losses = []
            for gi in range(0, len(chunk), args.batch):
                bex = [train_list[j] for j in chunk[gi:gi + args.batch]]
                if not bex:
                    continue
                b = collate_v2(bex, device, args, train=True, rng=rng)
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        loss, ml, al, logits, olen = forward_loss_v2(model, b, device, args.aux_weight, args.tone_ctc_weight, args.peak_align)
                    scaler.scale(loss / args.grad_accum).backward()
                else:
                    loss, ml, al, logits, olen = forward_loss_v2(model, b, device, args.aux_weight, args.tone_ctc_weight, args.peak_align)
                    (loss / args.grad_accum).backward()
                micro_losses.append(float(loss.item()))
            if use_amp:
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt); scaler.update()
            else:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            for pg in opt.param_groups:
                pg["lr"] = lr_at(step)
            # EMA update
            with torch.no_grad():
                for k, v in model.state_dict().items():
                    if v.is_floating_point():
                        ema[k].mul_(args.ema_decay).add_(v.detach(), alpha=1.0 - args.ema_decay)
                    else:
                        ema[k].copy_(v)
            li = float(np.mean(micro_losses)) if micro_losses else 0.0
            ep_losses.append(li); epoch_losses.append(li)
            elapsed = time.time() - t_start
            if step % 10 == 0 or step == 1:
                print(f"epoch={epoch} step={step} loss={li:.4f} lr={opt.param_groups[0]['lr']:.2e} elapsed={elapsed:.1f}s", flush=True)
            if args.steps and step >= args.steps:
                stop_reason = "steps"; break
            if args.max_seconds and elapsed >= args.max_seconds:
                stop_reason = "max_seconds"; break
        val = evaluate(model, eval_examples, device, batch_size=args.batch) if eval_examples else {}
        ema_model.load_state_dict({k: v.clone() for k, v in ema.items()})
        ema_model.eval()
        val_ema = evaluate(ema_model, eval_examples, device, batch_size=args.batch) if eval_examples else {}
        rec = {"epoch": epoch + 1, "step": step, "train_loss_mean": float(np.mean(ep_losses)) if ep_losses else None,
               "val_model": val, "val_ema": val_ema}
        history.append(rec)
        print("epoch_eval", json.dumps(rec), flush=True)
        # choose EMA if better; save best
        cand_cer = val_ema.get("val_unit_cer") if val_ema else None
        use_ema = cand_cer is not None and (not val.get("val_unit_cer") or cand_cer <= val.get("val_unit_cer"))
        best_here = cand_cer if use_ema else val.get("val_unit_cer")
        if best_here is not None and best_here < best_cer:
            best_cer = float(best_here)
            state = ema if use_ema else model.state_dict()
            ckpt = {"state_dict": {k: v.detach().clone() for k, v in state.items()},
                    "step": step, "epoch": epoch + 1, "history": history,
                    "config": asdict(cfg), "input_mean": input_mean, "input_std": input_std,
                    "vocab_sha256": vocab["vocab_sha256"], "token_version": vocab["token_version"],
                    "seed": args.seed, "used_ema": bool(use_ema), "best_external_unit_cer": best_cer}
            torch.save(ckpt, out_dir / "best.pt")
        torch.save({"state_dict": model.state_dict(), "optimizer": opt.state_dict(), "step": step,
                    "epoch": epoch + 1, "history": history, "config": asdict(cfg),
                    "input_mean": input_mean, "input_std": input_std,
                    "vocab_sha256": vocab["vocab_sha256"], "seed": args.seed},
                   out_dir / "last.pt")
        if stop_reason != "epochs":
            break
    elapsed = time.time() - t_start
    summary = {
        "script": "stt_train_v2.py", "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "manifests": [str(p) for p in manifest_paths], "unique_items": len(examples),
        "unique_hours": round(hours_unique, 4), "train_list_items": len(train_list),
        "train_list_hours": round(sum(train_list[i]["duration_ms"] for i in range(len(train_list))) / 3600000.0, 4),
        "eval_manifest": args.eval_manifest, "eval_items": len(eval_examples),
        "device": device, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "torch": torch.__version__, "params": nparams, "steps_executed": step,
        "epochs_requested": args.epochs, "train_seconds": round(elapsed, 3),
        "input_mean": input_mean, "input_std": input_std, "dropped": dropped,
        "best_external_unit_cer": best_cer, "stop_reason": stop_reason, "history": history,
        "hyperparams": vars(args), "is_gate_pass": False,
        "status": "real-data distillation v2 run; M0 gate still FAIL/BLOCKED (not an M1/M3 gate pass)",
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.export and (out_dir / "best.pt").exists():
        ck = torch.load(out_dir / "best.pt", map_location="cpu", weights_only=False)
        from stt_model import STTConfig
        cfg2 = STTConfig(**{k: v for k, v in ck["config"].items() if k in STTConfig.__dataclass_fields__})
        m = build_torch_model(cfg2)
        m.load_state_dict(ck["state_dict"])
        m.eval()
        ex = write_model_bin(m, cfg2, vocab, Path(args.export), ck["input_mean"], ck["input_std"])
        summary["export"] = ex
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("unique_items", "unique_hours", "train_list_items", "eval_items",
                                               "params", "steps_executed", "train_seconds",
                                               "best_external_unit_cer", "stop_reason")}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
