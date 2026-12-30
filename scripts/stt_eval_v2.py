#!/usr/bin/env python3
"""Detailed Stage 3 eval: Han CER, MER (Han chars + English words), English WER/recall,
toneless/toned SER, tone accuracy, ins/del/sub and length ratio.

Uses greedy tokens (for syllable/English diagnostics) and lexicon decode (for Han text).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_decode import ReverseLM, decode_logits, decode_logits_soft, greedy_tokens  # noqa: E402
from stt_features import log_mel  # noqa: E402
from stt_eval import load_torch_model, torch_logits  # noqa: E402
from stt_metrics import english_recall, english_tokens, han_chars  # noqa: E402
from stt_train import decode_audio, edit_distance, load_manifest, make_example  # noqa: E402
from stt_vocab import load_vocab  # noqa: E402


def ops(ref: list, hyp: list):
    """Return (ed, ins, dele, sub) using Levenshtein DP with backtrace."""
    n, m = len(ref), len(hyp)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): dp[i][0] = i
    for j in range(m + 1): dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1,
                           dp[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j = n, m
    ins = dele = sub = 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            if ref[i - 1] != hyp[j - 1]:
                sub += 1
            i -= 1; j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            dele += 1; i -= 1
        else:
            ins += 1; j -= 1
    return dp[n][m], ins, dele, sub


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--checkpoint", default="")
    ap.add_argument("--model-bin", default="")
    ap.add_argument("--clips", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", default="", help="write up to N per-row predictions (outside git)")
    ap.add_argument("--n-samples", type=int, default=20)
    ap.add_argument("--decoder", choices=["hard", "soft"], default="soft")
    ap.add_argument("--tone-weight", type=float, default=0.25)
    ap.add_argument("--tone-ctc", action="store_true", help="pair separate tone-CTC stream with main syllables")
    args = ap.parse_args()
    import torch
    vocab = load_vocab(); lm = ReverseLM()
    model = ref_model = None
    input_mean = input_std = None
    if args.checkpoint:
        model, ck = load_torch_model(args.checkpoint, vocab, args.device)
        input_mean, input_std = float(ck["input_mean"]), float(ck["input_std"])
    if args.model_bin:
        from stt_model import QuantizedReference, load_model_bin
        import struct
        bundle = load_model_bin(Path(args.model_bin)); ref_model = QuantizedReference(bundle)
        h = bundle["header"]
        input_mean = struct.unpack("<f", struct.pack("<I", h["input_mean_bits"]))[0]
        input_std = struct.unpack("<f", struct.pack("<I", h["input_std_bits"]))[0]
    if model is None and ref_model is None:
        raise SystemExit("need --checkpoint or --model-bin")
    rows = load_manifest(Path(args.manifest))
    if args.limit:
        rows = rows[: args.limit]
    clips = Path(args.clips) if args.clips else None
    stats = {k: 0.0 for k in ("n", "han_ref", "han_ed", "mer_ref", "mer_ed",
                              "eng_ref", "eng_ed", "eng_recall_sum", "eng_rows",
                              "syl_ref", "syl_ed_tone", "syl_ed_base", "tone_tot", "tone_bad",
                              "ins", "del", "sub", "base_ref")}
    slices = {}
    samples = []
    t0 = time.time(); missing = 0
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
        logits = ref_model.forward(feats) if ref_model is not None else torch_logits(model, feats, args.device)
        if args.decoder == "soft":
            g = decode_logits_soft(logits, vocab, lm, tone_weight=args.tone_weight, use_tone_ctc=args.tone_ctc)
            toks = g["tokens"]
            dec = g
        else:
            g = greedy_tokens(logits, vocab)
            toks = g["tokens"]
            dec = decode_logits(logits, vocab, lm)
        ref_text = str(row.get("text", ""))
        hyp_text = dec["text"]
        ref_han = han_chars(ref_text); hyp_han = han_chars(hyp_text)
        ref_tok = ref_han + english_tokens(ref_text)
        hyp_tok = hyp_han + english_tokens(hyp_text)
        ed, ins, dele, sub = ops(ref_tok, hyp_tok)
        ref_e = english_tokens(ref_text); hyp_e = english_tokens(hyp_text)
        e_ed, _, _, _ = ops(ref_e, hyp_e)
        ref_syl = row.get("jyutping") or [t["value"] for t in toks]
        hyp_syl = [t["value"] for t in toks if t["type"] == "syllable"]
        hyp_base = [t["base"] for t in toks if t["type"] == "syllable"]
        ref_base = [s[:-1] for s in ref_syl]
        ed_toned, _, _, _ = ops(ref_syl, hyp_syl)
        ed_base, _, _, _ = ops(ref_base, hyp_base)
        # tone accuracy on aligned base (naive positional for same-length, else via units mismatch)
        tone_tot = tone_bad = 0
        for h, r in zip(hyp_syl, ref_syl):
            if h[:-1] == r[:-1]:
                tone_tot += 1
                tone_bad += int(h[-1] != r[-1])
        sname = str(row.get("slice", "unspecified"))
        s = slices.setdefault(sname, {"n": 0, "han_ref": 0, "han_ed": 0, "mer_ref": 0, "mer_ed": 0,
                                      "eng_ref": 0, "eng_ed": 0, "syl_ref": 0, "syl_ed_tone": 0,
                                      "syl_ed_base": 0, "tone_tot": 0, "tone_bad": 0,
                                      "ins": 0, "del": 0, "sub": 0, "eng_recall_sum": 0.0, "eng_rows": 0})
        for d in (stats, s):
            d["n"] += 1
            d["han_ref"] += len(ref_han); d["han_ed"] += edit_distance(ref_han, hyp_han)
            d["mer_ref"] += len(ref_tok); d["mer_ed"] += ed
            d["eng_ref"] += len(ref_e); d["eng_ed"] += e_ed
            d["syl_ref"] += len(ref_syl); d["syl_ed_tone"] += ed_toned; d["syl_ed_base"] += ed_base
            d["tone_tot"] += tone_tot; d["tone_bad"] += tone_bad
            d["ins"] += ins; d["del"] += dele; d["sub"] += sub
            d["eng_recall_sum"] += english_recall(ref_text, hyp_text)
            d["eng_rows"] += int(bool(ref_e))
        if len(samples) < args.n_samples:
            samples.append({"sentence_id": row.get("sentence_id", ""), "ref": ref_text, "hyp": hyp_text,
                            "ref_jyutping": ref_syl[:40], "hyp_syl": hyp_syl[:40],
                            "han_cer": edit_distance(ref_han, hyp_han) / max(1, len(ref_han)),
                            "toneless_ser": ed_base / max(1, len(ref_base))})
    def summarize(d):
        return {
            "n": int(d["n"]),
            "han_cer": round(d["han_ed"] / max(1, d["han_ref"]), 4),
            "mer": round(d["mer_ed"] / max(1, d["mer_ref"]), 4),
            "english_wer": round(d["eng_ed"] / max(1, d["eng_ref"]), 4) if d["eng_ref"] else None,
            "english_recall_mean": round(d["eng_recall_sum"] / max(1, d["n"]), 4),
            "toneless_ser": round(d["syl_ed_base"] / max(1, d["syl_ref"]), 4),
            "toned_ser": round(d["syl_ed_tone"] / max(1, d["syl_ref"]), 4),
            "tone_accuracy_aligned": round(1 - d["tone_bad"] / max(1, d["tone_tot"]), 4),
            "ins": int(d["ins"]), "del": int(d["del"]), "sub": int(d["sub"]),
            "length_ratio": round((d["syl_ref"] - d["del"] + d["ins"]) / max(1, d["syl_ref"]), 4),
            "han_ref": int(d["han_ref"]), "syl_ref": int(d["syl_ref"]),
        }
    out = {"schema": "stage3-stt-eval-v2/1", "manifest": args.manifest,
           "checkpoint": args.checkpoint or None, "model_bin": args.model_bin or None,
           "rows_total": len(rows), "rows_used": int(stats["n"]), "rows_skipped": missing,
           "wall_seconds": round(time.time() - t0, 2), "overall": summarize(stats),
           "slices": {k: summarize(v) for k, v in slices.items()},
           "is_gate_pass": False,
           "note": "M0 gate still FAIL/BLOCKED; research eval only, not M3 gate pass"}
    outp = Path(args.out); outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.samples:
        sp = Path(args.samples); sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(samples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
