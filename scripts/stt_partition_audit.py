#!/usr/bin/env python3
"""Stage 3 M0 kill test 2: line-by-line 16 MiB flash arithmetic."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLASH_BYTES = 16 * 1024 * 1024
PART = ROOT / "firmware/partitions.csv"
OUT = ROOT / "docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json"


def main() -> int:
    rows = []
    with PART.open(encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            cols = [c.strip() for c in raw.split(",")]
            name, typ, subtype, off, size = cols[:5]
            rows.append({
                "name": name, "type": typ, "subtype": subtype,
                "offset": int(off, 0), "size": int(size, 0),
                "end": int(off, 0) + int(size, 0),
            })
    rows.sort(key=lambda r: r["offset"])
    gaps = []
    cur = 0
    for r in rows:
        if r["offset"] > cur:
            gaps.append({"start": cur, "end": r["offset"], "bytes": r["offset"] - cur})
        elif r["offset"] < cur:
            raise SystemExit(f"overlap at {r['name']}: {r['offset']:#x} < {cur:#x}")
        cur = r["end"]
    if cur < FLASH_BYTES:
        gaps.append({"start": cur, "end": FLASH_BYTES, "bytes": FLASH_BYTES - cur})
    if cur > FLASH_BYTES:
        raise SystemExit(f"partitions exceed flash: {cur} > {FLASH_BYTES}")
    by_name = {r["name"]: r for r in rows}
    spare = by_name["spare"]
    app = ROOT / "firmware/build_full/cantonese-e12-s3.bin"
    app_size = app.stat().st_size if app.exists() else None
    dict_size = (ROOT / "release/g2p-dict-v1/dict_v1.bin").stat().st_size
    stt_2m = 2_000_000
    stt_2mib = 2 * 1024 * 1024
    payload = {
        "schema": "stt-m0-partition-arithmetic/1",
        "date": "2026-12-30",
        "flash_bytes": FLASH_BYTES,
        "flash_mib": 16,
        "partition_csv": str(PART.relative_to(ROOT)),
        "partitions": rows,
        "gaps": gaps,
        "measured_artifacts": {
            "app_bin_bytes": app_size,
            "app0_slot_bytes": by_name["app0"]["size"],
            "app0_used_pct": round(100 * app_size / by_name["app0"]["size"], 2) if app_size else None,
            "tts_model_blob_bytes": 359008,
            "dict_bytes": dict_size,
        },
        "stt_options_estimated": {
            "2M_decimal_bytes": stt_2m,
            "2MiB_partition_bytes": stt_2mib,
            "put_2MiB_in_spare_remaining": spare["size"] - stt_2mib,
            "put_2M_decimal_in_spare_remaining": spare["size"] - stt_2m,
            "sacrifice_app1_adds": by_name["app1"]["size"],
            "spare_plus_app1": spare["size"] + by_name["app1"]["size"],
        },
        "verdict": {
            "2MiB_stt_fits_spare_without_ota_sacrifice": spare["size"] >= stt_2mib,
            "caveat": "actual STT blob includes header/scales/embeddings/aux heads; measure before freezing",
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "end_used": cur,
        "flash": FLASH_BYTES,
        "spare": spare["size"],
        "app_bin": app_size,
        "app_pct": payload["measured_artifacts"]["app0_used_pct"],
        "fits_2mib_in_spare": payload["verdict"]["2MiB_stt_fits_spare_without_ota_sacrifice"],
        "remaining": spare["size"] - stt_2mib,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
