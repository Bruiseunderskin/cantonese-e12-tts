#!/usr/bin/env python3
"""Stage 3 M0: build per-utterance Jyutping labels for the 10h CV manifest.

Runs with /tmp/g2p-venv/bin/python (ToJyutping 3.3.0). The labeled manifest is
written OUTSIDE the repo; only a transcript-free summary is written to
docs/evidence. Source CV transcripts remain in ~/data only.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path.home() / "data/cantonese-stt/manifests/train10h-v1.tsv"
OUT = Path.home() / "data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl"
EVIDENCE = ROOT / "docs/evidence/stage3-m0-cv-label-manifest-2026-12-30.json"
LATIN = re.compile(r"[A-Za-z]+")
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def main() -> int:
    import ToJyutping

    rows = list(csv.DictReader(SRC.open(encoding="utf-8"), delimiter="\t"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    syllables = Counter()
    total = 0
    missing = 0
    rows_missing = 0
    latin_rows = 0
    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            pairs = ToJyutping.get_jyutping_list(r["sentence"])
            jy = []
            row_missing = 0
            for ch, j in pairs:
                if CJK.fullmatch(ch):
                    if j is None:
                        row_missing += 1
                    else:
                        jy.append(j)
                        syllables[j] += 1
                        total += 1
            missing += row_missing
            if row_missing:
                rows_missing += 1
            if LATIN.search(r["sentence"]):
                latin_rows += 1
            rec = {
                "path": r["path"],
                "sentence_id": r["sentence_id"],
                "duration_ms": int(r["duration_ms"]),
                "jyutping": jy,
                "missing_han": row_missing,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    summary = {
        "schema": "stt-m0-cv-label-manifest/1",
        "date": "2026-12-30",
        "source_manifest": str(SRC),
        "source_manifest_sha256": hashlib.sha256(SRC.read_bytes()).hexdigest(),
        "output_labels": str(OUT),
        "output_sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
        "rows": len(rows),
        "total_syllables": total,
        "unique_syllables": len(syllables),
        "missing_han": missing,
        "rows_with_missing_han": rows_missing,
        "latin_rows": latin_rows,
        "note": "Labels contain Jyutping only; CV transcript sentences stay outside git in ~/data. English code-switch policy still unresolved (ADR A1).",
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "rows", "total_syllables", "unique_syllables", "missing_han", "latin_rows", "output_sha256"
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
