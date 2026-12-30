#!/usr/bin/env python3
"""Build compact Stage 2 G2P dictionary v1 from ToJyutping 3.3.0 (BSD-2-Clause)."""
from __future__ import annotations
import hashlib, json, struct, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "distillation"))
from cantonese_frontend import CantoneseFrontend  # noqa: E402
from ToJyutping.Trie import root  # noqa: E402
from opencc import OpenCC  # noqa: E402
from wordfreq import top_n_list, zipf_frequency  # noqa: E402

OUT = ROOT / "release" / "g2p-dict-v1"
DICT = OUT / "dict_v1.bin"
HDR = ROOT / "firmware" / "main" / "g2p_format.h"
INV = ROOT / "firmware" / "main" / "g2p_inventory_v1.h"
PRIORITY = [
    "多謝咁多位", "港交所想學人哋倫交所", "今日天氣好好，我哋去飲茶。",
    "我而家測試緊 ESP32-S3 上面嘅廣東話語音合成速度。",
    "今日係十二月三十號，我想試下喺呢部機上面跑廣東話語音合成，睇下速度夠唔夠快，可唔可以順暢咁講完一段長啲嘅說話，等我知道實際表現同埋仲有咩地方要改善，然後再決定下一步應該點樣做會好啲。",
    "多謝", "你好", "今日", "天氣", "我哋", "飲茶", "港交所", "倫交所", "廣東話", "語音", "合成", "速度", "測試",
]
CANTONESE_COMMON = "嘅咗哋喺佢唔冇啲嚟咁啱㗎喇嘢呢嗰乜咩噉睇搵諗瞓攰靚叻慳錫氹冚掟揸捽啜嘢"

def flat(x):
    return [str(y) for y in x] if isinstance(x, (list, tuple)) else [str(x)]

def syl_ok(s: str, front: CantoneseFrontend) -> bool:
    try:
        split_syllable(s, front)
        return True
    except ValueError:
        return False

def split_syllable(s: str, front: CantoneseFrontend) -> tuple[int, int, int]:
    base, tone = s[:-1], s[-1]
    if tone not in "123456": raise ValueError(s)
    if base in {"m", "ng"}:
        onset, final = "∅", base
    else:
        for o in front.onset_order:
            if base.startswith(o) and base[len(o):] in front.finals:
                onset, final = o, base[len(o):]
                break
        else:
            if base in front.finals: onset, final = "∅", base
            else: raise ValueError(f"bad syllable {s}")
    if onset not in front.text_to_id or final not in front.text_to_id:
        raise ValueError(f"missing token for {s}: {onset}/{final}")
    return front.text_to_id[onset], front.text_to_id[final], front.text_to_id[tone]

