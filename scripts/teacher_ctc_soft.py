#!/usr/bin/env python3
"""Frame-level distillation targets from a CTC teacher mapped to the student vocab.

Teacher: ctl/wav2vec2-large-xlsr-cantonese (Apache-2.0, Wav2Vec2ForCTC, Han-char vocab;
reported CV CER 15.36%, measured SER 23.8% on 5 FLEURS dev clips). For each clip we
compute teacher posteriors at 50 fps, map character probabilities to the student's
683-class main vocabulary through a ToJyutping char-reading matrix, resample linearly to
the student's 25 fps frame count, and store float16 [T_student, 683] arrays outside git.
The manifest gains a `soft` path per row for scripts/stt_distill_train.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_vocab import load_vocab  # noqa: E402

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
DIGIT_JYUT = {"0": "ling4", "1": "jat1", "2": "ji6", "3": "saam1", "4": "sei3",
              "5": "ng5", "6": "luk6", "7": "cat1", "8": "baat3", "9": "gau2"}


def build_mapping(tokenizer, vocab: dict, vocab_size: int) -> np.ndarray:
    import ToJyutping
    main = vocab["main"]
    toneless_idx = {s: i for i, s in enumerate(main["toneless"])}
    english_idx = {s: i for i, s in enumerate(main["english"])}
    eng_off = main["english_offset"]
    V = int(vocab_size)
    M = np.zeros((V, main["size"]), dtype=np.float32)
    pad = tokenizer.pad_token_id
    special = {"<pad>", "<s>", "</s>", "[PAD]", "[UNK]", "<unk>", "[S]", "[/S]"}
    for i in range(V):
        tok = tokenizer.convert_ids_to_tokens(i)
        if i == pad or tok in special:
            M[i, 0] = 1.0; continue
        if len(tok) != 1:
            M[i, 0] = 1.0; continue
        ch = tok
        if CJK.fullmatch(ch):
            readings = [j for c, j in ToJyutping.get_jyutping_list(ch) if j]
            bases = []
            for j in readings:
                base = j[:-1]
                if base in toneless_idx and base not in bases:
                    bases.append(base)
            if bases:
                for base in bases:
                    M[i, 1 + toneless_idx[base]] = 1.0 / len(bases)
            else:
                M[i, 0] = 1.0
        elif ch.isalpha():
            c = ch.lower()
            if c in english_idx:
                M[i, eng_off + english_idx[c]] = 1.0
            else:
                M[i, 0] = 1.0
        elif ch.isdigit():
            j = DIGIT_JYUT.get(ch)
            base = j[:-1] if j else None
            if base in toneless_idx:
                M[i, 1 + toneless_idx[base]] = 1.0
            else:
                M[i, 0] = 1.0
        else:
            M[i, 0] = 1.0
    s = M.sum(axis=1, keepdims=True)
    M /= np.maximum(s, 1e-9)
    return M


def student_frames(n_samples: int) -> int:
    if n_samples < 400:
        return 0
    t_in = 1 + (n_samples - 400) // 160
    return ((t_in + 1) // 2 + 1) // 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="ctl/wav2vec2-large-xlsr-cantonese")
    ap.add_argument("--manifest", default="D:/stt-data/fleurs-yue/prepared/distill_train.jsonl")
    ap.add_argument("--out-manifest", default="D:/stt-data/fleurs-yue/prepared/distill_train_soft.jsonl")
    ap.add_argument("--soft-dir", default="D:/stt-data/fleurs-yue/soft_ctl")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=8)
    args = ap.parse_args()
    import torch
    from transformers import AutoModelForCTC, Wav2Vec2CTCTokenizer, Wav2Vec2FeatureExtractor
    device = "cuda" if torch.cuda.is_available() else "cpu"
    vocab = load_vocab()
    rows = [json.loads(l) for l in Path(args.manifest).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[: args.limit]
    soft_dir = Path(args.soft_dir); soft_dir.mkdir(parents=True, exist_ok=True)
    fe = Wav2Vec2FeatureExtractor.from_pretrained(args.model)
    tok = Wav2Vec2CTCTokenizer.from_pretrained(args.model)
    model = AutoModelForCTC.from_pretrained(args.model).to(device).eval()
    M = torch.from_numpy(build_mapping(tok, vocab, model.config.vocab_size)).to(device)
    out_rows, kept, skipped = [], 0, 0
    t0 = time.time()
    with torch.no_grad():
        for idx, r in enumerate(rows):
            try:
                w, sr = sf.read(r["path"], dtype="float32")
            except Exception:
                skipped += 1; continue
            if w.ndim > 1:
                w = w.mean(axis=1)
            if sr != 16000 or w.size < 400:
                skipped += 1; continue
            T_s = student_frames(len(w))
            if T_s <= 0:
                skipped += 1; continue
            inp = fe([w], sampling_rate=16000, return_tensors="pt").input_values.to(device)
            logits = model(inp).logits[0]  # [Tt, V] exact active frames (no padding)
            probs = torch.softmax(logits.float(), dim=-1)
            p_s = probs @ M  # [Tt, C]
            p_s = p_s / p_s.sum(dim=-1, keepdim=True).clamp_min(1e-9)
            p_t = p_s.T.unsqueeze(0)  # [1, C, Tt]
            p_s = torch.nn.functional.interpolate(p_t, size=T_s, mode="linear", align_corners=False)[0].T
            p_s = p_s / p_s.sum(dim=-1, keepdim=True).clamp_min(1e-9)
            arr = p_s.to(torch.float16).cpu().numpy()
            sid = r.get("sentence_id") or f"row{idx}"
            fp = soft_dir / f"{sid}.npy"
            np.save(fp, arr)
            rr = dict(r); rr["soft"] = str(fp.resolve())
            out_rows.append(rr); kept += 1
            if idx % 100 == 0:
                print(f"progress {idx}/{len(rows)} kept={kept} t={time.time()-t0:.0f}s", flush=True)
    outp = Path(args.out_manifest)
    with outp.open("w", encoding="utf-8") as f:
        for rr in out_rows:
            f.write(json.dumps(rr, ensure_ascii=False) + "\n")
    summary = {"schema": "stt-teacher-ctc-soft/1", "teacher_model": args.model, "licence": "Apache-2.0",
               "rows_in": len(rows), "rows_kept": kept, "rows_skipped": skipped,
               "soft_dir": str(soft_dir), "out_manifest": str(outp),
               "wall_seconds": round(time.time()-t0, 2),
               "student_vocab_sha256": vocab["vocab_sha256"],
               "note": "Teacher char/letter/digit posteriors mapped to 683-class main vocab with ToJyutping; resampled to 25 fps; blank class 0 absorbs unmapped tokens."}
    outp.with_name(outp.stem + "_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
