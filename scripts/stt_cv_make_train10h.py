#!/usr/bin/env python3
"""Create the deterministic 10 h smoke-train manifest from Common Voice yue 28.0.

Leakage rule:
  * hold out all official dev/test speakers;
  * train only on sentence_ids assigned to official train.tsv;
  * cap 3 clips/sentence and 900 s/speaker;
  * deterministic order by sha256(path).

This is data preparation only: no audio is copied and no model is trained.
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CV = Path.home() / "data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue"
OUT_TSV = Path.home() / "data/cantonese-stt/manifests/train10h-v1.tsv"
OUT_JSON = ROOT / "docs/evidence/stage3-m0-cv-train10h-2026-12-30.json"
TARGET_S = 36000.0
CAP_PER_SENTENCE = 3
CAP_PER_SPEAKER_S = 900.0


def read_tsv(name: str):
    with (CV / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main() -> int:
    durations = {}
    with (CV / "clip_durations.tsv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            try:
                durations[row["clip"]] = int(row["duration[ms]"])
            except (KeyError, ValueError):
                pass
    validated = read_tsv("validated.tsv")
    train = read_tsv("train.tsv")
    dev = read_tsv("dev.tsv")
    test = read_tsv("test.tsv")
    train_sentence_ids = {r["sentence_id"] for r in train}
    holdout_speakers = {r["client_id"] for r in dev} | {r["client_id"] for r in test}
    holdout_sentences = {r["sentence_id"] for r in dev} | {r["sentence_id"] for r in test}
    pool = [
        r for r in validated
        if r["sentence_id"] in train_sentence_ids
        and r["client_id"] not in holdout_speakers
    ]
    chosen = []
    total_ms = 0
    per_sentence = defaultdict(int)
    per_speaker = defaultdict(int)
    for row in sorted(pool, key=lambda r: hashlib.sha256(r["path"].encode()).hexdigest()):
        d = durations.get(row["path"], 0)
        sid, spk = row["sentence_id"], row["client_id"]
        if per_sentence[sid] >= CAP_PER_SENTENCE or per_speaker[spk] + d > int(CAP_PER_SPEAKER_S * 1000):
            continue
        chosen.append(row)
        total_ms += d
        per_sentence[sid] += 1
        per_speaker[spk] += d
        if total_ms >= int(TARGET_S * 1000):
            break
    # Verify leak-free properties.
    assert len({r["client_id"] for r in chosen}) > 0
    assert not ({r["client_id"] for r in chosen} & holdout_speakers)
    assert not ({r["sentence_id"] for r in chosen} & holdout_sentences)
    OUT_TSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_TSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["path", "client_id", "sentence_id", "sentence", "duration_ms"])
        for r in chosen:
            w.writerow([r["path"], r["client_id"], r["sentence_id"], r["sentence"], durations.get(r["path"], 0)])
    manifest_sha = hashlib.sha256(OUT_TSV.read_bytes()).hexdigest()
    payload = {
        "schema": "stt-m0-cv-train10h/1",
        "date": "2026-12-30",
        "dataset": "cv-corpus-28.0-2026-12-04/yue",
        "dataset_dir": str(CV),
        "manifest": str(OUT_TSV),
        "manifest_sha256": manifest_sha,
        "selection": {
            "rule": "validated rows with sentence_id in official train.tsv, client_id not in official dev/test speakers, sha256(path) order",
            "cap_per_sentence": CAP_PER_SENTENCE,
            "cap_per_speaker_s": CAP_PER_SPEAKER_S,
            "target_hours": TARGET_S / 3600,
        },
        "result": {
            "rows": len(chosen),
            "duration_s": round(total_ms / 1000, 3),
            "duration_h": round(total_ms / 3600000, 4),
            "speakers": len({r["client_id"] for r in chosen}),
            "sentence_ids": len({r["sentence_id"] for r in chosen}),
            "speaker_overlap_dev_test": 0,
            "sentence_overlap_dev_test": 0,
            "missing_clips": sum(not (CV / "clips" / r["path"]).exists() for r in chosen),
        },
        "pool": {
            "rows": len(pool),
            "speakers": len({r["client_id"] for r in pool}),
            "sentence_ids": len({r["sentence_id"] for r in pool}),
            "duration_h": round(sum(durations.get(r["path"], 0) for r in pool) / 3600000, 4),
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["result"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
