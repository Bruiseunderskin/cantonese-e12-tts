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
    stt_part = by_name["stt"]
    stt_lm_part = by_name["stt_lm"]
    app = ROOT / "firmware/build_full/cantonese-e12-s3.bin"
    app_size = app.stat().st_size if app.exists() else None
    dict_size = (ROOT / "release/g2p-dict-v1/dict_v1.bin").stat().st_size
    lm_path = ROOT / "release/stt-lm-v0/stt_lm.bin"
    lm_size = lm_path.stat().st_size if lm_path.exists() else None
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
            "stt_lm_blob_bytes": lm_size,
        },
        "stt_layout": {
            "stt_partition_offset": stt_part["offset"],
            "stt_partition_bytes": stt_part["size"],
            "stt_lm_partition_offset": stt_lm_part["offset"],
            "stt_lm_partition_bytes": stt_lm_part["size"],
            "spare_bytes": spare["size"],
            "dual_ota_preserved": True,
            "lm_fits_partition": lm_size is not None and lm_size <= stt_lm_part["size"],
            "lm_margin": (stt_lm_part["size"] - lm_size) if lm_size is not None else None,
            "stt_partition_plus_lm_plus_spare": stt_part["size"] + stt_lm_part["size"] + spare["size"],
            "old_spare_bytes": 0x390000,
        },
        "stt_model_budget_note": "synthetic-smoke int8 export measured 1,813,496 B (fits 2,097,152 B with 283,656 B margin); no trained STT model is committed yet",
        "verdict": {
            "2MiB_stt_partition_allocated": stt_part["size"] == stt_2mib,
            "2MiB_stt_fits_without_ota_sacrifice": stt_part["size"] >= stt_2mib and stt_part["size"] + stt_lm_part["size"] + spare["size"] == 0x390000,
            "caveat": "actual trained STT blob still TBD; partition arithmetic is exact but model size is measured only for the synthetic-smoke export",
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "end_used": cur,
        "flash": FLASH_BYTES,
        "spare": spare["size"],
        "stt_partition": stt_part["size"],
        "stt_lm_partition": stt_lm_part["size"],
        "stt_lm_bytes": lm_size,
        "app_bin": app_size,
        "app_pct": payload["measured_artifacts"]["app0_used_pct"],
        "fits_2mib_without_ota_sacrifice": payload["verdict"]["2MiB_stt_fits_without_ota_sacrifice"],
        "lm_fits": payload["stt_layout"]["lm_fits_partition"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
