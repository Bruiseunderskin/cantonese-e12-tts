#!/usr/bin/env python3
"""Prepare FLEURS en_us clips (CC-BY-4.0) as pure-English grapheme training/eval data.

Uses the same factorized units (English graphemes on the main head); text from
`raw_transcription`. Rows with digits or no ASCII letters are skipped. Audio/WAV
stay outside git under --out-dir.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_train import resample_linear  # noqa: E402
from teacher_pseudolabel import text_to_units  # noqa: E402
from stt_vocab import load_vocab  # noqa: E402

SR = 16000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="D:/stt-data/fleurs-en")
    ap.add_argument("--out-dir", default="D:/stt-data/fleurs-en/prepared")
    ap.add_argument("--train-limit", type=int, default=800)
    ap.add_argument("--val-rows", type=int, default=0)
    ap.add_argument("--seed", type=int, default=123)
    args = ap.parse_args()
    vocab = load_vocab()
    src, out = Path(args.src), Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for split, fname, limit in [("train", "train-00000-of-00001.parquet", args.train_limit),
                                ("validation", "validation-00000-of-00001.parquet", args.val_rows)]:
        pqf = src / fname
        if not pqf.exists():
            print("missing", pqf); continue
        t = pq.ParquetFile(pqf).read(columns=["id", "num_samples", "audio", "raw_transcription"])
        n = t.num_rows
        idx = list(range(n))
        if limit and limit < n:
            rng = random.Random(args.seed)
            idx = sorted(rng.sample(idx, limit))
        aud_dir = out / "audio" / split; aud_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        stats = {"split": split, "rows_in": n, "rows_considered": len(idx), "rows_kept": 0,
                 "hours_kept": 0.0, "english_units": 0, "skipped": {}}
        t0 = time.time()
        for k, i in enumerate(idx):
            a = t["audio"][i].as_py(); text = t["raw_transcription"][i].as_py()
            if not a or not a.get("bytes") or not text:
                stats["skipped"]["empty"] = stats["skipped"].get("empty", 0) + 1; continue
            units, jy, reason = text_to_units(str(text), vocab)
            if reason or jy:
                stats["skipped"][reason or "not_english"] = stats["skipped"].get(reason or "not_english", 0) + 1
                continue
            try:
                import io
                w, sr = sf.read(io.BytesIO(a["bytes"]), dtype="float32")
            except Exception:
                stats["skipped"]["decode"] = stats["skipped"].get("decode", 0) + 1; continue
            if w.ndim > 1:
                w = w.mean(axis=1)
            if sr != SR:
                w = resample_linear(w, sr, SR)
            dur_ms = int(round(1000.0 * len(w) / SR))
            rid = int(t["id"][i].as_py())
            wavp = aud_dir / f"en_{split}_{rid:06d}.wav"
            sf.write(wavp, w, SR, subtype="PCM_16")
            rows.append({"path": str(wavp.resolve()), "sentence_id": f"fleurs_en_{split}_{rid}",
                         "duration_ms": dur_ms, "units": units, "jyutping": [],
                         "text": str(text), "slice": "fleurs-en_us", "split": split})
            stats["rows_kept"] += 1
            stats["hours_kept"] += dur_ms / 3600000.0
            stats["english_units"] += sum(len(u[1]) for u in units if u[0] == "english")
            if k % 500 == 0:
                print(f"{split} {k}/{len(idx)} kept={stats['rows_kept']} t={time.time()-t0:.0f}s", flush=True)
        mf = out / f"{split}.jsonl"
        with mf.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        stats["hours_kept"] = round(stats["hours_kept"], 4)
        stats["manifest"] = str(mf); stats["wall_seconds"] = round(time.time() - t0, 1)
        (out / f"{split}_summary.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
