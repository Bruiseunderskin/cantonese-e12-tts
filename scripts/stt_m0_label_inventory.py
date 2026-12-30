#!/usr/bin/env python3
"""Stage 3 M0: freeze the Cantonese syllable/onset/final/tone inventory available
on the device, without downloading data.

Input is the checked-in G2P dictionary and the existing E12 Cantonese token
inventory. This is the *surface* inventory; the final CTC vocabulary must be
decided in an STT ADR (English code-switch is still unresolved).
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DICT_PATH = ROOT / "release/g2p-dict-v1/dict_v1.bin"
INV_PATH = ROOT / "distillation/cantonese-token-inventory-v1.json"
OUT_DIR = ROOT / "release/stt-labels-v0"
OUT_JSON = OUT_DIR / "inventory.json"
EVIDENCE = ROOT / "docs/evidence/stage3-m0-label-inventory-2026-12-30.json"


def main() -> int:
    blob = DICT_PATH.read_bytes()
    if len(blob) < 128:
        raise SystemExit("dict too short")
    fields = struct.unpack_from("<14I", blob, 0)
    (magic, fmt, tok, n_chars, n_phrases, n_syl, max_phrase, syl_off, syl_offs_off,
     chars_off, phrases_off, keys_off, phrase_syls_off, total) = fields
    if magic != 0x31444743:
        raise SystemExit(f"bad dict magic: 0x{magic:08x}")
    if total > len(blob):
        raise SystemExit(f"total {total} > file {len(blob)}")
    offsets = struct.unpack_from(f"<{n_syl}H", blob, syl_offs_off)
    syllables = []
    for i in range(n_syl):
        start = syl_off + offsets[i]
        end = blob.index(b"\0", start)
        syllables.append(blob[start:end].decode("utf-8"))

    inv = json.loads(INV_PATH.read_text(encoding="utf-8"))
    onsets = sorted(
        (t["text"] for t in inv["tokens"] if t["kind"] == "yue-onset" and t["text"] != "∅"),
        key=len,
        reverse=True,
    )
    finals = {t["text"] for t in inv["tokens"] if t["kind"] == "yue-final"}
    tones = {t["text"] for t in inv["tokens"] if t["kind"] == "yue-tone"}

    parsed = []
    bad = []
    for s in syllables:
        m = re.fullmatch(r"([a-z]+)([1-6])", s)
        if not m:
            bad.append(s)
            continue
        base, tone = m.groups()
        if base in finals:
            onset, final = "∅", base
        else:
            onset = final = None
            for o in onsets:
                if base.startswith(o) and base[len(o):] in finals:
                    onset, final = o, base[len(o):]
                    break
            if onset is None:
                bad.append(s)
                continue
        if tone not in tones:
            bad.append(s)
            continue
        parsed.append({"syllable": s, "onset": onset, "final": final, "tone": tone})

    payload = {
        "schema": "cantonese-stt-surface-inventory/0",
        "date": "2026-12-30",
        "source": {
            "dict": str(DICT_PATH.relative_to(ROOT)),
            "dict_sha256": hashlib.sha256(blob).hexdigest(),
            "dict_bytes": len(blob),
            "inventory": str(INV_PATH.relative_to(ROOT)),
        },
        "header": {
            "format": fmt,
            "token_version": tok,
            "chars": n_chars,
            "phrases": n_phrases,
            "syllables": n_syl,
            "max_phrase_chars": max_phrase,
        },
        "surface": {
            "syllables": len(parsed),
            "invalid": bad,
            "toneless_bases": len({p["syllable"][:-1] for p in parsed}),
            "onsets": sorted({p["onset"] for p in parsed}),
            "finals": sorted({p["final"] for p in parsed}),
            "tones": sorted({p["tone"] for p in parsed}),
            "tone_counts": dict(sorted(Counter(p["tone"] for p in parsed).items())),
            "onset_counts": dict(sorted(Counter(p["onset"] for p in parsed).items())),
            "final_counts": dict(sorted(Counter(p["final"] for p in parsed).items())),
        },
        "policy": {
            "not_final_stt_vocab": True,
            "english_code_switch": "unresolved: ADR 0002 Jyutping CTC conflicts with V1 English requirement",
            "numbers_punctuation": "unresolved; see docs/stage3-stt-audit.md A1/A15",
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "syllables": len(parsed),
        "invalid": bad[:5],
        "toneless_bases": payload["surface"]["toneless_bases"],
        "onsets": len(payload["surface"]["onsets"]),
        "finals": len(payload["surface"]["finals"]),
        "tones": payload["surface"]["tones"],
        "dict_bytes": len(blob),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
