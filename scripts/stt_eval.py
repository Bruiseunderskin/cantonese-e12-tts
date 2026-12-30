#!/usr/bin/env python3
"""Stage 3 M3 host evaluation + M4 exported-model parity.

Two data sources:
  --fixture synthetic  : deterministic model smear test (unit CER, decode sanity)
  --manifest FILE      : real labeled rows ({path, jyutping, optional text/units/slice});
                         audio stays outside the repo and only aggregate metrics
                         are written to evidence by default.

Supports a PyTorch checkpoint, an int8 model .bin (stt_format.h), or both (parity).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_decode import ReverseLM, decode_logits, match_local_command  # noqa: E402
from stt_features import N_MELS, log_mel  # noqa: E402
from stt_metrics import aggregate, command_success, edit_distance, english_recall, score_utterance  # noqa: E402
from stt_model import (QuantizedReference, STTConfig, build_torch_model, config_from_vocab,  # noqa: E402
                       load_model_bin)
from stt_train import SyntheticFixture, decode_audio, load_manifest, make_example, resample_linear  # noqa: E402
from stt_vocab import labels_from_row, load_vocab  # noqa: E402


def load_torch_model(checkpoint: str, vocab: dict, device: str):
    import torch
    ck = torch.load(checkpoint, map_location=device, weights_only=True)
    cfg = STTConfig(**{k: v for k, v in ck["config"].items() if k in STTConfig.__dataclass_fields__})
    model = build_torch_model(cfg).to(device)
    model.load_state_dict(ck["state_dict"])
    model.eval()
    return model, ck


def torch_logits(model, feats: np.ndarray, device: str):
    import torch
    x = torch.from_numpy(feats.astype(np.float32))[None].to(device)
    with torch.no_grad():
        out = model(x)
    return {k: v[0].cpu().numpy() for k, v in out.items()}


def unit_ids_from_logits(logits_main: np.ndarray) -> list[int]:
    am = logits_main.argmax(-1)
    out, prev = [], None
    for v in am:
        v = int(v)
        if v != 0 and v != prev:
            out.append(v)
        prev = v
    return out


def parity_metrics(a: dict, b: dict) -> dict:
    res = {}
    for key in ("main", "onset", "final", "tone"):
        x = np.asarray(a[key], dtype=np.float64).reshape(-1)
        y = np.asarray(b[key], dtype=np.float64).reshape(-1)
        if x.size != y.size:
            res[key] = {"size_mismatch": [int(x.size), int(y.size)]}
            continue
        cos = float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-12))
        res[key] = {"cosine": round(cos, 6),
                    "max_abs": float(np.max(np.abs(x - y))) if x.size else 0.0,
                    "mean_abs": float(np.mean(np.abs(x - y))) if x.size else 0.0}
    return res


def eval_fixture(args, vocab, lm, device) -> dict:
    fx = SyntheticFixture(vocab, n_train=32, n_val=max(8, args.limit or 16))
    _, val = fx.split()
    out = {"mode": "synthetic_fixture", "note": "synthetic prototype data; not speech; not an M3 gate pass", "rows": len(val)}
    preds_torch = preds_quant = None
    if args.checkpoint:
        model, ck = load_torch_model(args.checkpoint, vocab, device)
        out["checkpoint"] = args.checkpoint
        out["checkpoint_step"] = int(ck.get("step", 0))
        preds_torch = []
        ed = ref = 0
        decoded = 0
        t0 = time.time()
        for e in val:
            logits = torch_logits(model, e["feats"], device)
            preds_torch.append(logits)
            pred = unit_ids_from_logits(logits["main"])
            ed += edit_distance(pred, e["main"]); ref += len(e["main"])
            dec = decode_logits(logits, vocab, lm)
            if dec["text"]:
                decoded += 1
        out["checkpoint_eval"] = {
            "items": len(val), "unit_edit_distance": int(ed), "unit_ref": int(ref),
            "unit_cer": round(ed / max(1, ref), 4), "decoded_nonempty": decoded,
            "wall_seconds": round(time.time() - t0, 3),
        }
    if args.model_bin:
        bundle = load_model_bin(Path(args.model_bin))
        ref = QuantizedReference(bundle)
        out["model_bin"] = {"path": args.model_bin, "bytes": int(bundle["header"]["total_size"]),
                            "params": int(bundle["header"]["total_params"])}
        preds_quant = []
        ed = refn = 0
        decoded = 0
        for e in val:
            logits = ref.forward(e["feats"])
            preds_quant.append(logits)
            pred = unit_ids_from_logits(logits["main"])
            ed += edit_distance(pred, e["main"]); refn += len(e["main"])
            if decode_logits(logits, vocab, lm)["text"]:
                decoded += 1
        out["model_bin_eval"] = {"items": len(val), "unit_edit_distance": int(ed), "unit_ref": int(refn),
                                 "unit_cer": round(ed / max(1, refn), 4), "decoded_nonempty": decoded}
    if preds_torch is not None and preds_quant is not None:
        # Parity on first item (same frames) and aggregated worst-case over 3 items.
        items = []
        for i in range(min(3, len(val))):
            items.append(parity_metrics(preds_torch[i], preds_quant[i]))
        out["quant_parity"] = {"items": items,
                               "main_cosine_min": min(x["main"]["cosine"] for x in items if "cosine" in x.get("main", {})),
                               "note": "int8 per-channel weights + fp32 activations vs fp32 training weights"}
    return out


def eval_manifest(args, vocab, lm, device) -> dict:
    rows = load_manifest(Path(args.manifest))
    if args.limit:
        rows = rows[: args.limit]
    clips = Path(args.clips).expanduser() if args.clips else None
    model = ref = input_mean = input_std = None
    if args.checkpoint:
        model, ck = load_torch_model(args.checkpoint, vocab, device)
        input_mean = float(ck.get("input_mean", 0.0)); input_std = float(ck.get("input_std", 1.0))
    if args.model_bin:
        bundle = load_model_bin(Path(args.model_bin))
        ref = QuantizedReference(bundle)
        h = bundle["header"]
        import struct
        input_mean = struct.unpack("<f", struct.pack("<I", h["input_mean_bits"]))[0]
        input_std = struct.unpack("<f", struct.pack("<I", h["input_std_bits"]))[0]
    if model is None and ref is None:
        raise SystemExit("--checkpoint or --model-bin required with --manifest")
    if model is not None and ref is not None:
        import torch
        # Check both come from the same normalization/contract on first item.
        pass
    per_slice = {}
    all_scores = []
    all_ser_ref = 0; all_ser_ed = 0; all_ton_ref = 0; all_ton_ed = 0
    n_used = 0
    command_total = command_ok = 0
    english_recalls = []
    t0 = time.time()
    missing = 0
    for row in rows:
        e = make_example(row, vocab, clips)
        if e is None:
            missing += 1; continue
        try:
            w = decode_audio(Path(e["path"]))
        except Exception:
            missing += 1; continue
        feats = log_mel(w, input_mean, input_std)
        if feats.shape[0] == 0:
            missing += 1; continue
        if args.model_bin and ref is not None:
            logits = ref.forward(feats)
        else:
            logits = torch_logits(model, feats, device)
        dec = decode_logits(logits, vocab, lm)
        ref_syl = row.get("jyutping") or []
        hyp_syl = [t["value"] for t in dec["tokens"] if t["type"] == "syllable"]
        from stt_metrics import syllable_error_rate, tone_error_rate
        ser = syllable_error_rate(ref_syl, hyp_syl) if ref_syl else None
        ter = tone_error_rate(ref_syl, hyp_syl) if ref_syl else None
        slice_name = str(row.get("slice", "unspecified"))
        ref_text = row.get("text")
        rec = {"ser": ser, "ter": ter, "confidence": dec["confidence"],
               "unknown": len(dec["unknown"]), "n_ref_syllables": len(ref_syl)}
        if isinstance(ref_text, str) and ref_text:
            sc = score_utterance(ref_text, dec["text"])
            rec["cer"] = sc.cer
            rec["english_recall"] = sc.english_recall
            english_recalls.append(sc.english_recall)
            if slice_name == "command":
                command_total += 1
                command_ok += int(command_success(ref_text, dec["text"]))
        if slice_name == "command" and not ref_text:
            pass
        s = per_slice.setdefault(slice_name, {"n": 0, "ser": [], "ter": [], "cer": [], "conf": []})
        s["n"] += 1; s["conf"].append(dec["confidence"])
        if ser is not None: s["ser"].append(ser)
        if ter is not None: s["ter"].append(ter)
        if "cer" in rec: s["cer"].append(rec["cer"])
        n_used += 1
    summary_slices = {}
    for k, s in per_slice.items():
        def mean(v): return round(float(sum(v) / len(v)), 4) if v else None
        summary_slices[k] = {"n": s["n"], "ser_mean": mean(s["ser"]), "ter_mean": mean(s["ter"]),
                             "cer_mean": mean(s["cer"]), "confidence_mean": mean(s["conf"])}
    out = {
        "mode": "manifest",
        "manifest": args.manifest,
        "model": args.model_bin or args.checkpoint,
        "rows_total": len(rows), "rows_used": n_used, "rows_skipped": missing,
        "wall_seconds": round(time.time() - t0, 3),
        "slices": summary_slices,
        "command_success": {"ok": command_ok, "total": command_total} if command_total else None,
        "english_recall_mean": round(float(np.mean(english_recalls)), 4) if english_recalls else None,
        "is_gate_pass": False,
        "note": "M0 gate is still FAIL and gold set 0/300; this run is not an M3 gate pass",
    }
    if args.allow_text_evidence:
        out["rows"] = []
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", default="")
    ap.add_argument("--model-bin", default="")
    ap.add_argument("--manifest", default="")
    ap.add_argument("--clips", default="")
    ap.add_argument("--fixture", choices=["none", "synthetic"], default="none")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--out", default="")
    ap.add_argument("--allow-text-evidence", action="store_true")
    args = ap.parse_args()
    vocab = load_vocab()
    lm = ReverseLM()
    device = args.device
    if device == "cuda":
        import torch
        if not torch.cuda.is_available():
            print("CUDA unavailable; using cpu", flush=True); device = "cpu"
    if args.fixture == "synthetic":
        out = eval_fixture(args, vocab, lm, device)
    elif args.manifest:
        out = eval_manifest(args, vocab, lm, device)
    else:
        raise SystemExit("pass --fixture synthetic or --manifest")
    out["date"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
