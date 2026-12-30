#!/usr/bin/env python3
"""Reference teacher evaluation (Qwen3-ASR-0.6B/1.7B Cantonese-HK) on our eval manifests.

Computes the same decomposed metrics as scripts/stt_eval_v2.py for comparison:
Han CER, MER (Han chars + English words), English WER/recall per slice.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_eval_v2 import ops  # noqa: E402
from stt_metrics import edit_distance, english_recall, english_tokens, han_chars  # noqa: E402
from stt_train import load_manifest  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="koelony/Qwen3-ASR-0.6B-Cantonese-HK")
    ap.add_argument("--manifests", required=True, help="comma-separated eval manifests")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--language", default="Cantonese")
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", default="")
    args = ap.parse_args()
    import torch
    from qwen_asr import Qwen3ASRModel
    t0 = time.time()
    asr = Qwen3ASRModel.from_pretrained(args.model, dtype=torch.bfloat16, device_map="cuda:0",
                                        max_new_tokens=256, max_inference_batch_size=args.batch)
    load_s = time.time() - t0
    slices = {}
    samples = []
    for mp in [p for p in args.manifests.split(",") if p.strip()]:
        rows = load_manifest(Path(mp))
        if args.limit:
            rows = rows[: args.limit]
        for start in range(0, len(rows), args.batch):
            chunk = rows[start:start + args.batch]
            res = asr.transcribe(audio=[r["path"] for r in chunk], language=args.language)
            for r, o in zip(chunk, res):
                hyp = (o.text or "").strip()
                ref = str(r.get("text", ""))
                rh, hh = han_chars(ref), han_chars(hyp)
                re_, he_ = english_tokens(ref), english_tokens(hyp)
                ref_tok = rh + re_; hyp_tok = hh + he_
                ed, ins, dele, sub = ops(ref_tok, hyp_tok)
                e_ed, _, _, _ = ops(re_, he_)
                sname = str(r.get("slice", "unspecified"))
                s = slices.setdefault(sname, {"n": 0, "han_ref": 0, "han_ed": 0, "mer_ref": 0, "mer_ed": 0,
                                              "eng_ref": 0, "eng_ed": 0, "recall": 0.0,
                                              "ins": 0, "del": 0, "sub": 0})
                s["n"] += 1
                s["han_ref"] += len(rh); s["han_ed"] += edit_distance(rh, hh)
                s["mer_ref"] += len(ref_tok); s["mer_ed"] += ed
                s["eng_ref"] += len(re_); s["eng_ed"] += e_ed
                s["recall"] += english_recall(ref, hyp)
                s["ins"] += ins; s["del"] += dele; s["sub"] += sub
                if len(samples) < 30:
                    samples.append({"sentence_id": r.get("sentence_id", ""), "ref": ref, "hyp": hyp})
        print(f"done {mp} rows={len(rows)} t={time.time()-t0:.0f}s", flush=True)
    out_slices = {}
    for k, s in slices.items():
        out_slices[k] = {"n": s["n"],
                         "han_cer": round(s["han_ed"] / max(1, s["han_ref"]), 4),
                         "mer": round(s["mer_ed"] / max(1, s["mer_ref"]), 4),
                         "english_wer": round(s["eng_ed"] / max(1, s["eng_ref"]), 4) if s["eng_ref"] else None,
                         "english_recall_mean": round(s["recall"] / max(1, s["n"]), 4),
                         "ins": s["ins"], "del": s["del"], "sub": s["sub"],
                         "han_ref": s["han_ref"], "eng_ref": s["eng_ref"]}
    out = {"schema": "stage3-teacher-eval/1", "model": args.model, "manifests": args.manifests,
           "wall_seconds": round(time.time() - t0, 2), "model_load_seconds": round(load_s, 2),
           "slices": out_slices}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.samples:
        Path(args.samples).write_text(json.dumps(samples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
