#!/usr/bin/env python3
"""Prepare Common Voice yue (22) audio + student unit labels outside git.

Source: JackyHoCL/common_voice_22_yue parquet files (Common Voice yue, CC0-1.0
original; mirror card adds mitnc packaging — used only as a public dataset per
Wed's approval). Audio is MP3 in parquet; decoded to 16 kHz mono PCM16 WAV.
Human transcripts are colloquial Cantonese (+ rare English); converted to
factorized units via teacher_pseudolabel.text_to_units; rows with digits or
unresolvable chars are skipped.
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
    ap.add_argument("--src", default="D:/stt-data/cv-yue")
    ap.add_argument("--out-dir", default="D:/stt-data/cv-yue/prepared")
    ap.add_argument("--splits", default="train,test")
    ap.add_argument("--test-limit", type=int, default=300)
    ap.add_argument("--seed", type=int, default=123)
    args = ap.parse_args()
    vocab = load_vocab()
    src, out = Path(args.src), Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for split in args.splits.split(","):
        if split.startswith("validated") and "_" in split:
            base, part = split.split("_", 1)
            pqf = src / f"{base}-{part}-of-00003.parquet"
        elif split == "validated0":
            pqf = src / "validated0-00000-of-00003.parquet"
        else:
            pqf = src / f"{split}-00000-of-00001.parquet"
        if not pqf.exists():
            print("missing", pqf); continue
        t = pq.ParquetFile(pqf).read(columns=["audio", "path", "sentence", "sentence_id"])
        n = t.num_rows
        idx = list(range(n))
        if split not in ("train", "validated0") and not split.startswith("validated") and args.test_limit:
            rng = random.Random(args.seed)
            idx = sorted(rng.sample(idx, min(args.test_limit, n)))
        aud_dir = out / "audio" / split; aud_dir.mkdir(parents=True, exist_ok=True)
        stats = {"split": split, "rows_in": n, "rows_considered": len(idx), "rows_kept": 0,
                 "hours_kept": 0.0, "syllables": 0, "english_units": 0, "english_rows": 0,
                 "skipped": {}}
        rows = []
        t0 = time.time()
        for k, i in enumerate(idx):
            a = t["audio"][i].as_py()
            sent = t["sentence"][i].as_py()
            if not a or not a.get("bytes") or not sent:
                stats["skipped"]["empty"] = stats["skipped"].get("empty", 0) + 1; continue
            units, jy, reason = text_to_units(sent, vocab)
            if reason:
                stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1; continue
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
            sid = str(t["sentence_id"][i].as_py() or t["path"][i].as_py() or f"{split}_{i}")
            safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in sid)
            wavp = aud_dir / f"cv_{safe}.wav"
            sf.write(wavp, w, SR, subtype="PCM_16")
            rec = {"path": str(wavp.resolve()), "sentence_id": f"cv_yue_{split}_{sid}",
                   "duration_ms": dur_ms, "units": units, "jyutping": jy, "text": sent,
                   "slice": "cv-yue-22", "split": split}
            rows.append(rec)
            stats["rows_kept"] += 1
            stats["hours_kept"] += dur_ms / 3600000.0
            stats["syllables"] += len(jy)
            eu = sum(len(u[1]) for u in units if u[0] == "english")
            if eu:
                stats["english_rows"] += 1; stats["english_units"] += eu
            if k % 1000 == 0:
                print(f"{split} {k}/{len(idx)} kept={stats['rows_kept']} t={time.time()-t0:.0f}s", flush=True)
        if split in ("train", "validated0") or split.startswith("validated"):
            name = split
        else:
            name = f"{split}{args.test_limit if args.test_limit else ''}"
        mf = out / f"{name}.jsonl"
        with mf.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        stats["hours_kept"] = round(stats["hours_kept"], 4)
        stats["manifest"] = str(mf)
        stats["wall_seconds"] = round(time.time() - t0, 1)
        (out / f"{name}_summary.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
