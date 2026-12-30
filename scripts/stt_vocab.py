#!/usr/bin/env python3
"""Stage 3 M0/M1: frozen factorized STT vocabulary + labels (Cantonese + English).

Supersedes the "unresolved" note in docs/stage3-stt-audit.md A1/A15 with the
policy recorded in docs/stt-plan/adr/0008-english-code-switch.md:

- main CTC head: 0 = blank, [1..N] = 644 toneless Cantonese syllables,
  then lowercase ASCII English graphemes (a-z, 0-9, ', -)
- auxiliary CTC/CE heads: onset (incl. zero onset), final, tone 1-6
- a Cantonese syllable is emitted as toneless base on the main head and its
  tone on the tone head at the same frame; onset/final heads validate it.

Inputs are checked-in artifacts only (release/g2p-dict-v1/dict_v1.bin and
release/stt-labels-v0/inventory.json). No network or dataset access.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DICT_PATH = ROOT / "release/g2p-dict-v1/dict_v1.bin"
INVENTORY_PATH = ROOT / "release/stt-labels-v0/inventory.json"
OUT_DIR = ROOT / "release/stt-labels-v1"
OUT_JSON = OUT_DIR / "vocab.json"
OUT_HEADER = ROOT / "firmware/main/stt/stt_vocab_v1.h"
OUT_EVIDENCE = ROOT / "docs/evidence/stage3-m1-stt-vocab-v1.json"

TOKEN_VERSION = 1
SCHEMA = "cantonese-stt-vocab/1"
ENGLISH_UNITS = list("abcdefghijklmnopqrstuvwxyz0123456789'-")
AUDIO = {"sample_rate": 16000, "n_mels": 80, "win": 400, "hop": 160, "n_fft": 512}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_syllable(syllable: str, onsets, finals, tones) -> tuple[str, str, str]:
    s = syllable.strip().lower()
    if len(s) < 2 or s[-1] not in tones:
        raise ValueError(f"not a toned Jyutping syllable: {syllable!r}")
    tone = s[-1]
    base = s[:-1]
    for onset in sorted((o for o in onsets if o != "∅"), key=len, reverse=True):
        if base.startswith(onset) and base[len(onset):] in finals:
            return onset, base[len(onset):], tone
    if base in finals:
        return "∅", base, tone
    raise ValueError(f"cannot decompose Jyutping syllable: {syllable!r}")


def build_vocab() -> dict:
    inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
    surface = inv["surface"]
    onsets = sorted(surface["onsets"])
    finals = sorted(surface["finals"])
    tones = sorted(surface["tones"], key=int)
    if "∅" not in onsets:
        onsets = sorted(onsets + ["∅"])
    # Every syllable is derivable from the checked-in surface inventory.
    full_syllables = sorted(surface.get("syllable_list", []))  # optional; rebuilt below if absent
    if not full_syllables:
        # The v0 inventory only stores counts, so re-derive the full list from the
        # checked-in dictionary binary (authoritative, same source as v0).
        blob = DICT_PATH.read_bytes()
        fields = struct.unpack_from("<14I", blob, 0)
        (magic, _fmt, _tok, _n_chars, _n_phrases, n_syl, _max_phrase, syl_off,
         syl_offs_off, _chars_off, _phrases_off, _keys_off, _syls_off, total) = fields
        if magic != 0x31444743 or total > len(blob):
            raise SystemExit("bad dict_v1.bin header")
        offsets = struct.unpack_from(f"<{n_syl}H", blob, syl_offs_off)
        full_syllables = []
        for i in range(n_syl):
            start = syl_off + offsets[i]
            end = blob.index(b"\0", start)
            full_syllables.append(blob[start:end].decode("utf-8"))
        full_syllables = sorted(set(full_syllables))
    toneless = sorted({s[:-1] for s in full_syllables if s[-1:] in "123456"})
    parsed = [split_syllable(s, set(onsets), set(finals), set(tones)) for s in full_syllables]
    used_onsets = sorted({p[0] for p in parsed})
    used_finals = sorted({p[1] for p in parsed})
    used_tones = sorted({p[2] for p in parsed}, key=int)
    # Keep the full frozen surface inventory as valid units, not just the ones
    # observed in the dictionary, so the vocabulary is stable across data splits.
    onset_units = sorted(set(onsets))
    final_units = sorted(set(finals))
    tone_units = sorted(set(tones), key=int)
    main_toneless_off = 1
    main_english_off = main_toneless_off + len(toneless)
    main_size = main_english_off + len(ENGLISH_UNITS)
    vocab = {
        "schema": SCHEMA,
        "date": datetime.date.today().isoformat(),
        "token_version": TOKEN_VERSION,
        "source": {
            "dict": str(DICT_PATH.relative_to(ROOT)).replace("\\", "/"),
            "dict_sha256": _sha256(DICT_PATH),
            "inventory": str(INVENTORY_PATH.relative_to(ROOT)).replace("\\", "/"),
            "inventory_sha256": _sha256(INVENTORY_PATH),
        },
        "audio": AUDIO,
        "main": {
            "size": main_size,
            "blank": 0,
            "toneless_offset": main_toneless_off,
            "toneless": toneless,
            "english_offset": main_english_off,
            "english": ENGLISH_UNITS,
        },
        "onset": {"size": 1 + len(onset_units), "blank": 0, "offset": 1, "units": onset_units},
        "final": {"size": 1 + len(final_units), "blank": 0, "offset": 1, "units": final_units},
        "tone": {"size": 1 + len(tone_units), "blank": 0, "offset": 1, "units": tone_units},
        "syllables": full_syllables,
        "onsets": onsets,
        "finals": finals,
        "tones": tones,
        "used_onsets": used_onsets,
        "used_finals": used_finals,
        "used_tones": used_tones,
        "policy": {
            "cantonese": "main = toneless base; tone/onset/final auxiliary heads at the same frame",
            "english": "lowercase ASCII grapheme units on the main head (a-z, 0-9, ', -)",
            "numbers_punctuation": "digits are English grapheme units; non-ASCII punctuation is blank/ignored",
            "not_final_stt_results": True,
        },
    }
    vocab["vocab_sha256"] = vocab_hash(vocab)
    return vocab


def vocab_hash(vocab: dict) -> str:
    # Stable content hash: excludes the generation date and the hash field itself.
    copy = dict(vocab)
    copy.pop("vocab_sha256", None)
    copy.pop("date", None)
    payload = json.dumps(copy, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def c_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_header(vocab: dict, path: Path) -> None:
    main, onset, final, tone = vocab["main"], vocab["onset"], vocab["final"], vocab["tone"]
    sha = bytes.fromhex(vocab["vocab_sha256"])
    lines = [
        "/* Generated by scripts/stt_vocab.py. Do not edit by hand. SPDX-License-Identifier: MIT */",
        "#pragma once",
        "#include <stdint.h>",
        "",
        f"#define STT_VOCAB_VERSION {vocab['token_version']}u",
        f"#define STT_MAIN_CLASSES {main['size']}u",
        f"#define STT_TONELESS_COUNT {len(main['toneless'])}u",
        f"#define STT_ENGLISH_COUNT {len(main['english'])}u",
        f"#define STT_MAIN_ENGLISH_OFFSET {main['english_offset']}u",
        f"#define STT_ONSET_CLASSES {onset['size']}u",
        f"#define STT_FINAL_CLASSES {final['size']}u",
        f"#define STT_TONE_CLASSES {tone['size']}u",
        "",
        "static const uint8_t STT_VOCAB_SHA256[32] = {",
        "    " + ", ".join(f"0x{b:02x}" for b in sha),
        "};",
        "",
        "static const char *const STT_TONELESS[STT_TONELESS_COUNT] = {",
    ]
    for i in range(0, len(main["toneless"]), 10):
        lines.append("    " + ", ".join(c_string(s) for s in main["toneless"][i:i + 10]) + ",")
    lines += ["};", "", "static const char *const STT_ENGLISH[STT_ENGLISH_COUNT] = {"]
    for i in range(0, len(main["english"]), 16):
        lines.append("    " + ", ".join(c_string(s) for s in main["english"][i:i + 16]) + ",")
    lines += ["};", "", "static const char *const STT_ONSET[STT_ONSET_CLASSES - 1] = {"]
    for i in range(0, len(onset["units"]), 12):
        lines.append("    " + ", ".join(c_string(s) for s in onset["units"][i:i + 12]) + ",")
    lines += ["};", "", "static const char *const STT_FINAL[STT_FINAL_CLASSES - 1] = {"]
    for i in range(0, len(final["units"]), 12):
        lines.append("    " + ", ".join(c_string(s) for s in final["units"][i:i + 12]) + ",")
    lines += ["};", "", "static const char *const STT_TONE[STT_TONE_CLASSES - 1] = {"]
    lines.append("    " + ", ".join(c_string(s) for s in tone["units"]) + ",")
    lines += ["};", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def encode_units(units, vocab: dict) -> dict:
    """Encode a unit list into main/aux target ids.

    units: list of ("syllable", "nei5") or ("english", "a") / ("english_char","a").
    Returns dict with main, onset, final, tone lists and aux_mask (1 = supervise aux).
    """
    main_ids, onset_ids, final_ids, tone_ids, aux_mask = [], [], [], [], []
    toneless = {s: i for i, s in enumerate(vocab["main"]["toneless"])}
    english = {s: i for i, s in enumerate(vocab["main"]["english"])}
    o_id = {s: i for i, s in enumerate(vocab["onset"]["units"])}
    f_id = {s: i for i, s in enumerate(vocab["final"]["units"])}
    t_id = {s: i for i, s in enumerate(vocab["tone"]["units"])}
    for kind, value in units:
        if kind == "syllable":
            s = value.strip().lower()
            base, tone = s[:-1], s[-1]
            if base not in toneless or len(s) < 2 or tone not in t_id:
                raise ValueError(f"out-of-vocabulary syllable: {value!r}")
            o, f, t = split_syllable(s, set(vocab["onsets"]), set(vocab["finals"]), set(vocab["tones"]))
            main_ids.append(1 + toneless[base])
            onset_ids.append(1 + o_id[o]); final_ids.append(1 + f_id[f]); tone_ids.append(1 + t_id[t])
            aux_mask.append(1)
        elif kind in ("english", "english_char"):
            for ch in value.lower():
                if ch not in english:
                    continue
                main_ids.append(vocab["main"]["english_offset"] + english[ch])
                onset_ids.append(0); final_ids.append(0); tone_ids.append(0); aux_mask.append(0)
        else:
            raise ValueError(f"unknown unit kind: {kind}")
    return {"main": main_ids, "onset": onset_ids, "final": final_ids, "tone": tone_ids, "aux_mask": aux_mask}


def labels_from_row(row: dict, vocab: dict) -> dict:
    """Manifest row -> targets. Supports jyutping list or explicit units list."""
    if isinstance(row.get("units"), list) and row["units"]:
        units = [(u[0], u[1]) if isinstance(u, (list, tuple)) else (u["type"], u["value"]) for u in row["units"]]
    else:
        units = [("syllable", s) for s in row.get("jyutping", [])]
    return encode_units(units, vocab)


def load_vocab(path: Path = OUT_JSON) -> dict:
    v = json.loads(Path(path).read_text(encoding="utf-8"))
    return v


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_JSON))
    ap.add_argument("--header", default=str(OUT_HEADER))
    ap.add_argument("--evidence", default=str(OUT_EVIDENCE))
    args = ap.parse_args()
    vocab = build_vocab()
    assert vocab["vocab_sha256"] == vocab_hash(vocab)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(vocab, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_header(vocab, Path(args.header))
    summary = {
        "schema": "stage3-m1-stt-vocab/1",
        "date": vocab["date"],
        "vocab_sha256": vocab["vocab_sha256"],
        "token_version": vocab["token_version"],
        "main_classes": vocab["main"]["size"],
        "toneless": len(vocab["main"]["toneless"]),
        "english": len(vocab["main"]["english"]),
        "onset_classes": vocab["onset"]["size"],
        "final_classes": vocab["final"]["size"],
        "tone_classes": vocab["tone"]["size"],
        "full_syllables": len(vocab["syllables"]),
        "vocab_json": str(out),
        "header": args.header,
        "dict_sha256": vocab["source"]["dict_sha256"],
    }
    ev = Path(args.evidence)
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
