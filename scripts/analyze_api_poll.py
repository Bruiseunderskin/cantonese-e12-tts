#!/usr/bin/env python3
"""Summarise HTTP GET /status poll logs produced by capture_idf_monitor.py."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

LINE_RE = re.compile(r"^\s*([0-9.]+)s ok=(\d) ms=([0-9.]+) (.*)$")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    summary = {}
    for path in args.logs:
        ok_ms: list[float] = []
        fails: list[dict] = []
        first_t = last_t = None
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = LINE_RE.match(line)
            if not m:
                continue
            t, ok, ms, detail = float(m.group(1)), int(m.group(2)), float(m.group(3)), m.group(4)
            first_t = t if first_t is None else first_t
            last_t = t
            if ok:
                ok_ms.append(ms)
            else:
                fails.append({"t": t, "ms": ms, "detail": detail[:120]})
        ok_ms.sort()

        def pct(p: float) -> float | None:
            if not ok_ms:
                return None
            idx = min(len(ok_ms) - 1, max(0, int(round((len(ok_ms) - 1) * p))))
            return round(ok_ms[idx], 1)

        total = len(ok_ms) + len(fails)
        summary[str(path)] = {
            "total": total,
            "ok": len(ok_ms),
            "fail": len(fails),
            "loss_pct": round(100.0 * len(fails) / total, 2) if total else None,
            "first_s": first_t,
            "last_s": last_t,
            "ms_median": pct(0.5),
            "ms_p95": pct(0.95),
            "ms_min": round(ok_ms[0], 1) if ok_ms else None,
            "ms_max": round(ok_ms[-1], 1) if ok_ms else None,
            "fails": fails[:20],
        }
        s = summary[str(path)]
        print(
            f"{path.name}: total={s['total']} ok={s['ok']} fail={s['fail']} "
            f"loss={s['loss_pct']}% median={s['ms_median']}ms p95={s['ms_p95']}ms "
            f"min={s['ms_min']}ms max={s['ms_max']}ms"
        )
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
