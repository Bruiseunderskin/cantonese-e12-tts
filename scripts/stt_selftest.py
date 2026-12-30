#!/usr/bin/env python3
"""Stage 3 host check suite (no hardware, no dataset): vocab, LM, features,
model export/quant parity, decoder, commands, metrics, partition layout.

Usage: python scripts/stt_selftest.py [--evidence PATH]
Exit 0 only when every check passes. Writes an evidence JSON (default
docs/evidence/stage3-m3-host-selftest.json).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_stt_reverse_lexicon import build_lm  # noqa: E402
from stt_decode import ReverseLM, decode_logits, greedy_tokens, match_local_command  # noqa: E402
from stt_features import StreamingLogMel, log_mel  # noqa: E402
from stt_metrics import english_recall, score_utterance  # noqa: E402
from stt_model import (QuantizedReference, build_torch_model, config_from_vocab, count_params,  # noqa: E402
                       load_model_bin, write_model_bin)
from stt_vocab import build_vocab, encode_units, load_vocab, split_syllable  # noqa: E402

DEFAULT_EVIDENCE = ROOT / "docs/evidence/stage3-m3-host-selftest.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default=str(DEFAULT_EVIDENCE))
    args = ap.parse_args()
    checks = {}

    # 1. Vocab determinism + checked-in artifact sanity.
    vocab = load_vocab()
    rebuilt = build_vocab()
    checks["vocab_hash_stable"] = rebuilt["vocab_sha256"] == vocab["vocab_sha256"]
    checks["vocab_classes"] = {
        "main": vocab["main"]["size"], "toneless": len(vocab["main"]["toneless"]),
        "english": len(vocab["main"]["english"]), "onset": vocab["onset"]["size"],
        "final": vocab["final"]["size"], "tone": vocab["tone"]["size"],
    }
    enc = encode_units([("syllable", "nei5"), ("syllable", "hou2")], vocab)
    checks["vocab_encode_ok"] = enc["main"] == [1 + vocab["main"]["toneless"].index("nei"),
                                               1 + vocab["main"]["toneless"].index("hou")]

    # 2. Reverse lexicon + LM deterministic rebuild matches checked-in blob.
    blob = (ROOT / "release/g2p-dict-v1/dict_v1.bin").read_bytes()
    lm_bytes, lm_stats = build_lm(blob, vocab)
    checked_lm = (ROOT / "release/stt-lm-v0/stt_lm.bin").read_bytes()
    checks["lm_rebuild_matches_checked_in"] = lm_bytes == checked_lm
    checks["lm_bytes"] = lm_stats["bytes"]
    checks["lm_counts"] = {k: lm_stats[k] for k in ("n_syllables", "n_chars", "n_phrases", "n_bigrams")}
    lm = ReverseLM()

    # 3. Feature parity offline vs streaming.
    rng = np.random.default_rng(123)
    wave = rng.standard_normal(int(16000 * 1.3) // 1).astype(np.float32) * 0.1
    offline = log_mel(wave, -6.0, 3.0)
    stream = StreamingLogMel(-6.0, 3.0).push(wave)
    mel_err = float(np.max(np.abs(offline - stream))) if offline.shape == stream.shape else 999.0
    checks["features_parity"] = {"frames": [int(offline.shape[0]), int(stream.shape[0])],
                                 "max_abs_err": mel_err, "ok": mel_err < 1e-4}

    # 4. Model size + deterministic export + quantized reference parity.
    import torch
    cfg = config_from_vocab(vocab)
    torch.manual_seed(123)
    model = build_torch_model(cfg).eval()
    nparams = count_params(model)
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "model_stt.bin"
        exp = write_model_bin(model, cfg, vocab, out, 0.0, 1.0)
        bundle = load_model_bin(out)
        feats = rng.normal(0, 1, (37, 80)).astype(np.float32)
        with torch.no_grad():
            ref_logits = model(torch.from_numpy(feats)[None])
        q_logits = QuantizedReference(bundle).forward(feats)
        parity = {}
        for k in ("main", "onset", "final", "tone"):
            a = ref_logits[k][0].numpy().ravel().astype(np.float64)
            b = q_logits[k].ravel().astype(np.float64)
            cosine = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
            parity[k] = {"cosine": round(cosine, 6), "max_abs": float(np.max(np.abs(a - b)))}
        checks["model"] = {"params": nparams, "export_bytes": exp["bytes"],
                           "fits_2mib": exp["bytes"] <= 0x200000,
                           "partition_margin": 0x200000 - exp["bytes"],
                           "weights_bytes": exp["weights_bytes"], "scales_bytes": exp["scales_bytes"],
                           "ln_bytes": exp["ln_bytes"],
                           "quant_parity": parity,
                           "quant_parity_ok": all(v["cosine"] > 0.999 for v in parity.values())}

    # 5. Decoder: fixed logits -> 你好; English passthrough; local commands.
    test_syll = ["nei5", "hou2"]
    T = 4
    main_logits = np.full((T, vocab["main"]["size"]), -10.0, dtype=np.float32)
    tone_logits = np.full((T, vocab["tone"]["size"]), -10.0, dtype=np.float32)
    onset_logits = np.full((T, vocab["onset"]["size"]), -10.0, dtype=np.float32)
    final_logits = np.full((T, vocab["final"]["size"]), -10.0, dtype=np.float32)
    for t, syl in enumerate(test_syll):
        base, tone = syl[:-1], syl[-1]
        main_logits[t, 1 + vocab["main"]["toneless"].index(base)] = 10.0
        tone_logits[t, 1 + vocab["tone"]["units"].index(tone)] = 10.0
        o, f, _ = split_syllable(syl, set(vocab["onsets"]), set(vocab["finals"]), set(vocab["tones"]))
        onset_logits[t, 1 + vocab["onset"]["units"].index(o)] = 10.0
        final_logits[t, 1 + vocab["final"]["units"].index(f)] = 10.0
    main_logits[2, 0] = 10.0; tone_logits[2, 0] = 10.0; onset_logits[2, 0] = 10.0; final_logits[2, 0] = 10.0
    main_logits[3, 0] = 10.0
    dec = decode_logits({"main": main_logits, "onset": onset_logits, "final": final_logits, "tone": tone_logits}, vocab, lm)
    checks["decode_fixed"] = {"text": dec["text"], "ok": dec["text"] == "你好",
                              "confidence": round(dec["confidence"], 4)}
    # English grapheme CTC path: o k -> ok
    main2 = np.full((4, vocab["main"]["size"]), -10.0, dtype=np.float32)
    for i, ch in enumerate("ok"):
        main2[1 + i, vocab["main"]["english_offset"] + vocab["main"]["english"].index(ch)] = 10.0
    for i in (0, 3):
        main2[i, 0] = 10.0
    other = {k: np.full((4, vocab[k]["size"]), -10.0, dtype=np.float32) for k in ("onset", "final", "tone")}
    for k in other:
        other[k][:, 0] = 10.0
    dec2 = decode_logits({"main": main2, **other}, vocab, lm)
    checks["decode_english"] = {"text": dec2["text"], "ok": dec2["text"] == "ok"}
    amb_syls = ["nei5", "hou2", "gam1", "jat6", "tin1", "hei3", "hou2", "hou2",
                "ngo5", "dei6", "heoi3", "jam2", "caa4"]
    from stt_decode import decode_lm_syllables
    amb_text, amb_cov, amb_score = decode_lm_syllables(lm, amb_syls, beam=8)
    checks["decode_ambiguous"] = {"text": amb_text, "coverage": round(amb_cov, 4),
                                  "score": round(amb_score, 6),
                                  "ok": amb_text == "你好今日天氣好好我地去飲茶" and amb_cov == 1.0}
    checks["local_commands"] = {
        "stop_zh": match_local_command("停止") == "stop",
        "stop_en": match_local_command("stop now") == "stop",
        "vol_up": match_local_command("大聲啲") == "volume_up",
        "vol_down": match_local_command("細聲啲") == "volume_down",
        "replay": match_local_command("再講一次") == "replay",
        "none": match_local_command("今日天氣好好") is None,
    }

    # 6. Metrics harness.
    sc = score_utterance("今日天氣好好", "今日天氣好", ["gam1", "jat6", "tin1", "hei3", "hou2", "hou2"],
                         ["gam1", "jat6", "tin1", "hei3", "hou2"])
    checks["metrics"] = {"cer": round(sc.cer, 4), "ser": round(sc.ser, 4), "ter": round(sc.ter, 4),
                         "english_recall": english_recall("我用 Python 寫 code", "我用 Python 寫"),
                         "ok": abs(sc.cer - 1 / 6) < 1e-9}

    # 7. Partition arithmetic.
    parts = {}
    for raw in (ROOT / "firmware/partitions.csv").read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw and not raw.startswith("#"):
            c = [x.strip() for x in raw.split(",")]
            parts[c[0]] = (int(c[3], 0), int(c[4], 0))
    end = max(o + s for o, s in parts.values())
    checks["partition"] = {
        "total_end": end, "exact_16mib": end == 16 * 1024 * 1024,
        "stt": parts["stt"], "stt_lm": parts["stt_lm"], "spare": parts["spare"],
        "stt_2mib": parts["stt"][1] == 0x200000, "lm_fits": lm_stats["bytes"] <= parts["stt_lm"][1],
    }

    bool_checks = {
        "vocab_hash_stable": checks["vocab_hash_stable"],
        "vocab_encode_ok": checks["vocab_encode_ok"],
        "lm_rebuild_matches_checked_in": checks["lm_rebuild_matches_checked_in"],
        "features_parity_ok": checks["features_parity"]["ok"],
        "model_export_ok": checks["model"]["fits_2mib"] and checks["model"]["quant_parity_ok"]
                            and checks["model"]["params"] == 1775360,
        "decode_fixed_ok": checks["decode_fixed"]["ok"],
        "decode_english_ok": checks["decode_english"]["ok"],
        "decode_ambiguous_ok": checks["decode_ambiguous"]["ok"],
        "local_commands_ok": all(checks["local_commands"].values()),
        "metrics_ok": checks["metrics"]["ok"],
        "partition_ok": checks["partition"]["exact_16mib"] and checks["partition"]["stt_2mib"]
                        and checks["partition"]["lm_fits"],
    }
    all_ok = all(bool_checks.values())
    payload = {
        "schema": "stage3-m3-host-selftest/1",
        "date": datetime.date.today().isoformat(),
        "python": sys.version.split()[0],
        "torch": __import__("torch").__version__,
        "cuda_available": bool(__import__("torch").cuda.is_available()),
        "status": "pass" if all_ok else "fail",
        "bool_checks": bool_checks,
        "checks": checks,
        "note": "Host checks only. M0 gate (gold set/heap/kernel/licence) remains FAIL/BLOCKED; not an M3/M5 gate pass.",
    }
    ev = Path(args.evidence)
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "bool_checks": bool_checks}, indent=2))
    if not all_ok:
        raise SystemExit(1)
    print("stt_selftest_ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
