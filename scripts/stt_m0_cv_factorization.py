#!/usr/bin/env python3
"""Stage 3 M0: factorized onset/final/tone coverage of the CV 10h manifest.

Reads only Jyutping labels (no CV transcripts) and the frozen inventory. The
decomposition is deterministic: longest onset first, remainder must be a final;
zero onset uses the inventory's ∅ token. This is a label audit, not a model.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path.home() / "data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl"
INVENTORY = ROOT / "release/stt-labels-v0/inventory.json"
EVIDENCE = ROOT / "docs/evidence/stage3-m0-cv-factorization-2026-12-30.json"


def parse_syllable(s: str, onsets, finals, tones, onset_order):
    if not s or s[-1] not in tones:
        return None
    tone = s[-1]
    base = s[:-1]
    for onset in onset_order:
        if base.startswith(onset) and base[len(onset):] in finals:
            return onset, base[len(onset):], tone
    if base in finals:
        return "∅", base, tone
    return None


def main() -> int:
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))["surface"]
    onsets = set(inv["onsets"])
    finals = set(inv["finals"])
    tones = set(inv["tones"])
    onset_order = sorted((o for o in onsets if o != "∅"), key=len, reverse=True)

    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    syllables = Counter()
    bad = Counter()
    onset_use, final_use, tone_use = Counter(), Counter(), Counter()
    total_tokens = 0
    bad_tokens = 0
    for row in rows:
        for syl in row["jyutping"]:
            syllables[syl] += 1
            total_tokens += 1
            p = parse_syllable(syl, onsets, finals, tones, onset_order)
            if p is None:
                bad[syl] += 1
                bad_tokens += 1
            else:
                onset_use[p[0]] += 1
                final_use[p[1]] += 1
                tone_use[p[2]] += 1

    used = set(syllables)
    used_onsets = {parse_syllable(s, onsets, finals, tones, onset_order)[0]
                   for s in used if parse_syllable(s, onsets, finals, tones, onset_order)}
    used_finals = {parse_syllable(s, onsets, finals, tones, onset_order)[1]
                   for s in used if parse_syllable(s, onsets, finals, tones, onset_order)}
    used_tones = {parse_syllable(s, onsets, finals, tones, onset_order)[2]
                  for s in used if parse_syllable(s, onsets, finals, tones, onset_order)}
    payload = {
        "schema": "stt-m0-cv-factorization/1",
        "date": "2026-12-30",
        "manifest": str(MANIFEST),
        "rows": len(rows),
        "total_syllable_tokens": total_tokens,
        "unique_syllables": len(syllables),
        "decomposition": "longest onset first; remainder must be final; zero onset = ∅",
        "parsed_tokens": total_tokens - bad_tokens,
        "bad_tokens": bad_tokens,
        "bad_unique_syllables": len(bad),
        "bad_examples": bad.most_common(20),
        "inventory_onsets": len(onsets),
        "inventory_finals": len(finals),
        "inventory_tones": len(tones),
        "used_onsets": len(used_onsets),
        "used_finals": len(used_finals),
        "used_tones": len(used_tones),
        "missing_onsets": sorted(onsets - used_onsets),
        "missing_finals": sorted(finals - used_finals),
        "missing_tones": sorted(tones - used_tones),
        "onset_token_counts": dict(onset_use.most_common()),
        "final_token_counts": dict(final_use.most_common()),
        "tone_token_counts": dict(tone_use.most_common()),
        "note": "Coverage audit only; not an STT model evaluation. CV has 5 Latin rows; English code-switch policy remains unresolved.",
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "rows", "total_syllable_tokens", "unique_syllables", "bad_tokens",
        "bad_unique_syllables", "used_onsets", "used_finals", "used_tones",
        "missing_onsets", "missing_finals", "missing_tones",
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
