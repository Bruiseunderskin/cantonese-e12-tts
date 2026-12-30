#!/usr/bin/env python3
"""Stage 3 M0: run the 10 h CV manifest through the live ESP32-S3 G2P API.

This measures on-device G2P coverage/tokens/unknowns and wall-clock HTTP
latency for all 9,566 train10h sentences. It does not train or play audio.
"""
from __future__ import annotations

import csv
import json
import statistics
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path.home() / "data/cantonese-stt/manifests/train10h-v1.tsv"
OUT = ROOT / "docs/evidence/stage3-m0-device-g2p-cv10h-2026-12-30.json"
URL = "http://192.168.128.120/api/g2p"


def main() -> int:
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8"), delimiter="\t"))
    lat = []
    errors = []
    totals = Counter()
    unknown = Counter()
    unknown_rows = 0
    started = time.time()
    for i, r in enumerate(rows):
        data = r["sentence"].encode("utf-8")
        req = urllib.request.Request(URL, data=data, method="POST",
                                     headers={"Content-Type": "text/plain; charset=utf-8"})
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = resp.read().decode("utf-8")
            dt = time.perf_counter() - t0
            j = json.loads(body)
        except Exception as exc:  # report without aborting the whole run
            errors.append({"index": i, "path": r["path"], "error": str(exc)[:120]})
            continue
        lat.append(dt)
        totals["requests_ok"] += 1
        totals["chars"] += int(j.get("chars", 0))
        totals["tokens"] += int(j.get("tokens", 0))
        u = j.get("unknown", [])
        if u:
            unknown_rows += 1
            for cp in u:
                unknown[cp] += 1
    elapsed = time.time() - started
    lat_sorted = sorted(lat)
    def pct(p):
        if not lat_sorted:
            return None
        idx = min(len(lat_sorted) - 1, int(round((len(lat_sorted) - 1) * p)))
        return lat_sorted[idx]
    payload = {
        "schema": "stt-m0-device-g2p-cv10h/1",
        "date": "2026-12-30",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "device_url": URL,
        "manifest": str(MANIFEST),
        "manifest_rows": len(rows),
        "requests_ok": totals["requests_ok"],
        "errors": len(errors),
        "error_samples": errors[:10],
        "wall_s": round(elapsed, 3),
        "request_latency_ms": {
            "min": round(min(lat) * 1000, 2) if lat else None,
            "median": round(statistics.median(lat) * 1000, 2) if lat else None,
            "p95": round(pct(0.95) * 1000, 2) if lat else None,
            "max": round(max(lat) * 1000, 2) if lat else None,
            "mean": round(statistics.mean(lat) * 1000, 2) if lat else None,
        },
        "device_chars": totals["chars"],
        "device_tokens": totals["tokens"],
        "device_rows_with_unknown": unknown_rows,
        "device_unknown_char_total": sum(unknown.values()),
        "top_unknown_codepoints": unknown.most_common(20),
        "notes": [
            "Latency is host->ESP32 HTTP wall-clock including network and JSON; not pure G2P CPU time.",
            "Device labels use the checked-in 8,000-char/7,000-phrase dict; ToJyutping host coverage was audited separately.",
            "No audio was sent, recorded, or stored."
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "manifest_rows", "requests_ok", "errors", "wall_s", "request_latency_ms",
        "device_chars", "device_tokens", "device_rows_with_unknown", "device_unknown_char_total"
    )}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
