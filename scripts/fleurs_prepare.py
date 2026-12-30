#!/usr/bin/env python3
"""Prepare a filtered Cantonese ASR manifest from google/fleurs (yue_hant_hk).

Dataset: google/fleurs, config yue_hant_hk, licence CC-BY-4.0 (human recordings).
Downloaded parquet/TSV files live outside the repo (D:/stt-data/fleurs-yue by default);
this script only writes audio WAVs + JSONL manifests to --out-dir (outside git).

Filter: rows with no ASCII letters/digits, at least one CJK char, and every CJK char
resolved by ToJyutping (labels are Cantonese Jyutping for the written Chinese text).
Rows with Latin/digits are skipped for this first real-data run (English/digit units
are not supervised yet; see ADR 0008).

Usage:
  python scripts/fleurs_prepare.py --src D:/stt-data/fleurs-yue --out-dir D:/stt-data/fleurs-yue/prepared
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
DIGIT = re.compile(r"[0-9]")
SPLITS = [("train", "train-00000-of-00001.parquet"), ("validation", "validation-00000-of-00001.parquet"), ("test", "test-00000-of-00001.parquet")]


def main() -> int:
    import pyarrow.parquet as pq
    import ToJyutping
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="D:/stt-data/fleurs-yue")
    ap.add_argument("--out-dir", default="D:/stt-data/fleurs-yue/prepared")
    ap.add_argument("--limit", type=int, default=0, help="debug subset per split")
    ap.add_argument("--splits", default="train,validation,test")
    ap.add_argument("--unfiltered", action="store_true", help="keep Latin/digit rows (for teacher pseudo-labeling)")
    ap.add_argument("--suffix", default="", help="manifest suffix, e.g. _all")
    args = ap.parse_args()
    wanted_splits = set(args.splits.split(","))
    src, out = Path(args.src), Path(args.out_dir)
    audio_dir = out / "audio"; audio_dir.mkdir(parents=True, exist_ok=True)
    summary = {"schema": "fleurs-yue-manifest/1", "dataset": "google/fleurs",
               "config": "yue_hant_hk", "licence": "CC-BY-4.0",
               "source_url": "https://huggingface.co/datasets/google/fleurs",
               "splits": {}}
    for split, pqname in SPLITS:
        if split not in wanted_splits:
            continue
        p = pq.ParquetFile(src / pqname)
        rows_out, skipped = [], {"latin": 0, "digit": 0, "no_jyutping": 0, "audio_error": 0}
        total_h = 0.0; total_syl = 0; total_bytes = 0
        for batch in p.iter_batches(batch_size=64, columns=["id", "num_samples", "audio", "raw_transcription"]):
            for rid, nsamp, audio, text in zip(batch["id"].to_pylist(), batch["num_samples"].to_pylist(),
                                               batch["audio"].to_pylist(), batch["raw_transcription"].to_pylist()):
                if not text or not audio or not audio.get("bytes"):
                    continue
                if not args.unfiltered:
                    if LATIN.search(text):
                        skipped["latin"] += 1; continue
                    if DIGIT.search(text):
                        skipped["digit"] += 1; continue
                jy = []
                ok = True
                for ch, j in ToJyutping.get_jyutping_list(text):
                    if CJK.fullmatch(ch):
                        if j is None:
                            ok = False; break
                        jy.append(j)
                if not ok or not jy:
                    skipped["no_jyutping"] += 1; continue
                try:
                    wav, sr = sf.read(io.BytesIO(audio["bytes"]), dtype="float32")
                except Exception:
                    skipped["audio_error"] += 1; continue
                if wav.ndim > 1:
                    wav = wav.mean(axis=1)
                if sr != 16000:
                    raise SystemExit(f"unexpected sample rate {sr} (expected 16 kHz FLEURS WAV)")
                out_wav = audio_dir / f"{split}_{rid:06d}.wav"
                sf.write(out_wav, wav, sr, subtype="PCM_16")
                dur_ms = int(round(1000.0 * len(wav) / sr))
                rec = {"path": str(out_wav.resolve()), "sentence_id": f"fleurs_yue_{split}_{rid}",
                       "duration_ms": dur_ms, "jyutping": jy, "text": text,
                       "slice": "fleurs-yue_hant_hk", "split": split}
                rows_out.append(rec)
                total_h += dur_ms / 3600000.0; total_syl += len(jy); total_bytes += out_wav.stat().st_size
                if args.limit and len(rows_out) >= args.limit:
                    break
            if args.limit and len(rows_out) >= args.limit:
                break
        manifest = out / f"{split}{args.suffix}.jsonl"
        with manifest.open("w", encoding="utf-8") as f:
            for r in rows_out:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        info = {"rows": len(rows_out), "hours": round(total_h, 4), "syllables": total_syl,
                "skipped": skipped, "manifest": str(manifest),
                "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                "audio_bytes": total_bytes}
        info["unfiltered"] = bool(args.unfiltered)
        summary["splits"][split] = info
        print(split, json.dumps(info, ensure_ascii=False), flush=True)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
