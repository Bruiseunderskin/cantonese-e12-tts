#!/usr/bin/env python3
"""C host runtime vs Python reference parity on a real model blob + wave.

Runs the compiled C host selftest (which writes mel/logits/tokens/text), then
compares with Python log_mel + QuantizedReference + soft-tone/tone-CTC decoder.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_decode import ReverseLM, decode_logits_soft  # noqa: E402
from stt_features import log_mel  # noqa: E402
from stt_model import QuantizedReference, load_model_bin  # noqa: E402
from stt_vocab import load_vocab  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host-exe", required=True)
    ap.add_argument("--wave-f32", required=True)
    ap.add_argument("--model-bin", required=True)
    ap.add_argument("--lm", default=str(ROOT / "release/stt-lm-v0/stt_lm.bin"))
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--tone-ctc", action="store_true")
    ap.add_argument("--tone-weight", type=float, default=0.25)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    env = dict(os.environ)
    env["PATH"] = r"C:\msys64\ucrt64\bin;C:\Windows\System32;C:\Windows"
    t0 = time.time()
    r = subprocess.run([args.host_exe, args.wave_f32, args.model_bin, args.lm, args.prefix],
                       capture_output=True, text=True, env=env, timeout=300)
    print(r.stdout[-2000:]); print(r.stderr[-1000:])
    if r.returncode != 0:
        raise SystemExit(f"host exe rc={r.returncode}")
    wave = np.frombuffer(Path(args.wave_f32).read_bytes(), dtype=np.float32)
    bundle = load_model_bin(Path(args.model_bin))
    h = bundle["header"]
    mean = struct.unpack("<f", struct.pack("<I", h["input_mean_bits"]))[0]
    std = struct.unpack("<f", struct.pack("<I", h["input_std_bits"]))[0]
    py_mel = log_mel(wave, mean, std)
    ref = QuantizedReference(bundle)
    py_logits = ref.forward(py_mel)
    c_mel = np.frombuffer(Path(args.prefix + "_mel.bin").read_bytes(), dtype=np.float32).reshape(-1, 80)
    c_logits = np.frombuffer(Path(args.prefix + "_logits.bin").read_bytes(), dtype=np.float32)
    nfr = int(c_logits.size // (683 + 21 + 55 + 7))
    c_logits = c_logits.reshape(nfr, -1)
    n = min(nfr, py_mel.shape[0])
    mel_diff = np.abs(c_mel[:n] - py_mel[:n]) if c_mel.shape[0] >= n else np.array([99.0], dtype=np.float32)
    parity = {}
    off = 0
    for name, size in [("main", 683), ("onset", 21), ("final", 55), ("tone", 7)]:
        c = c_logits[:n, off:off + size]; py = py_logits[name][:n]; off += size
        cos = float((c.ravel() @ py.ravel()) / (np.linalg.norm(c) * np.linalg.norm(py) + 1e-12))
        parity[name] = {"cosine": round(cos, 6), "max_abs": float(np.max(np.abs(c - py)))}
    vocab = load_vocab(); lm = ReverseLM(Path(args.lm))
    py = decode_logits_soft({k: py_logits[k] for k in ("main", "onset", "final", "tone")}, vocab, lm,
                            tone_weight=args.tone_weight, use_tone_ctc=args.tone_ctc)
    # Python tokens from soft decode
    from stt_decode import decode_tokens_soft
    py_toks = decode_tokens_soft({k: py_logits[k] for k in ("main", "onset", "final", "tone")}, vocab,
                                 use_tone_ctc=args.tone_ctc)
    c_tokens = []
    for line in Path(args.prefix + "_tokens.txt").read_text().splitlines():
        p = line.split()
        if len(p) >= 2:
            c_tokens.append((p[0], p[1]))
    py_tokens = [("S" if t["type"] == "syllable" else "E", t.get("value", t.get("base", "") + t.get("tone", ""))) for t in py_toks]
    c_text = Path(args.prefix + "_text.txt").read_text().strip()
    ok = (float(mel_diff.max()) < 1e-3 and all(v["cosine"] > 0.9999 for v in parity.values())
          and c_tokens == py_tokens and c_text == py["text"])
    payload = {"schema": "stage3-m4-c-host-parity-v2/1", "model_bin": args.model_bin,
               "model_bytes": int(h["total_size"]), "wave_f32": args.wave_f32,
               "tone_ctc": args.tone_ctc, "tone_weight": args.tone_weight,
               "mel_frames": [int(c_mel.shape[0]), int(py_mel.shape[0])],
               "mel_max_abs": float(mel_diff.max()),
               "logits_frames": [nfr, int(py_logits["main"].shape[0])],
               "logits_parity": parity,
               "tokens_c": len(c_tokens), "tokens_py": len(py_tokens),
               "tokens_match": c_tokens == py_tokens,
               "c_text": c_text, "py_text": py["text"], "text_match": c_text == py["text"],
               "host_stdout_tail": r.stdout.splitlines()[-12:],
               "wall_seconds": round(time.time() - t0, 2),
               "status": "pass" if ok else "fail"}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("status", "mel_max_abs", "logits_parity", "tokens_match", "text_match", "c_text", "py_text")}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
