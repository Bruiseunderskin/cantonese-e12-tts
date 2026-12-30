#!/usr/bin/env python3
"""Build the Stage 2 `model` data-partition image from the release blobs.

Layout: model_format.h header (128 B) + front_q8.bin + padding + model_q8.bin,
padded to a 4 KiB boundary. The header pins format/model/token versions and
both blob SHA-256 digests.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release" / "cantonese-e12-weighted5k-int8"
OUT_DEFAULT = ROOT / "firmware" / "vendor" / "sanotts" / "model_partition.bin"

MAGIC = 0x31444F4D  # "MOD1" little-endian
HEADER_BYTES = 128
FORMAT_VERSION = 1
MODEL_VERSION = 1
TOKEN_VERSION = 1
SAMPLE_RATE = 24000
HOP = 256
VOCAB = 131
PARAMETERS = 299472


def align16(value: int) -> int:
    return (value + 15) & ~15


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = parser.parse_args()

    front = (RELEASE / "front_q8.bin").read_bytes()
    decoder = (RELEASE / "model_q8.bin").read_bytes()
    front_sha = hashlib.sha256(front).digest()
    dec_sha = hashlib.sha256(decoder).digest()
    front_offset = HEADER_BYTES
    dec_offset = align16(front_offset + len(front))
    header = struct.pack(
        "<13I",
        MAGIC,
        FORMAT_VERSION,
        MODEL_VERSION,
        TOKEN_VERSION,
        SAMPLE_RATE,
        HOP,
        VOCAB,
        PARAMETERS,
        front_offset,
        len(front),
        dec_offset,
        len(decoder),
        HEADER_BYTES,
    ) + front_sha + dec_sha + b"\x00" * 12
    if len(header) != HEADER_BYTES:
        raise RuntimeError(f"header is {len(header)} bytes, expected {HEADER_BYTES}")
    body = bytearray(dec_offset + len(decoder))
    body[:HEADER_BYTES] = header
    body[front_offset : front_offset + len(front)] = front
    body[dec_offset : dec_offset + len(decoder)] = decoder
    padded = (len(body) + 4095) & ~4095
    body.extend(b"\xff" * (padded - len(body)))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(body)
    print(
        f"wrote {args.out} ({len(body)} B): front={len(front)} @ {front_offset}, "
        f"dec={len(decoder)} @ {dec_offset}, sha256 front={front_sha.hex()[:16]}... "
        f"dec={dec_sha.hex()[:16]}..."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
