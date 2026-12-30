#!/usr/bin/env python3
"""Stage 3 M0/M3: build reverse Jyutping->Han lexicon + compact bigram LM.

Source is the checked-in G2P dictionary v1 (BSD-2-Clause derived; 8,000 chars,
7,000 phrase exceptions) plus a small built-in Cantonese command/dialogue list.
This is a deterministic local artifact; it is NOT a trained language model and
does not include any Common Voice transcripts. Output fits the stt_lm partition.

Binary format: firmware/main/stt_format.h (stt_lm_header_t and section structs).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DICT_PATH = ROOT / "release/g2p-dict-v1/dict_v1.bin"
VOCAB_PATH = ROOT / "release/stt-labels-v1/vocab.json"
OUT_DIR = ROOT / "release/stt-lm-v0"
OUT_BIN = OUT_DIR / "stt_lm.bin"
OUT_MANIFEST = OUT_DIR / "manifest.json"
OUT_EVIDENCE = ROOT / "docs/evidence/stage3-m0-stt-lm-v0.json"

LM_MAGIC = 0x314D4C53
LM_HEADER_BYTES = 256
MAX_SYL_BLOB = 65535
MAX_CHAR_CANDIDATES = 24
MAX_PHRASE_CANDIDATES_PER_READING = 8
MAX_BIGRAMS = 24000
MAX_PHY_BYTES = 1024 * 1024

# Small built-in daily/command corpus used only for unigram/bigram priors.
# A production LM must be trained on licensed HK text (HKCanCor etc.).
COMMAND_TEXTS = [
    "你好", "早晨", "晚安", "再見", "多謝", "多謝晒", "唔該", "唔緊要", "冇問題",
    "今日天氣好好", "我哋去飲茶", "而家幾點", "聽日", "今日", "天氣", "香港", "廣東話",
    "停止", "停", "開始", "收音", "聽緊", "大聲啲", "細聲啲", "再講一次", "音量",
    "我唔知道", "我明白", "我知道", "係", "唔係", "好", "得", "唔得", "可以", "唔可以",
    "幫我", "查詢", "請問", "點解", "乜嘢", "邊度", "邊個", "點樣", "幾多", "幾點",
    "你叫咩名", "我叫", "我而家", "你而家", "廣州話", "語音", "語音助理",
    "開燈", "熄燈", "冷氣", "溫度", "時間", "音樂", "播歌", "講故事", "新聞",
    "對唔住", "唔好意思", "麻煩你", "唔該晒", "辛苦晒", "慢慢講", "講多次",
]


def parse_dict(blob: bytes):
    fields = struct.unpack_from("<14I", blob, 0)
    (magic, fmt, tok, n_chars, n_phrases, n_syl, max_phrase, syl_off, syl_offs_off,
     chars_off, phrases_off, keys_off, phrase_syls_off, total) = fields
    if magic != 0x31444743 or total > len(blob):
        raise SystemExit("bad dict_v1.bin")
    offs = struct.unpack_from(f"<{n_syl}H", blob, syl_offs_off)
    syls = []
    for i in range(n_syl):
        start = syl_off + offs[i]
        end = blob.index(b"\0", start)
        syls.append(blob[start:end].decode("utf-8"))
    chars = []
    for i in range(n_chars):
        cp, s0, s1 = struct.unpack_from("<IHH", blob, chars_off + i * 8)
        chars.append((cp, [x for x in (s0, s1) if x != 0xFFFF]))
    phrases = []
    for i in range(n_phrases):
        key_off, syl_idx, key_len, syl_count, _ = struct.unpack_from("<IIBBH", blob, phrases_off + i * 12)
        key = blob[keys_off + key_off: keys_off + key_off + key_len].decode("utf-8")
        sids = list(struct.unpack_from(f"<{syl_count}H", blob, phrase_syls_off + syl_idx * 2))
        phrases.append((key, sids))
    return syls, chars, phrases


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF
            or 0x20000 <= o <= 0x323AF)


def build_lm(blob: bytes, vocab: dict) -> tuple[bytes, dict]:
    syls, chars, phrases = parse_dict(blob)
    nsyl = len(syls)
    syl_to_id = {s: i for i, s in enumerate(syls)}

    # Unigram char frequency proxy: occurrences inside dictionary phrases + built-ins.
    char_freq = Counter()
    bigram_counts = Counter()
    for key, _ in phrases:
        if all(is_cjk(c) for c in key):
            char_freq.update(key)
            for a, b in zip(key, key[1:]):
                bigram_counts[(a, b)] += 1
    for text in COMMAND_TEXTS:
        char_freq.update(text)
        for a, b in zip(text, text[1:]):
            bigram_counts[(a, b)] += 2  # commands matter more for local control
    char_score = {c: 0.5 * math.log1p(n) for c, n in char_freq.items()}

    # Single-syllable char candidates.
    per_syl: dict[int, list[tuple[str, float]]] = defaultdict(list)
    seen = set()
    for cp, readings in chars:
        ch = chr(cp)
        if not is_cjk(ch):
            continue
        sc = char_score.get(ch, 0.0) + 0.05
        for sid in readings:
            if 0 <= sid < nsyl and (sid, ch) not in seen:
                seen.add((sid, ch))
                per_syl[sid].append((ch, sc))
    # Multi-reading chars: ranking by phrase-derived count keeps the common form first.
    char_list = []
    chars_offs = [0]
    for sid in range(nsyl):
        cand = sorted(per_syl.get(sid, []), key=lambda kv: (-kv[1], kv[0]))[:MAX_CHAR_CANDIDATES]
        for ch, sc in cand:
            char_list.append((ord(ch), float(sc)))
        chars_offs.append(len(char_list))

    # Phrase candidates grouped by reading tuple.
    by_reading: dict[tuple[int, ...], list[tuple[str, float]]] = defaultdict(list)
    for key, sids in phrases:
        if not (2 <= len(key) <= 6) or len(sids) < 2 or len(sids) > 6:
            continue
        if not all(is_cjk(c) for c in key):
            continue
        sc = 1.5 + 0.1 * len(key) + 0.05 * sum(char_score.get(c, 0.0) for c in key)
        by_reading[tuple(sids)].append((key, sc))
    for key, sids in phrases:  # dict keys are unique; dedupe below regardless
        pass
    phrase_entries = []
    for reading, cands in by_reading.items():
        uniq = {}
        for text, sc in cands:
            if text not in uniq or sc > uniq[text]:
                uniq[text] = sc
        ranked = sorted(uniq.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_PHRASE_CANDIDATES_PER_READING]
        for text, sc in ranked:
            phrase_entries.append((reading, text, float(sc)))
    phrase_entries.sort(key=lambda e: (e[0][0], e[0], e[1]))
    phrase_index = list(range(len(phrase_entries)))
    first_offs = [0] * (nsyl + 1)
    counts_first = Counter(e[0][0] for e in phrase_entries)
    acc = 0
    for i in range(nsyl):
        first_offs[i] = acc
        acc += counts_first.get(i, 0)
    first_offs[nsyl] = acc

    # Bigram table: top counts, deterministic order by (cp1, cp2).
    bg = sorted(bigram_counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:MAX_BIGRAMS]
    bg.sort(key=lambda kv: (ord(kv[0][0]), ord(kv[0][1])))
    bg_rows = [(ord(a), ord(b), float(0.7 * math.log1p(n))) for (a, b), n in bg]

    # Serialize sections (4-byte aligned) after the 256-byte header.
    sections = bytearray(b"\0" * LM_HEADER_BYTES)

    def add(data: bytes) -> tuple[int, int]:
        while len(sections) % 4:
            sections.append(0)
        off = len(sections)
        sections.extend(data)
        return off, len(data)

    syll_blob = b"".join(s.encode("utf-8") + b"\0" for s in syls)
    if len(syll_blob) > MAX_SYL_BLOB:
        raise SystemExit("syllable blob too large for uint16 offsets")
    so, sb = add(syll_blob)
    offs = []
    cur = 0
    for s in syls:
        offs.append(cur); cur += len(s.encode("utf-8")) + 1
    syll_offs_off, _ = add(b"".join(struct.pack("<H", x) for x in offs))
    chars_offs_off, _ = add(b"".join(struct.pack("<I", x) for x in chars_offs))
    chars_data = b"".join(struct.pack("<IfHH", cp, sc, 0, 0) for cp, sc in char_list)
    chars_off, chars_bytes = add(chars_data)

    # Build phrase text/syllable pools and phrase records.
    phrases_off_placeholder = None
    phrase_blob = bytearray()
    phrase_records = []
    syl_pool = bytearray()
    cp_pool = bytearray()
    for reading, text, sc in phrase_entries:
        cp_off = len(cp_pool) // 4
        syl_off = len(syl_pool) // 2
        for ch in text:
            cp_pool += struct.pack("<I", ord(ch))
        for sid in reading:
            syl_pool += struct.pack("<H", sid)
        phrase_records.append((cp_off, syl_off, sc, len(text), len(reading), reading[0]))
        # keep exact count of chars/syls below
    phrases_off, _ = add(b"".join(struct.pack("<IIfBBHHH", cp_off, syl_off, sc, nc, ns, fs, 0, 0)
                                  for cp_off, syl_off, sc, nc, ns, fs in phrase_records))
    phrase_index_off, _ = add(b"".join(struct.pack("<I", i) for i in phrase_index))
    phrase_first_offs_off, _ = add(b"".join(struct.pack("<I", x) for x in first_offs))
    phrase_syls_off, _ = add(bytes(syl_pool))
    phrase_cps_off, _ = add(bytes(cp_pool))
    bigrams_off, _ = add(b"".join(struct.pack("<IIf", a, b, sc) for a, b, sc in bg_rows))

    total_size = len(sections)
    if total_size > MAX_PHY_BYTES:
        raise SystemExit(f"LM blob too large: {total_size} > {MAX_PHY_BYTES}")
    payload_hash = hashlib.sha256(bytes(sections[LM_HEADER_BYTES:])).digest()
    header = struct.pack(
        "<21I32s32s108s",
        LM_MAGIC, 1, vocab["token_version"], nsyl, len(char_list), len(phrase_entries), len(bg_rows),
        len(phrase_entries) and sum(len(e[1]) for e in phrase_entries),
        len(phrase_entries) and sum(len(e[0]) for e in phrase_entries),
        so, sb, syll_offs_off, chars_off, chars_offs_off, phrases_off, phrase_index_off,
        phrase_first_offs_off, phrase_syls_off, phrase_cps_off, bigrams_off, total_size,
        bytes.fromhex(vocab["vocab_sha256"]), payload_hash, b"\0" * 108,
    )
    assert len(header) == LM_HEADER_BYTES, len(header)
    sections[:LM_HEADER_BYTES] = header
    stats = {
        "bytes": total_size,
        "n_syllables": nsyl,
        "n_chars": len(char_list),
        "n_phrases": len(phrase_entries),
        "n_bigrams": len(bg_rows),
        "n_phrase_chars": sum(len(e[1]) for e in phrase_entries),
        "n_phrase_syls": sum(len(e[0]) for e in phrase_entries),
        "sha256": hashlib.sha256(bytes(sections)).hexdigest(),
        "payload_sha256": payload_hash.hex(),
        "sections": {
            "syll_blob": [so, sb], "chars": [chars_off, chars_bytes],
            "phrases": [phrases_off, len(phrase_entries) * 20],
            "bigrams": [bigrams_off, len(bg_rows) * 12],
        },
    }
    return bytes(sections), stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_BIN))
    ap.add_argument("--manifest", default=str(OUT_MANIFEST))
    ap.add_argument("--evidence", default=str(OUT_EVIDENCE))
    args = ap.parse_args()
    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    blob = DICT_PATH.read_bytes()
    lm, stats = build_lm(blob, vocab)
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(lm)
    manifest = {
        "schema": "cantonese-stt-lm/0",
        "source_dict": str(DICT_PATH.relative_to(ROOT)).replace("\\", "/"),
        "dict_sha256": hashlib.sha256(blob).hexdigest(),
        "vocab_sha256": vocab["vocab_sha256"],
        "builtin_command_texts": len(COMMAND_TEXTS),
        "note": "Reverse lexicon + proxy unigram/bigram from dictionary phrases and built-in command list; not a trained corpus LM.",
        **stats,
    }
    Path(args.manifest).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ev = Path(args.evidence); ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: stats[k] for k in ("bytes", "n_syllables", "n_chars", "n_phrases", "n_bigrams", "sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
