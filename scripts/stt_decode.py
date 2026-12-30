#!/usr/bin/env python3
"""Stage 3 STT decoding: CTC greedy with factorized aux heads + reverse-lexicon
beam search with bigram rescoring. Pure numpy; mirrors firmware/main/stt/stt_decode.c.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VOCAB_PATH = ROOT / "release/stt-labels-v1/vocab.json"
LM_PATH = ROOT / "release/stt-lm-v0/stt_lm.bin"
LM_MAGIC = 0x314D4C53
LM_HEADER_FMT = "<21I32s32s108s"
LM_HEADER_BYTES = 256
LM_HEADER_FIELDS = [
    "magic", "format_version", "token_version", "n_syllables", "n_chars", "n_phrases",
    "n_bigrams", "total_chars_in_phrases", "total_syls_in_phrases", "syll_blob_off",
    "syll_blob_bytes", "syll_offs_off", "chars_off", "chars_offs_off", "phrases_off",
    "phrase_index_off", "phrase_first_offs_off", "phrase_syls_off", "phrase_cps_off",
    "bigrams_off", "total_size",
]


def softmax(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    m = x.max(axis=-1, keepdims=True)
    e = np.exp(x - m)
    return e / e.sum(axis=-1, keepdims=True)


class ReverseLM:
    def __init__(self, path: Path = LM_PATH):
        blob = Path(path).read_bytes()
        vals = struct.unpack_from(LM_HEADER_FMT, blob, 0)
        h = dict(zip(LM_HEADER_FIELDS, vals[: len(LM_HEADER_FIELDS)]))
        if h["magic"] != LM_MAGIC:
            raise ValueError("bad STT LM magic")
        if h["total_size"] != len(blob):
            raise ValueError("STT LM size mismatch")
        self.h = h
        self.blob = blob
        nsyl = h["n_syllables"]
        sb = h["syll_blob_off"]
        offs = struct.unpack_from(f"<{nsyl}H", blob, h["syll_offs_off"])
        self.syllables = []
        for i in range(nsyl):
            start = sb + offs[i]
            end = blob.index(b"\0", start)
            self.syllables.append(blob[start:end].decode("utf-8"))
        self.syl_to_id = {s: i for i, s in enumerate(self.syllables)}
        chars_offs = struct.unpack_from(f"<{nsyl + 1}I", blob, h["chars_offs_off"])
        self.chars = []
        for i in range(nsyl):
            a, b = chars_offs[i], chars_offs[i + 1]
            cand = []
            for j in range(a, b):
                cp, sc, _, _ = struct.unpack_from("<IfHH", blob, h["chars_off"] + j * 12)
                cand.append((int(cp), float(sc)))
            self.chars.append(cand)
        self.phrases = []
        for j in range(h["n_phrases"]):
            cp_off, syl_off, score, nc, ns, first_syl, _, _ = struct.unpack_from(
                "<IIfBBHHH", blob, h["phrases_off"] + j * 20)
            cps = struct.unpack_from(f"<{nc}I", blob, h["phrase_cps_off"] + cp_off * 4)
            sids = tuple(struct.unpack_from(f"<{ns}H", blob, h["phrase_syls_off"] + syl_off * 2))
            self.phrases.append({"text": "".join(chr(c) for c in cps), "text_cps": cps,
                                 "sids": sids, "score": float(score), "first_syl": int(first_syl)})
        self.phrase_index = struct.unpack_from(f"<{h['n_phrases']}I", blob, h["phrase_index_off"])
        self.first_offs = struct.unpack_from(f"<{nsyl + 1}I", blob, h["phrase_first_offs_off"])
        self.bigrams = {}
        for j in range(h["n_bigrams"]):
            c1, c2, sc = struct.unpack_from("<IIf", blob, h["bigrams_off"] + j * 12)
            self.bigrams[(int(c1), int(c2))] = float(sc)

    def phrases_for_first(self, syl_id: int):
        start = self.first_offs[syl_id]; end = self.first_offs[syl_id + 1]
        for k in range(start, end):
            yield self.phrases[self.phrase_index[k]]

    def bigram(self, cp1: int, cp2: int) -> float:
        return self.bigrams.get((cp1, cp2), 0.0)


def decode_lm_syllables(lm: ReverseLM, syllables: list[str], beam: int = 8) -> tuple[str, float, float]:
    """Beam Viterbi over lexicon chars/phrases. Returns (text, coverage, score).

    coverage = fraction of input syllables present in the lexicon (unknown
    syllables are emitted as <syllable> markers and never guessed).
    """
    ids = [lm.syl_to_id.get(s) for s in syllables]
    n = len(ids)
    if n == 0:
        return "", 1.0, 0.0
    layers = [[("", None, 0.0)] for _ in range(n + 1)]

    def prune(states):
        best = {}
        for text, last, sc in states:
            if text not in best or sc > best[text][0]:
                best[text] = (sc, last)
        return [(t, v[1], v[0]) for t, v in sorted(best.items(), key=lambda kv: -kv[1][0])[:beam]]

    for pos in range(n):
        if not layers[pos]:
            continue
        frontier = layers[pos] if pos == 0 else prune(layers[pos])
        sid = ids[pos]
        if sid is None:
            for text, last, sc in frontier:
                layers[pos + 1].append((text + "<" + syllables[pos] + ">", None, sc - 3.0))
        else:
            for text, last, sc in frontier:
                for cp, csc in lm.chars[sid]:
                    ch = chr(cp)
                    add = (lm.bigram(last, cp) if last is not None else 0.0) + csc
                    layers[pos + 1].append((text + ch, cp, sc + add))
                for ph in lm.phrases_for_first(sid):
                    ns = len(ph["sids"])
                    if pos + ns > n or tuple(ids[pos:pos + ns]) != ph["sids"]:
                        continue
                    cps = ph["text_cps"]
                    extra = lm.bigram(last, cps[0]) if last is not None else 0.0
                    for a, b in zip(cps, cps[1:]):
                        extra += lm.bigram(a, b) * 0.5
                    layers[pos + ns].append((text + ph["text"], cps[-1], sc + ph["score"] + extra))
        layers[pos + 1] = prune(layers[pos + 1])
    if not layers[n]:
        return "<unk>", 0.0, -99.0
    text, last, sc = max(layers[n], key=lambda st: st[2])
    known = sum(1 for sid in ids if sid is not None)
    return text, known / n, float(sc)


def greedy_tokens(logits: dict, vocab: dict) -> dict:
    """logits: dict main/onset/final/tone arrays [T, classes] -> token stream + confidence."""
    main = np.asarray(logits["main"], dtype=np.float32)
    tone = np.asarray(logits["tone"], dtype=np.float32)
    onset = np.asarray(logits["onset"], dtype=np.float32)
    final = np.asarray(logits["final"], dtype=np.float32)
    pm = softmax(main); pt = softmax(tone); po = softmax(onset); pf = softmax(final)
    am = pm.argmax(-1); at = pt.argmax(-1); ao = po.argmax(-1); af = pf.argmax(-1)
    toneless = vocab["main"]["toneless"]
    eng_off = vocab["main"]["english_offset"]
    english = vocab["main"]["english"]
    t_units = vocab["tone"]["units"]
    o_units = vocab["onset"]["units"]
    f_units = vocab["final"]["units"]
    tokens = []
    prev = None
    confs = []
    for t in range(am.shape[0]):
        idx = int(am[t])
        if idx == 0 or idx == prev:
            prev = idx
            continue
        prev = idx
        if 1 <= idx < eng_off:
            base = toneless[idx - 1]
            ti = int(at[t])
            tone_conf = float(pt[t, ti]) if ti > 0 else 0.0
            if ti == 0:
                ti = 1 + int(np.argmax(pt[t, 1:]))
                tone_conf = float(pt[t, ti]) * 0.5
            oi = int(ao[t]); fi = int(af[t])
            o_s = o_units[oi - 1] if oi > 0 else "?"
            f_s = f_units[fi - 1] if fi > 0 else "?"
            aux_agree = (o_s + f_s == base) or (o_s == "∅" and f_s == base)
            tokens.append({"type": "syllable", "value": base + t_units[ti - 1], "base": base,
                           "tone": t_units[ti - 1], "onset": o_s, "final": f_s,
                           "aux_agree": bool(aux_agree), "conf": float(pm[t, idx]),
                           "tone_conf": tone_conf})
            confs.append(float(pm[t, idx]) * (0.75 + 0.25 * tone_conf))
        else:
            ch = english[idx - eng_off]
            tokens.append({"type": "english", "value": ch, "conf": float(pm[t, idx])})
            confs.append(float(pm[t, idx]))
    confidence = float(np.exp(np.mean(np.log(np.maximum(confs, 1e-6))))) if confs else 0.0
    return {"tokens": tokens, "confidence": confidence, "frames": int(am.shape[0])}


def tokens_to_text(tokens: list[dict], lm: ReverseLM, beam: int = 8) -> dict:
    """Convert greedy token stream to text + lexical coverage + confidence."""
    parts = []
    unknown = []
    syl_run = []
    confs = []
    coverage_num = 0
    coverage_den = 0
    score_total = 0.0

    def flush_syllables():
        nonlocal coverage_num, coverage_den, score_total
        if not syl_run:
            return
        vals = [t["value"] for t in syl_run]
        text, cov, sc = decode_lm_syllables(lm, vals, beam=beam)
        parts.append(text)
        coverage_num += sum(1 for v in vals if v in lm.syl_to_id)
        coverage_den += len(vals)
        score_total += sc
        for t in syl_run:
            confs.append(float(t.get("conf", 0.0)))
            if t["value"] not in lm.syl_to_id:
                unknown.append(t["value"])
        syl_run.clear()

    english_parts = []
    eng_word = ""

    def flush_english():
        nonlocal eng_word
        if eng_word:
            parts.append(eng_word)
            english_parts.append(eng_word)
            eng_word = ""

    for tok in tokens:
        if tok["type"] == "syllable":
            flush_english()
            syl_run.append(tok)
        else:
            flush_syllables()
            ch = tok["value"]
            confs.append(float(tok.get("conf", 0.0)))
            if ch.isalnum() or ch in "'-":
                eng_word += ch
            else:
                flush_english()
    flush_syllables()
    flush_english()
    text = "".join(parts)
    lexical_cov = (coverage_num / coverage_den) if coverage_den else 1.0
    mean_conf = float(np.mean(confs)) if confs else 0.0
    return {
        "text": text,
        "english": english_parts,
        "unknown": sorted(set(unknown)),
        "lexical_coverage": lexical_cov,
        "confidence": float(mean_conf * (0.5 + 0.5 * lexical_cov)),
        "score": float(score_total),
    }


def decode_logits(logits: dict, vocab: dict, lm: ReverseLM, beam: int = 8) -> dict:
    g = greedy_tokens(logits, vocab)
    d = tokens_to_text(g["tokens"], lm, beam=beam)
    return {
        "text": d["text"],
        "english": d["english"],
        "unknown": d["unknown"],
        "confidence": d["confidence"],
        "frame_confidence": g["confidence"],
        "lexical_coverage": d["lexical_coverage"],
        "score": d["score"],
        "tokens": [{"type": t["type"], "value": t["value"],
                    "conf": round(float(t.get("conf", 0.0)), 4),
                    "aux_agree": t.get("aux_agree", True)} for t in g["tokens"]],
    }


def match_local_command(text: str) -> str | None:
    """Offline command mapping (ADR 0004: stop, volume, replay)."""
    t = "".join(ch for ch in text.lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    if any(w in t for w in ("停", "唔好講", "收聲", "stop", "停止播放", "停播")):
        return "stop"
    if any(w in t for w in ("大聲", "volumeup", "volup", "音量加")):
        return "volume_up"
    if any(w in t for w in ("細聲", "volumedown", "voldown", "音量減", "靜啲")):
        return "volume_down"
    if any(w in t for w in ("再講", "重播", "講多次", "repeat", "再播")):
        return "replay"
    if any(w in t for w in ("聽緊", "聽唔到", "status", "狀態")):
        return "status"
    return None


if __name__ == "__main__":
    from stt_vocab import split_syllable
    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    lm = ReverseLM()
    print(f"stt_decode_lm_ok syllables={len(lm.syllables)} phrases={len(lm.phrases)} bigrams={len(lm.bigrams)}")
    test_syll = ["nei5", "hou2"]
    T = 4
    main_logits = np.full((T, vocab["main"]["size"]), -10.0, dtype=np.float32)
    tone_logits = np.full((T, vocab["tone"]["size"]), -10.0, dtype=np.float32)
    onset_logits = np.full((T, vocab["onset"]["size"]), -10.0, dtype=np.float32)
    final_logits = np.full((T, vocab["final"]["size"]), -10.0, dtype=np.float32)
    for t, syl in enumerate(test_syll):
        base, tone = syl[:-1], syl[-1]
        mid = 1 + vocab["main"]["toneless"].index(base)
        main_logits[t, mid] = 10.0
        tone_logits[t, 1 + vocab["tone"]["units"].index(tone)] = 10.0
        o, f, _ = split_syllable(syl, set(vocab["onsets"]), set(vocab["finals"]), set(vocab["tones"]))
        onset_logits[t, 1 + vocab["onset"]["units"].index(o)] = 10.0
        final_logits[t, 1 + vocab["final"]["units"].index(f)] = 10.0
    main_logits[2, 0] = 10.0; tone_logits[2, 0] = 10.0; onset_logits[2, 0] = 10.0; final_logits[2, 0] = 10.0
    main_logits[3, 0] = 10.0
    res = decode_logits({"main": main_logits, "onset": onset_logits, "final": final_logits, "tone": tone_logits}, vocab, lm)
    print(json.dumps({k: res[k] for k in ("text", "confidence", "lexical_coverage", "unknown")}, ensure_ascii=False))
    assert res["text"], res
    assert match_local_command("停") == "stop"
    print("stt_decode_selftest_ok")


# ---------------------------------------------------------------------------
# Soft-tone / tone-CTC decoding (Stage 3 v4 experimental; Python eval first)
# ---------------------------------------------------------------------------
def _tone_probs_from_logits(tone_logits: np.ndarray) -> np.ndarray:
    return softmax(tone_logits)


def _collapse_ctc_ids(am: np.ndarray, blank: int = 0) -> list[tuple[int, int]]:
    """Return [(id, frame)] collapsed CTC tokens."""
    out = []
    prev = None
    for t, v in enumerate(am):
        v = int(v)
        if v != 0 and v != prev:
            out.append((v, t))
        prev = v
    return out


def decode_tokens_soft(logits: dict, vocab: dict, use_tone_ctc: bool = False) -> list[dict]:
    """Greedy main/onset/final + tone probabilities per syllable token.

    If use_tone_ctc, collapse the tone head CTC stream and pair tone tokens with
    syllable tokens in order when counts match; otherwise read tone at main spike.
    """
    main = np.asarray(logits["main"], dtype=np.float32)
    tone = np.asarray(logits["tone"], dtype=np.float32)
    onset = np.asarray(logits["onset"], dtype=np.float32)
    final = np.asarray(logits["final"], dtype=np.float32)
    pm = softmax(main); pt = _tone_probs_from_logits(tone)
    po = softmax(onset); pf = softmax(final)
    am = pm.argmax(-1); at = pt.argmax(-1); ao = po.argmax(-1); af = pf.argmax(-1)
    toneless = vocab["main"]["toneless"]; eng_off = vocab["main"]["english_offset"]
    english = vocab["main"]["english"]
    o_units = vocab["onset"]["units"]; f_units = vocab["final"]["units"]
    # main tokens with frames
    raw = []
    prev = None
    for t in range(am.shape[0]):
        idx = int(am[t])
        if idx == 0 or idx == prev:
            prev = idx
            continue
        prev = idx
        if 1 <= idx < eng_off:
            base = toneless[idx - 1]
            oi = int(ao[t]); fi = int(af[t])
            o_s = o_units[oi - 1] if oi > 0 else "?"
            f_s = f_units[fi - 1] if fi > 0 else "?"
            raw.append({"type": "syllable", "base": base, "frame": t,
                        "main_conf": float(pm[t, idx]),
                        "tone_probs": pt[t].astype(np.float32).copy(),
                        "aux_agree": bool((o_s + f_s == base) or (o_s == "∅" and f_s == base))})
        else:
            raw.append({"type": "english", "value": english[idx - eng_off],
                        "frame": t, "main_conf": float(pm[t, idx])})
    syls = [r for r in raw if r["type"] == "syllable"]
    if use_tone_ctc:
        tone_seq = _collapse_ctc_ids(pt.argmax(-1), blank=0)
        if len(tone_seq) == len(syls) and syls:
            for s, (tid, tf) in zip(syls, tone_seq):
                s["tone_probs"] = pt[tf].astype(np.float32).copy()
                s["tone_frame"] = tf
    # assign hard tone string from tone_probs argmax (for compatibility)
    t_units = vocab["tone"]["units"]
    for s in syls:
        ti = int(np.argmax(s["tone_probs"][1:])) + 1
        s["tone"] = t_units[ti - 1]
        s["value"] = s["base"] + s["tone"]
    return raw


def _decode_lm_candidates(lm: ReverseLM, cand_lists: list[list[tuple[str, float]]], beam: int = 8) -> tuple[str, float, float]:
    """Beam lexicon decode with per-position candidate (syllable, acoustic_logweight)."""
    n = len(cand_lists)
    if n == 0:
        return "", 1.0, 0.0
    layers = [[("", None, 0.0)] for _ in range(n + 1)]

    def prune(states):
        best = {}
        for text, last, sc in states:
            if text not in best or sc > best[text][0]:
                best[text] = (sc, last)
        return [(t, v[1], v[0]) for t, v in sorted(best.items(), key=lambda kv: -kv[1][0])[:beam]]

    for pos in range(n):
        frontier = layers[pos] if pos == 0 else prune(layers[pos])
        sid_texts = []
        for syl, lw in cand_lists[pos]:
            sid = lm.syl_to_id.get(syl)
            sid_texts.append((syl, sid, lw))
        for text, last, sc in frontier:
            found = False
            for syl, sid, lw in sid_texts:
                if sid is None:
                    continue
                found = True
                for cp, csc in lm.chars[sid]:
                    ch = chr(cp)
                    add = (lm.bigram(last, cp) if last is not None else 0.0) + csc + lw
                    layers[pos + 1].append((text + ch, cp, sc + add))
                for ph in lm.phrases_for_first(sid):
                    ns = len(ph["sids"])
                    if pos + ns > n:
                        continue
                    # phrase must match one of the candidate toned syllables per position
                    ok = True
                    wsum = lw
                    for k in range(1, ns):
                        m = [lw2 for s2, lw2 in cand_lists[pos + k] if lm.syl_to_id.get(s2) == ph["sids"][k]]
                        if not m:
                            ok = False; break
                        wsum += max(m)
                    if not ok:
                        continue
                    cps = ph["text_cps"]
                    extra = lm.bigram(last, cps[0]) if last is not None else 0.0
                    for a, b in zip(cps, cps[1:]):
                        extra += lm.bigram(a, b) * 0.5
                    layers[pos + ns].append((text + ph["text"], cps[-1], sc + ph["score"] + extra + wsum))
            if not found:
                layers[pos + 1].append((text + "<" + sid_texts[0][0] + ">", None, sc - 3.0))
        layers[pos + 1] = prune(layers[pos + 1])
    text, last, sc = max(layers[n], key=lambda st: st[2])
    cov = sum(1 for cl in cand_lists if any(lm.syl_to_id.get(s) is not None for s, _ in cl)) / n
    return text, float(cov), float(sc)


def decode_logits_soft(logits: dict, vocab: dict, lm: ReverseLM, tone_weight: float = 0.2,
                       use_tone_ctc: bool = False, beam: int = 8) -> dict:
    toks = decode_tokens_soft(logits, vocab, use_tone_ctc=use_tone_ctc)
    cand_lists = []
    for t in toks:
        if t["type"] == "syllable":
            cl = []
            for i, sym in enumerate(vocab["tone"]["units"], start=1):
                syl = t["base"] + sym
                if syl in lm.syl_to_id:
                    lp = float(np.log(max(float(t["tone_probs"][i]), 1e-6)))
                    cl.append((syl, tone_weight * lp))
            if not cl:
                cl = [(t["value"], 0.0)]
            cand_lists.append(cl)
        else:
            cand_lists.append([])
    # convert token stream with English parts: decode contiguous syllable runs via candidates
    parts = []; syl_cands = []; eng_word = ""

    def flush_eng():
        nonlocal eng_word
        if eng_word:
            parts.append(eng_word); eng_word = ""

    def flush_syl():
        nonlocal syl_cands
        if syl_cands:
            txt, cov, sc = _decode_lm_candidates(lm, syl_cands, beam=beam)
            parts.append(txt); syl_cands = []

    for t, cl in zip(toks, cand_lists):
        if t["type"] == "syllable":
            flush_eng(); syl_cands.append(cl)
        else:
            flush_syl()
            ch = t["value"]
            if ch.isalnum() or ch in "'-":
                eng_word += ch
            else:
                flush_eng()
    flush_syl(); flush_eng()
    return {"text": "".join(parts), "tokens": toks}
