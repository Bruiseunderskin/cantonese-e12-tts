#!/usr/bin/env python3
"""Sequence-level distillation data: teacher ASR pseudo-labels for our student vocab.

Teacher: koelony/Qwen3-ASR-0.6B-Cantonese-HK (Apache-2.0, FLEURS yue CER 5.70% on card,
measured 3.4% CER on 5 FLEURS dev clips in this session). Output text is converted to
the student factorized units: Han chars -> Jyutping via ToJyutping; ASCII words -> English
grapheme units; rows with Arabic digits or unresolvable chars are skipped.

Input/output live outside the repo (D:/stt-data/...). Output JSONL rows contain:
path, sentence_id, duration_ms, units, jyutping, text (teacher transcript), slice.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_metrics import english_recall, error_rate, han_chars  # noqa: E402
from stt_vocab import encode_units, load_vocab  # noqa: E402

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
ASCII_WORD = re.compile(r"[A-Za-z0-9'\-]+")


def text_to_units(text: str, vocab: dict):
    """Return (units, jyutping, reason). reason is None on success."""
    import ToJyutping
    units = []
    jy = []
    run = []
    reason = None

    def flush():
        nonlocal run
        if run:
            word = "".join(run)
            if any(c.isdigit() for c in word):
                return "digits"
            units.append(["english", word.lower()])
            run = []

    for ch, j in ToJyutping.get_jyutping_list(text):
        if CJK.fullmatch(ch):
            r = flush()
            if r:
                reason = r
                break
            if j is None or j not in vocab["syllables"]:
                reason = "oov_syllable"
                break
            units.append(["syllable", j])
            jy.append(j)
        elif ASCII_WORD.fullmatch(ch):
            run.append(ch)
        else:
            r = flush()
            if r:
                reason = r
                break
    if reason is None:
        r = flush()
        if r:
            reason = r
    if reason is None:
        has_eng = any(u[0] == "english" for u in units)
        if not units or (not jy and not has_eng):
            reason = "empty"
        else:
            try:
                encode_units([(u[0], u[1]) for u in units], vocab)
            except ValueError:
                reason = "encode"
    return units, jy, reason


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="koelony/Qwen3-ASR-0.6B-Cantonese-HK")
    ap.add_argument("--manifest", default="D:/stt-data/fleurs-yue/prepared/train_all.jsonl")
    ap.add_argument("--out", default="D:/stt-data/fleurs-yue/prepared/distill_train.jsonl")
    ap.add_argument("--summary", default="")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--language", default="Cantonese")
    args = ap.parse_args()
    import torch
    from qwen_asr import Qwen3ASRModel
    vocab = load_vocab()
    rows = [json.loads(l) for l in Path(args.manifest).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[: args.limit]
    t0 = time.time()
    asr = Qwen3ASRModel.from_pretrained(args.model, dtype=torch.bfloat16, device_map="cuda:0",
                                        max_new_tokens=256, max_inference_batch_size=max(1, args.batch))
    load_s = time.time() - t0
    out_rows = []
    stats = {"rows_total": len(rows), "rows_kept": 0, "hours_kept": 0.0,
             "skipped": {}, "syllables": 0, "english_units": 0,
             "han_ref": 0, "han_ed": 0, "english_ref_tokens": 0, "english_hit": 0.0,
             "transcribe_seconds": 0.0}
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for start in range(0, len(rows), args.batch):
            chunk = rows[start:start + args.batch]
            paths = [r["path"] for r in chunk]
            ts = time.time()
            try:
                results = asr.transcribe(audio=paths, language=args.language)
            except Exception as exc:
                print(f"transcribe batch {start} failed: {exc}", flush=True)
                results = []
            stats["transcribe_seconds"] += time.time() - ts
            if len(results) != len(chunk):
                for _ in chunk:
                    stats["skipped"]["transcribe_error"] = stats["skipped"].get("transcribe_error", 0) + 1
                continue
            for row, res in zip(chunk, results):
                ttext = (res.text or "").strip()
                units, jy, reason = text_to_units(ttext, vocab)
                if reason:
                    stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1
                    continue
                rec = {"path": row["path"], "sentence_id": row.get("sentence_id", ""),
                       "duration_ms": int(row.get("duration_ms", 0)), "units": units,
                       "jyutping": jy, "text": ttext, "slice": row.get("slice", "fleurs-yue_hant_hk")}
                out_rows.append(rec)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                stats["rows_kept"] += 1
                stats["hours_kept"] += rec["duration_ms"] / 3600000.0
                stats["syllables"] += len(jy)
                stats["english_units"] += sum(len(u[1]) for u in units if u[0] == "english")
                raw = row.get("text") or row.get("raw_text") or ""
                if raw:
                    ref_h = han_chars(raw); hyp_h = han_chars(ttext)
                    stats["han_ref"] += len(ref_h)
                    stats["han_ed"] += error_rate(ref_h, hyp_h) * len(ref_h)
                    if re.search(r"[A-Za-z]", raw):
                        stats["english_ref_tokens"] += 1
                        stats["english_hit"] += english_recall(raw, ttext)
            if start % (args.batch * 10) == 0:
                print(f"progress {min(start + args.batch, len(rows))}/{len(rows)} kept={stats['rows_kept']} "
                      f"t={time.time()-t0:.0f}s", flush=True)
    tmp.replace(out_path)
    stats["wall_seconds"] = round(time.time() - t0, 2)
    stats["model_load_seconds"] = round(load_s, 2)
    stats["teacher_model"] = args.model
    stats["teacher_licence"] = "Apache-2.0"
    stats["teacher_han_cer_vs_fleurs_text"] = round(stats["han_ed"] / max(1, stats["han_ref"]), 4)
    stats["teacher_english_recall"] = round(stats["english_hit"] / max(1, stats["english_ref_tokens"]), 4)
    stats["hours_kept"] = round(stats["hours_kept"], 4)
    stats["out"] = str(out_path)
    summary = Path(args.summary) if args.summary else out_path.with_name(out_path.stem + "_summary.json")
    summary.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
