#!/usr/bin/env python3
"""Build the `stt` and `stt_lm` data-partition images for flashing.

Validates both blobs, checks exact partition fit from firmware/partitions.csv,
pads to 4 KiB, writes images + flash commands. No device write is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stt_decode import ReverseLM  # noqa: E402
from stt_model import load_model_bin  # noqa: E402

DEFAULT_MODEL = ROOT / "release/stt-v0/model_stt.bin"
DEFAULT_LM = ROOT / "release/stt-lm-v0/stt_lm.bin"


def partitions() -> dict:
    out = {}
    for raw in (ROOT / "firmware/partitions.csv").read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        cols = [c.strip() for c in raw.split(",")]
        out[cols[0]] = {"offset": int(cols[3], 0), "size": int(cols[4], 0)}
    return out


def align4k(n: int) -> int:
    return (n + 4095) & ~4095


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--lm", default=str(DEFAULT_LM))
    ap.add_argument("--out-dir", default=str(ROOT / "release/stt-v0/partitions"))
    ap.add_argument("--manifest", default="")
    args = ap.parse_args()
    model_path, lm_path = Path(args.model), Path(args.lm)
    if not model_path.exists():
        raise SystemExit(f"missing STT model blob: {model_path} (train + scripts/stt_export.py first)")
    if not lm_path.exists():
        raise SystemExit(f"missing STT LM blob: {lm_path} (run scripts/build_stt_reverse_lexicon.py)")
    parts = partitions()
    model_blob = model_path.read_bytes()
    load_model_bin(model_path)  # validates magic/version/size/sha256
    ReverseLM(lm_path)          # validates LM header/sections
    lm_blob = lm_path.read_bytes()
    stt_part, lm_part = parts["stt"], parts["stt_lm"]
    if len(model_blob) > stt_part["size"]:
        raise SystemExit(f"model {len(model_blob)} > stt partition {stt_part['size']}")
    if len(lm_blob) > lm_part["size"]:
        raise SystemExit(f"lm {len(lm_blob)} > stt_lm partition {lm_part['size']}")
    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    m_img = out_dir / "stt_partition.bin"
    l_img = out_dir / "stt_lm_partition.bin"
    mp = model_blob + b"\xff" * (align4k(len(model_blob)) - len(model_blob))
    lp = lm_blob + b"\xff" * (align4k(len(lm_blob)) - len(lm_blob))
    m_img.write_bytes(mp); l_img.write_bytes(lp)
    flash = (
        "esptool.py --chip esp32s3 write_flash "
        f"0x{stt_part['offset']:X} {m_img.as_posix()} "
        f"0x{lm_part['offset']:X} {l_img.as_posix()}\n"
    )
    (out_dir / "flash_commands.txt").write_text(flash, encoding="utf-8")
    result = {
        "schema": "cantonese-stt-partition-build/1",
        "model_src": str(model_path), "model_bytes": len(model_blob),
        "model_sha256": hashlib.sha256(model_blob).hexdigest(),
        "model_image": str(m_img), "model_image_bytes": len(mp),
        "stt_partition": stt_part, "model_margin": stt_part["size"] - len(model_blob),
        "lm_src": str(lm_path), "lm_bytes": len(lm_blob),
        "lm_sha256": hashlib.sha256(lm_blob).hexdigest(),
        "lm_image": str(l_img), "lm_image_bytes": len(lp),
        "stt_lm_partition": lm_part, "lm_margin": lm_part["size"] - len(lm_blob),
        "flash_command": flash.strip(),
        "device_flash_performed": False,
    }
    manifest = Path(args.manifest) if args.manifest else out_dir / "manifest.json"
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
