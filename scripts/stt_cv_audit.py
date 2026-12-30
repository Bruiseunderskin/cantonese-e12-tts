#!/usr/bin/env python3
"""Stage 3 M0: audit the legally obtained Common Voice yue 28.0 extract.

No network, no audio decoding: count rows/durations/speakers, check split
overlap and clip presence, and measure character coverage of the existing G2P
dictionary. The result is evidence for the M0 data/split/label gate.
"""
from __future__ import annotations

import csv
import json
import re
import struct
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CV = Path.home() / "data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue"
DICT = ROOT / "release/g2p-dict-v1/dict_v1.bin"
OUT = ROOT / "docs/evidence/stage3-m0-cv-audit-2026-12-30.json"
LATIN = re.compile(r"[A-Za-z]+")


def read_tsv(path: Path):
    with path.open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f, delimiter="\t")


def load_durations(path: Path) -> dict[str, float]:
    out = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            try:
                out[row["clip"]] = int(row["duration[ms]"]) / 1000.0
            except (KeyError, ValueError):
                pass
    return out


def load_dict_chars(path: Path) -> set[int]:
    blob = path.read_bytes()
    fields = struct.unpack_from("<14I", blob, 0)
    n_chars, chars_off = fields[3], fields[9]
    chars = set()
    for i in range(n_chars):
        cp = struct.unpack_from("<I", blob, chars_off + i * 8)[0]
        chars.add(cp)
    return chars


def summarize(rows, durations, char_set):
    paths = [r["path"] for r in rows]
    speakers = [r["client_id"] for r in rows]
    sentences = [r["sentence_id"] for r in rows]
    dur = sum(durations.get(p, 0.0) for p in paths)
    unknown_chars = Counter()
    total_cjk = 0
    unknown_rows = 0
    latin_rows = 0
    latin_tokens = 0
    for r in rows:
        text = r["sentence"]
        if LATIN.search(text):
            latin_rows += 1
            latin_tokens += len(LATIN.findall(text))
        unk = 0
        for ch in text:
            cp = ord(ch)
            if 0x3400 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF:
                total_cjk += 1
                if cp not in char_set:
                    unknown_chars[ch] += 1
                    unk += 1
        if unk:
            unknown_rows += 1
    return {
        "rows": len(rows),
        "unique_paths": len(set(paths)),
        "unique_speakers": len(set(speakers)),
        "unique_sentences": len(set(sentences)),
        "latin_rows": latin_rows,
        "latin_tokens": latin_tokens,
        "duration_s": round(dur, 3),
        "duration_h": round(dur / 3600, 4),
        "cjk_chars": total_cjk,
        "dict_unknown_cjk": sum(unknown_chars.values()),
        "dict_unknown_rate": round(sum(unknown_chars.values()) / total_cjk, 6) if total_cjk else None,
        "rows_with_unknown": unknown_rows,
        "top_unknown": unknown_chars.most_common(20),
        "top_speakers": Counter(speakers).most_common(10),
    }


def main() -> int:
    if not CV.is_dir():
        raise SystemExit(f"missing Common Voice dir: {CV}")
    durations = load_durations(CV / "clip_durations.tsv")
    char_set = load_dict_chars(DICT)
    split_names = ["train", "dev", "test"]
    split_rows = {name: list(read_tsv(CV / f"{name}.tsv")) for name in split_names}
    validated = list(read_tsv(CV / "validated.tsv"))
    summary = {name: summarize(rows, durations, char_set) for name, rows in split_rows.items()}
    summary["validated"] = summarize(validated, durations, char_set)

    sets = {name: {
        "path": {r["path"] for r in rows},
        "speaker": {r["client_id"] for r in rows},
        "sentence": {r["sentence_id"] for r in rows},
    } for name, rows in split_rows.items()}
    splits = {}
    for a in split_names:
        for b in split_names:
            if a >= b:
                continue
            splits[f"{a}_vs_{b}"] = {
                "path_overlap": len(sets[a]["path"] & sets[b]["path"]),
                "speaker_overlap": len(sets[a]["speaker"] & sets[b]["speaker"]),
                "sentence_overlap": len(sets[a]["sentence"] & sets[b]["sentence"]),
            }
    all_split_paths = set().union(*[sets[n]["path"] for n in split_names])
    validated_paths = {r["path"] for r in validated}
    clips_dir = CV / "clips"
    missing = {name: sum(not (clips_dir / r["path"]).exists() for r in rows)
               for name, rows in split_rows.items()}
    train_sentence_ids = sets["train"]["sentence"]
    dev_test_speakers = sets["dev"]["speaker"] | sets["test"]["speaker"]
    dev_test_sentences = sets["dev"]["sentence"] | sets["test"]["sentence"]
    train_pool = [
        r for r in validated
        if r["sentence_id"] in train_sentence_ids
        and r["client_id"] not in dev_test_speakers
    ]
    train_pool_summary = summarize(train_pool, durations, char_set)
    train_pool_summary.update({
        "speaker_overlap_dev_test": len({r["client_id"] for r in train_pool} & dev_test_speakers),
        "sentence_overlap_dev_test": len({r["sentence_id"] for r in train_pool} & dev_test_sentences),
        "selection_rule": "validated rows whose sentence_id is in official train.tsv and client_id not in official dev/test speakers",
    })
    payload = {
        "schema": "stt-m0-cv-audit/1",
        "date": "2026-12-30",
        "dataset": "cv-corpus-28.0-2026-12-04/yue",
        "dataset_dir": str(CV),
        "summary": summary,
        "split_overlaps": splits,
        "coverage": {
            "all_splits_paths_union": len(all_split_paths),
            "validated_paths": len(validated_paths),
            "split_paths_subset_of_validated": all_split_paths <= validated_paths,
            "split_union_fraction_of_validated": round(len(all_split_paths) / max(1, len(validated_paths)), 6),
            "split_missing_clip_files": missing,
            "clip_duration_entries": len(durations),
        },
        "train_pool_nonleaky": train_pool_summary,
        "validated_unique_sentence_ids": len({r["sentence_id"] for r in validated}),
        "validated_unique_sentences": len({r["sentence"] for r in validated}),
        "notes": [
            "Common Voice 28.0 yue validated.tsv has 184,838 clips; measured clip_durations sum is 196.66 h vs README 203.39 h validated (discrepancy recorded).",
            "Official train/dev/test total only 17,663 clips (~21.07 h); train.tsv is 8.27 h, below the M1 smoke target of 10 h.",
            "Official splits are speaker-disjoint and sentence-disjoint and one clip per sentence_id; full validated recordings for train sentence IDs from non-dev/test speakers give a 60.17 h leak-free training pool.",
            "Latin-token rows in validated.tsv are rare (211 rows); English code-switch cannot be trained from CV yue alone.",
            "Character coverage is measured against the checked-in 8,000-char G2P dictionary, not the final STT vocabulary."
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "summary": {k: {kk: v[kk] for kk in ("rows", "unique_speakers", "duration_h", "dict_unknown_rate", "latin_rows")} for k, v in summary.items()},
        "overlaps": splits,
        "train_pool_nonleaky": {k: train_pool_summary[k] for k in ("rows", "unique_speakers", "duration_h", "dict_unknown_rate", "latin_rows")},
        "coverage": payload["coverage"],
        "out": str(OUT),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
