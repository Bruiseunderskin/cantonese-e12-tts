#!/usr/bin/env python3
"""Host reference oracle for dict_v1.bin (mirrors firmware g2p.c tokenization)."""
from __future__ import annotations
import argparse, json, struct, sys, unicodedata
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
DICT = ROOT / "release/g2p-dict-v1/dict_v1.bin"
INV = ROOT / "distillation/cantonese-token-inventory-v1.json"
PUNCT = {",":5,"，":5,":":5,"：":5,"、":5,".":6,"。":6,"?":7,"？":7,"!":8,"！":8,";":9,"；":9}
IGNORED = set(" \t\r\n\"'“”‘’()（）[]【】《》「」『』\ufffc")
class Dict:
    def __init__(self, path=DICT, inv=INV):
        b = path.read_bytes(); h = struct.unpack_from("<14I", b, 0)
        (self.magic, self.fmt, self.tokver, self.nchars, self.nphrases, self.nsyls, self.maxp,
         self.syl_blob_off, self.syl_offs_off, self.chars_off, self.phrases_off, self.keys_off,
         self.syls_off, self.total) = h
        assert self.magic == 0x31444743 and self.total == len(b)
        self.b = b
        self.offs = struct.unpack_from(f"<{self.nsyls}H", b, self.syl_offs_off)
        def syl(i):
            start = self.syl_blob_off + self.offs[i]
            end = b.index(0, start)
            return b[start:end].decode()
        self.syllables = [syl(i) for i in range(self.nsyls)]
        self.chars = {}
        for i in range(self.nchars):
            cp, s0, s1 = struct.unpack_from("<IHH", b, self.chars_off + i * 8)
            self.chars[chr(cp)] = [self.syllables[s0]] + ([] if s1 == 0xFFFF else [self.syllables[s1]])
        self.phrases = {}
        self.phrase_list = []
        for i in range(self.nphrases):
            ko, so, kl, sc, _ = struct.unpack_from("<IIBBH", b, self.phrases_off + i * 12)
            key = b[self.keys_off + ko:self.keys_off + ko + kl].decode()
            sy = [self.syllables[x] for x in struct.unpack_from(f"<{sc}H", b, self.syls_off + so * 2)]
            self.phrases[key] = sy; self.phrase_list.append(key)
        invj = json.loads(Path(inv).read_text())
        self.onsets = sorted([(t["text"], t["id"]) for t in invj["tokens"] if t["kind"] == "yue-onset"], key=lambda x: (-len(x[0]), x[0]))
        self.finals = {t["text"]: t["id"] for t in invj["tokens"] if t["kind"] == "yue-final"}
        self.onset_ids = {t: i for t, i in self.onsets}
        self.tone_ids = {t["text"]: t["id"] for t in invj["tokens"] if t["kind"] == "yue-tone"}
    def syl_tokens(self, s: str) -> list[int]:
        base, tone = s[:-1], s[-1]
        if base in ("m", "ng"):
            o, f = self.onset_ids["∅"], self.finals[base]
        else:
            o = f = None
            for ot, oid in self.onsets:
                if ot != "∅" and base.startswith(ot) and base[len(ot):] in self.finals:
                    o, f = oid, self.finals[base[len(ot):]]; break
            if o is None:
                if base in self.finals: o, f = self.onset_ids["∅"], self.finals[base]
                else: raise ValueError(f"bad syllable {s}")
        return [o, f, self.tone_ids[tone], 4]
    def tokenize(self, text: str):
        ids = [1]; jyut = []; unknown = []; n_unk = 0; n_syl = 0
        i = 0
        while i < len(text):
            c = text[i]
            if c in IGNORED: i += 1; continue
            if c in PUNCT: ids.append(PUNCT[c]); i += 1; continue
            hit = None
            for l in range(min(self.maxp, len(text) - i), 1, -1):
                p = text[i:i+l]
                if p in self.phrases: hit = (l, self.phrases[p]); break
            if hit:
                for s in hit[1]:
                    ids.extend(self.syl_tokens(s)); jyut.append(s); n_syl += 1
                i += hit[0]; continue
            if c in self.chars:
                for s in self.chars[c]:
                    ids.extend(self.syl_tokens(s)); jyut.append(s); n_syl += 1
                i += 1; continue
            n_unk += 1
            if c not in unknown: unknown.append(c)
            i += 1
        ids.append(2)
        return {"chars": len(text), "tokens": len(ids), "syllables": n_syl, "jyutping": " ".join(jyut),
                "ids": ids, "unknown": [f"U+{ord(c):04X}" for c in unknown], "unknown_total": n_unk}
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*"); ap.add_argument("--json", action="store_true"); ap.add_argument("--file")
    a = ap.parse_args()
    d = Dict()
    texts = [Path(a.file).read_text().strip()] if a.file else (a.text or ["多謝咁多位", "港交所想學人哋倫交所", "今日天氣好好，我哋去飲茶。"])
    if a.json:
        print(json.dumps([{"text": t, **d.tokenize(t)} for t in texts], ensure_ascii=False, indent=2)); return 0
    for t in texts:
        r = d.tokenize(t)
        print(t); print(" jyutping:", r["jyutping"]); print(" tokens:", r["tokens"], " syllables:", r["syllables"], " unknown:", r["unknown"]); print(" ids:", ",".join(map(str, r["ids"])))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