def main() -> int:
    front = CantoneseFrontend()
    t2s, s2hk, s2tw = OpenCC("t2s"), OpenCC("s2hk"), OpenCC("s2tw")
    valid_cache: dict[str, bool] = {}
    def is_valid_char(c: str) -> bool:
        """Accept HK/TW traditional forms and shared/changed glyphs; reject simplified-only."""
        v = valid_cache.get(c)
        if v is not None:
            return v
        a = t2s.convert(c)
        b = s2hk.convert(c)
        v = len(a) == 1 and len(b) == 1 and (b == c or a != c)
        valid_cache[c] = v
        return v
    def is_cjk(c: str) -> bool:
        o = ord(c)
        return 0x3400 <= o <= 0x4dbf or 0x4e00 <= o <= 0x9fff or 0xf900 <= o <= 0xfaff or 0x20000 <= o <= 0x323af
    chars: dict[str, list[str]] = {}
    phrases: dict[str, list[str]] = {}
    def walk(n, path):
        v = getattr(n, "v", None)
        if v:
            syl = flat(v[0])
            if len(path) == 1: chars.setdefault(path, syl)
            else: phrases.setdefault(path, syl)
        for ch, child in n.items():
            if ch not in ("v", "m"): walk(child, path + ch)
    walk(root, "")
    allowed_chars = {c: s for c, s in chars.items() if is_cjk(c) and is_valid_char(c) and all(syl_ok(x, front) for x in s)}
    allowed_phrases = {p: s for p, s in phrases.items() if 2 <= len(p) <= 6 and all(is_cjk(c) and is_valid_char(c) for c in p) and len(s) <= 8 and all(syl_ok(x, front) for x in s)}
    # Character ranking: wordfreq top words (offline ranking only) + forced chars + Cantonese common.
    weights: dict[str, float] = {}
    for w in top_n_list("zh", 100000):
        z = zipf_frequency(w, "zh")
        if z <= 0: continue
        wt = 10 ** (z - 8)
        # s2hk/s2tw keep common shared glyphs (吃) and standard forms (為),
        # unlike s2t which can prefer obscure variants (喫/爲).
        for tw in {s2hk.convert(w), s2tw.convert(w)}:
            for c in set(tw):
                if c in allowed_chars: weights[c] = weights.get(c, 0.0) + wt
    forced = set(c for t in PRIORITY for c in t if c in allowed_chars)
    forced.update(c for c in CANTONESE_COMMON if c in allowed_chars)
    forced.update(c for c in "為吃説嚐" if c in allowed_chars)
    ranked = sorted(allowed_chars, key=lambda c: (-weights.get(c, 0.0), c))
    sel_chars = set(forced)
    for c in ranked:
        if len(sel_chars) >= 8000: break
        sel_chars.add(c)
    if len(sel_chars) < 8000: raise SystemExit("not enough traditional chars")
    sel_chars = sorted(sel_chars)
    char_read = {c: allowed_chars[c] for c in sel_chars}
    # Phrase selection: forced substrings + true exceptions ranked by score.
    forced_phrases: set[str] = set()
    for text in PRIORITY:
        for n in range(2, 7):
            for i in range(0, len(text) - n + 1):
                p = text[i:i+n]
                if p in allowed_phrases and all(c in sel_chars for c in p):
                    forced_phrases.add(p)
    def phrase_score(p: str) -> float:
        z = zipf_frequency(p, "zh")
        ws = sum(weights.get(c, 0.0) for c in p)
        return (10 ** z if z > 0 else 0.0) + ws * 1e-3
    candidates = []
    for p, syl in allowed_phrases.items():
        if not all(c in sel_chars for c in p): continue
        default = [s for c in p for s in allowed_chars[c]]
        exc = syl != default
        candidates.append((0 if p in forced_phrases else 1, 0 if exc else 1, -phrase_score(p), p, syl))
    candidates.sort()
    TARGET_PHRASES = 7000
    MAX_DICT_BYTES = 252 * 1024
    sel_phrases = [(p, syl) for *_, p, syl in candidates[:TARGET_PHRASES]]
    if len(sel_phrases) < 5000: raise SystemExit("not enough phrases")
    # Syllable table
    syl_set = sorted({s for s in char_read.values() for s in s} | {s for _, syl in sel_phrases for s in syl})
    syl_id = {s: i for i, s in enumerate(syl_set)}
    if len(syl_set) > 65535: raise SystemExit("syllable table too big")
    # Sections
    syl_blob = b"".join(s.encode() + b"\0" for s in syl_set)
    if len(syl_blob) > 65535: raise SystemExit("syl blob too big")
    syl_offs = b"".join(struct.pack("<H", off) for off in (0,))  # placeholder
    offs = []
    cur = 0
    for s in syl_set:
        offs.append(cur); cur += len(s.encode()) + 1
    syl_offs = b"".join(struct.pack("<H", x) for x in offs)
    char_entries = b"".join(
        struct.pack("<IHH", ord(c), syl_id[char_read[c][0]], syl_id[char_read[c][1]] if len(char_read[c]) > 1 else 0xFFFF)
        for c in sel_chars
    )
    phrase_entries = bytearray(); keys_blob = bytearray(); syls_blob = bytearray(); key_cur = 0; syl_cur = 0
    for p, syl in sorted(sel_phrases, key=lambda kv: kv[0].encode()):
        kb = p.encode()
        phrase_entries += struct.pack("<IIBBH", key_cur, syl_cur // 2, len(kb), len(syl), 0)
        keys_blob += kb; key_cur += len(kb)
        for s in syl: syls_blob += struct.pack("<H", syl_id[s]); syl_cur += 2
    def align4(b: bytes, base: int) -> tuple[bytes, int]:
        pad = (-base) & 3
        return b + b"\0" * pad, base + pad + len(b)
    sections = bytearray(b"\0" * 128)
    def add(data: bytes) -> int:
        pos = len(sections)
        sections.extend(data)
        while len(sections) & 3: sections.append(0)
        return pos
    off_syl_blob = add(syl_blob); off_syl_offs = add(syl_offs)
    off_chars = add(char_entries); off_phrases = add(bytes(phrase_entries))
    off_keys = add(bytes(keys_blob)); off_syls = add(bytes(syls_blob))
    total = len(sections)
    # Keep a safety margin below the 256 KiB dict partition.
    while total > MAX_DICT_BYTES and len(sel_phrases) > 5000:
        sel_phrases.pop()
        # rebuild down-tail sections is complex: fail-safe guard instead of silent oversized image
        raise SystemExit(f"dictionary too big: {total} > {MAX_DICT_BYTES}; reduce TARGET_PHRASES")
    payload_hash = hashlib.sha256(bytes(sections[128:])).digest()
    header = struct.pack(
        "<14I", 0x31444743, 1, 1, len(sel_chars), len(sel_phrases), len(syl_set), 6,
        off_syl_blob, off_syl_offs, off_chars, off_phrases, off_keys, off_syls, total
    ) + payload_hash + b"\0" * 40
    assert len(header) == 128
    sections[:128] = header
    if total >= 256 * 1024: raise SystemExit(f"dict too big: {total}")
    OUT.mkdir(parents=True, exist_ok=True)
    DICT.write_bytes(bytes(sections))
    # Host-side compact copy of inventory header for firmware
    inv = json.loads((ROOT / "distillation" / "cantonese-token-inventory-v1.json").read_text())
    onsets = [(t["text"], t["id"]) for t in inv["tokens"] if t["kind"] == "yue-onset"]
    finals = [(t["text"], t["id"]) for t in inv["tokens"] if t["kind"] == "yue-final"]
    onsets.sort(key=lambda x: (-len(x[0]), x[0]))
    lines = ["/* Generated by scripts/build_g2p_dict.py from cantonese-token-inventory-v1.json */", "#pragma once", "#include <stdint.h>",
             "#define G2P_INV_VERSION 1", "#define G2P_TOKEN_BOS 1", "#define G2P_TOKEN_EOS 2", "#define G2P_TOKEN_SYLLABLE 4",
             f"#define G2P_ONSET_COUNT {len(onsets)}", f"#define G2P_FINAL_COUNT {len(finals)}",
             "typedef struct { const char *text; uint8_t id; } g2p_token_map_t;",
             "static const g2p_token_map_t G2P_ONSETS[] = {" + ", ".join(f'{{{json.dumps(t)}, {i}}}' for t, i in onsets) + "};",
             "static const g2p_token_map_t G2P_FINALS[] = {" + ", ".join(f'{{{json.dumps(t)}, {i}}}' for t, i in finals) + "};"]
    HDR.write_text("/* G2P dictionary v1 format. SPDX-License-Identifier: MIT */\n#pragma once\n#include <stdint.h>\n"
        "#define G2P_DICT_LABEL \"dict\"\n#define G2P_DICT_SUBTYPE 0x40\n#define G2P_DICT_MAGIC 0x31444743u\n#define G2P_DICT_HEADER_BYTES 128u\n"
        f"#define G2P_DICT_FORMAT_VERSION 1u\n#define G2P_DICT_TOKEN_VERSION 1u\n#define G2P_DICT_CHAR_COUNT {len(sel_chars)}u\n#define G2P_DICT_PHRASE_COUNT {len(sel_phrases)}u\n"
        "#define G2P_NO_SYLLABLE 0xFFFFu\n"
        "typedef struct { uint32_t magic, format_version, token_version, char_count, phrase_count, syllable_count, max_phrase_chars;\n"
        "  uint32_t syllables_off, syllable_offsets_off, chars_off, phrases_off, phrase_keys_off, phrase_syls_off, total_size;\n"
        "  uint8_t payload_sha256[32]; uint8_t reserved[40]; } g2p_dict_header_t;\n"
        "typedef struct { uint32_t codepoint; uint16_t syl[2]; } g2p_char_entry_t;\n"
        "typedef struct { uint32_t key_off, syl_off; uint8_t key_len, syl_count, reserved[2]; } g2p_phrase_entry_t;\n"
        "_Static_assert(sizeof(g2p_dict_header_t)==128,\"\"); _Static_assert(sizeof(g2p_char_entry_t)==8,\"\"); _Static_assert(sizeof(g2p_phrase_entry_t)==12,\"\");\n")
    INV.write_text("\n".join(lines) + "\n")
    manifest = {"schema": "cantonese-e12-g2p-dict/1", "source": "ToJyutping 3.3.0", "licence": "BSD-2-Clause (see firmware/main/third_party/ToJyutping-3.3.0-LICENSE.txt)",
                "format_version": 1, "token_version": 1, "chars": len(sel_chars), "phrases": len(sel_phrases), "syllables": len(syl_set),
                "bytes": total, "sha256": hashlib.sha256(bytes(sections)).hexdigest(), "phrase_exceptions": sum(1 for p, syl in sel_phrases if syl != [s for c in p for s in allowed_chars[c]]),
                "ranking_note": "wordfreq 0.x offline ranking only; not redistributed",
                "universal_scope": "8000 HK/TW traditional common chars (wordfreq zh converted via s2hk/s2tw + Cantonese colloquial + forced); true phrase exceptions ranked by wordfreq + forced; excludes simplified-only/English/digits; <=252KiB safety margin"}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
