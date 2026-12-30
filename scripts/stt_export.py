#!/usr/bin/env python3
"""Export a trained Stage 3 STT checkpoint to the int8 device blob (stt_format.h).

Usage:
  python scripts/stt_export.py --checkpoint runs/stt/checkpoint.pt \
      --out release/stt-v0/model_stt.bin --manifest release/stt-v0/manifest.json

The model blob is NOT trained by this script; it validates config/vocab hashes,
quantizes per output channel, writes the header/hashes and reports the exact
byte budget against the 2 MiB `stt` partition.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_model import STTConfig, build_torch_model, write_model_bin, load_model_bin  # noqa: E402
from stt_vocab import load_vocab  # noqa: E402

PART_BYTES = 0x200000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--out", default=str(ROOT / "release/stt-v0/model_stt.bin"))
    ap.add_argument("--manifest", default="")
    ap.add_argument("--device", default="cpu")
    args = ap.parse_args()
    import torch
    vocab = load_vocab()
    ck = torch.load(args.checkpoint, map_location=args.device, weights_only=True)
    if ck.get("vocab_sha256") and ck["vocab_sha256"] != vocab["vocab_sha256"]:
        raise SystemExit(f"checkpoint vocab {ck['vocab_sha256']} != current vocab {vocab['vocab_sha256']}")
    cfg = STTConfig(**{k: v for k, v in ck["config"].items() if k in STTConfig.__dataclass_fields__})
    model = build_torch_model(cfg)
    model.load_state_dict(ck["state_dict"])
    model.eval()
    out = Path(args.out)
    summary = write_model_bin(model, cfg, vocab, out, float(ck.get("input_mean", 0.0)),
                              float(ck.get("input_std", 1.0)))
    blob = out.read_bytes()
    total = len(blob)
    # Reload validation (header, total size, payload sha256).
    loaded = load_model_bin(out)
    h = loaded["header"]
    result = {
        "schema": "cantonese-stt-model-export/1",
        "checkpoint": args.checkpoint,
        "checkpoint_step": int(ck.get("step", 0)),
        "checkpoint_epoch": int(ck.get("epoch", 0)),
        "checkpoint_dataset": ck.get("dataset", ""),
        "out": str(out),
        "bytes": total,
        "partition_bytes": PART_BYTES,
        "fits_partition": total <= PART_BYTES,
        "partition_margin": PART_BYTES - total,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "weights_sha256": h["weights_sha256"],
        "vocab_sha256": h["vocab_sha256"],
        "params": h["total_params"],
        "weights_bytes": h["weights_bytes"],
        "scales_bytes": h["scales_bytes"],
        "ln_bytes": h["ln_bytes"],
        "input_mean": float(ck.get("input_mean", 0.0)),
        "input_std": float(ck.get("input_std", 1.0)),
    }
    if args.manifest:
        mp = Path(args.manifest); mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["fits_partition"]:
        raise SystemExit(f"model {total} B exceeds stt partition {PART_BYTES} B; shrink model or use superseding ADR")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
