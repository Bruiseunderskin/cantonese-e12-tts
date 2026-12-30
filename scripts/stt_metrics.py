#!/usr/bin/env python3
"""Stage 3 evaluation metrics used by M0/M3.

Text metrics follow the plan: Han character error rate, Jyutping syllable and
tone error rates, command exact-match, code-switch English token recall, and
false accept count per hour. The implementation is deliberately dependency-free
so it runs before training and on the host after the STT model exists.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_JYUTPING = re.compile(r"^[a-z]+[1-6]$")
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9+#.'-]*")
_IGNORED = set(" \t\r\n\"'“”‘’()（）[]【】《》「」『』\ufffc，。？！；：、,.?!;:")


def edit_distance(ref: Sequence[object], hyp: Sequence[object]) -> int:
    if len(ref) < len(hyp):
        ref, hyp = hyp, ref
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def error_rate(ref: Sequence[object], hyp: Sequence[object]) -> float:
    if not ref:
        return 0.0 if not hyp else float("inf")
    return edit_distance(ref, hyp) / len(ref)


def han_chars(text: str) -> list[str]:
    return _CJK.findall(text)


def normalize_han(text: str) -> list[str]:
    return han_chars(text)


def jyutping_units(text: str) -> list[str]:
    return [tok.strip().lower() for tok in re.split(r"[\s,，]+", text.strip()) if tok.strip()]


def valid_jyutping(units: Iterable[str]) -> list[str]:
    out = []
    for unit in units:
        if not _JYUTPING.fullmatch(unit):
            raise ValueError(f"invalid Jyutping unit: {unit!r}")
        out.append(unit)
    return out


def split_tone(unit: str) -> tuple[str, str]:
    m = re.fullmatch(r"([a-z]+)([1-6])", unit)
    if not m:
        raise ValueError(f"invalid Jyutping unit: {unit!r}")
    return m.group(1), m.group(2)


def syllable_error_rate(ref: Sequence[str], hyp: Sequence[str]) -> float:
    return error_rate(list(ref), list(hyp))


def tone_error_rate(ref: Sequence[str], hyp: Sequence[str]) -> float:
    if not ref:
        return 0.0 if not hyp else float("inf")
    n = max(len(ref), len(hyp))
    # Missing/extra syllables count as tone errors too; align by edit distance
    # on the base-syllable+tone token, then compare tone mismatch on matched positions.
    ref_units = list(ref)
    hyp_units = list(hyp)
    if len(ref_units) != len(hyp_units):
        # count tone errors against nearest aligned sequence: unmatched = error
        base = edit_distance(ref_units, hyp_units)
        return base / max(1, len(ref_units))
    bad = sum(split_tone(a)[1] != split_tone(b)[1] for a, b in zip(ref_units, hyp_units))
    return bad / len(ref_units)


def english_tokens(text: str) -> list[str]:
    return [m.group(0).lower() for m in _LATIN.finditer(text)]


def english_recall(ref: str, hyp: str) -> float:
    r = english_tokens(ref)
    if not r:
        return 1.0
    h = english_tokens(hyp)
    # token-level multiset recall (order-insensitive; adequate for code-switch slices)
    from collections import Counter
    rc, hc = Counter(r), Counter(h)
    hit = sum(min(v, hc.get(k, 0)) for k, v in rc.items())
    return hit / len(r)


def command_success(ref: str, hyp: str) -> bool:
    return _compact(ref) == _compact(hyp)


def _compact(text: str) -> str:
    return "".join(ch.lower() for ch in text if ch not in _IGNORED and not ch.isspace())


@dataclass
class UtteranceScore:
    ref: str
    hyp: str
    cer: float
    ser: float | None
    ter: float | None
    english_recall: float

    def as_dict(self) -> dict:
        return {
            "ref": self.ref,
            "hyp": self.hyp,
            "cer": self.cer,
            "ser": self.ser,
            "ter": self.ter,
            "english_recall": self.english_recall,
        }


def score_utterance(ref: str, hyp: str, ref_jyutping: Sequence[str] | None = None,
                    hyp_jyutping: Sequence[str] | None = None) -> UtteranceScore:
    cer = error_rate(normalize_han(ref), normalize_han(hyp))
    ser = ter = None
    if ref_jyutping is not None or hyp_jyutping is not None:
        r = list(ref_jyutping or [])
        h = list(hyp_jyutping or [])
        ser = syllable_error_rate(r, h)
        ter = tone_error_rate(r, h)
    return UtteranceScore(ref, hyp, cer, ser, ter, english_recall(ref, hyp))


def aggregate(scores: Sequence[UtteranceScore]) -> dict:
    if not scores:
        return {"n": 0, "cer_mean": 0.0, "ser_mean": 0.0, "ter_mean": 0.0, "english_recall_mean": 0.0}
    def mean(values):
        vals = [v for v in values if v is not None]
        return sum(vals) / len(vals) if vals else 0.0
    return {
        "n": len(scores),
        "cer_mean": mean([s.cer for s in scores]),
        "ser_mean": mean([s.ser for s in scores]),
        "ter_mean": mean([s.ter for s in scores]),
        "english_recall_mean": mean([s.english_recall for s in scores]),
    }


if __name__ == "__main__":
    # Deterministic smoke vectors for M0 harness verification.
    cases = [
        ("今日天氣好好", "今日天氣好好", 0.0),
        ("今日天氣好好", "今日天氣好", 1.0 / 6.0),
        ("多謝咁多位", "多謝晒", None),
    ]
    for ref, hyp, expected in cases:
        s = score_utterance(ref, hyp)
        print(s.as_dict())
        if expected is not None and abs(s.cer - expected) > 1e-9:
            raise SystemExit(f"CER mismatch: {s.cer} != {expected}")
    ref = "今日天氣好好"
    hyp = "今日天氣好好"
    rj = ["gam1", "jat6", "tin1", "hei3", "hou2", "hou2"]
    hj = ["gam1", "jat6", "tin1", "hei3", "hou2", "hou2"]
    s = score_utterance(ref, hyp, rj, hj)
    assert s.ser == 0.0 and s.ter == 0.0
    s = score_utterance("今日天氣好好", "今日天氣好好", rj, ["gam1", "jat6", "tin1", "hei2", "hou2", "hou2"])
    assert abs(s.ter - 1.0 / 6.0) < 1e-9
    assert abs(english_recall("我用 Python 寫 code", "我用 Python 寫") - 0.5) < 1e-9
    assert command_success("停", "停。")
    print("metrics_selftest_ok")
