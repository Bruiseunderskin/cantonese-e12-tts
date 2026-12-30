#!/usr/bin/env python3
"""Stage 3 M0: label audit for the 10 h Common Voice train manifest.

Run with /tmp/g2p-venv/bin/python (ToJyutping 3.3.0 available). It measures
Han/Jyutping coverage and compares ToJyutping labels with the checked-in
on-device G2P dictionary. It does not train a model or change labels.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from g2p_reference import Dict  # noqa: E402
import ToJyutping  # noqa: E402

MANIFEST = Path.home() / "data/cantonese-stt/manifests/train10h-v1.tsv"
OUT = ROOT / "docs/evidence/stage3-m0-cv-labels-2026-12-30.json"
LATIN = re.compile(r"[A-Za-z]+")
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def is_cjk(ch: str) -> bool:
    return bool(CJK.fullmatch(ch))


def main() -> int:
    d = Dict()
    dict_syllables = set(d.syllables)
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8"), delimiter="\t"))
    total_han = 0
    missing_han = 0
    missing_chars = Counter()
    latin_rows = 0
    total_syllables = 0
    tones = Counter()
    syllables = Counter()
    dict_unk_rows = 0
    dict_unk_chars = Counter()
    compared_rows = 0
    mismatch_rows = 0
    mismatch_examples = []
    for r in rows:
        sentence = r["sentence"]
        pairs = ToJyutping.get_jyutping_list(sentence)
        jy = []
        row_missing = 0
        for ch, j in pairs:
            if is_cjk(ch):
                total_han += 1
                if j is None:
                    missing_han += 1
                    missing_chars[ch] += 1
                    row_missing += 1
                else:
                    jy.append(j)
                    total_syllables += 1
                    syllables[j] += 1
                    tones[j[-1]] += 1
        if LATIN.search(sentence):
            latin_rows += 1
        dr = d.tokenize(sentence)
        if dr["unknown"]:
            dict_unk_rows += 1
            for u in dr["unknown"]:
                dict_unk_chars[u] += 1
        # Compare only when both paths cover all Han characters (no dict unknown,
        # no ToJyutping missing) and no code-switch.
        if not dr["unknown"] and row_missing == 0 and not LATIN.search(sentence):
            compared_rows += 1
            djy = dr["jyutping"].split()
            if djy != jy:
                mismatch_rows += 1
                if len(mismatch_examples) < 10:
                    # Do not store source CV text in repo evidence (MDC no-reshare).
                    mismatch_examples.append({
                        "dict": " ".join(djy),
                        "tojyutping": " ".join(jy),
                    })
    payload = {
        "schema": "stt-m0-cv-labels/1",
        "date": "2026-12-30",
        "manifest": str(MANIFEST),
        "rows": len(rows),
        "han_chars": total_han,
        "tojyutping_missing_han": missing_han,
        "tojyutping_missing_rate": round(missing_han / total_han, 6) if total_han else None,
        "top_missing_chars": missing_chars.most_common(20),
        "latin_rows": latin_rows,
        "syllables": total_syllables,
        "unique_syllables": len(syllables),
        "not_in_device_syllable_inventory": sorted(set(syllables) - dict_syllables)[:50],
        "tone_counts": dict(sorted(tones.items())),
        "top_syllables": syllables.most_common(20),
        "dict_unknown_rows": dict_unk_rows,
        "dict_unknown_char_kinds": len(dict_unk_chars),
        "compared_rows": compared_rows,
        "dict_vs_tojyutping_mismatch_rows": mismatch_rows,
        "dict_vs_tojyutping_mismatch_rate": round(mismatch_rows / compared_rows, 6) if compared_rows else None,
        "mismatch_examples": mismatch_examples,
        "notes": [
            "ToJyutping labels are surface readings; mismatch rows are phrase/heteronym differences vs the 8k dict, not necessarily errors.",
            "English/non-CJK tokens have no Jyutping and need a separate code-switch label policy (ADR A1).",
            "No training or label freezing beyond this audit; final CTC vocabulary is still undecided."
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "rows", "han_chars", "tojyutping_missing_han", "tojyutping_missing_rate",
        "latin_rows", "syllables", "unique_syllables", "dict_unknown_rows",
        "compared_rows", "dict_vs_tojyutping_mismatch_rows", "dict_vs_tojyutping_mismatch_rate"
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
