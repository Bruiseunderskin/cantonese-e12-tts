#!/usr/bin/env python3
"""Add student factorized `units` to manifests from their human/teacher `text`.

Reads JSONL rows with `path`, `text`, `duration_ms`; converts text via
teacher_pseudolabel.text_to_units (Han->ToJyutping Jyutping, ASCII words->English
graphemes; rows with Arabic digits or unresolvable chars skipped); writes rows with
`units`, `jyutping` and keeps `text`. Output stays outside git.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from teacher_pseudolabel import text_to_units  # noqa: E402
from stt_vocab import load_vocab  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", default="")
    ap.add_argument("--split", default="")
    ap.add_argument("--slice", default="")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    vocab = load_vocab()
    rows = [json.loads(l) for l in Path(args.manifest).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[: args.limit]
    stats = {"rows_in": len(rows), "rows_kept": 0, "hours_kept": 0.0, "syllables": 0,
             "english_units": 0, "english_rows": 0, "skipped": {}}
    outp = Path(args.out); outp.parent.mkdir(parents=True, exist_ok=True)
    tmp = outp.with_suffix(outp.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            text = r.get("text") or r.get("raw_text") or r.get("sentence") or ""
            units, jy, reason = text_to_units(str(text), vocab)
            if reason:
                stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1
                continue
            rec = {"path": r["path"], "sentence_id": r.get("sentence_id", ""),
                   "duration_ms": int(r.get("duration_ms", 0)), "units": units,
                   "jyutping": jy, "text": str(text),
                   "slice": args.slice or r.get("slice", "unspecified")}
            if args.split:
                rec["split"] = args.split
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            stats["rows_kept"] += 1
            stats["hours_kept"] += rec["duration_ms"] / 3600000.0
            stats["syllables"] += len(jy)
            eu = sum(len(u[1]) for u in units if u[0] == "english")
            if eu:
                stats["english_rows"] += 1; stats["english_units"] += eu
    tmp.replace(outp)
    stats["hours_kept"] = round(stats["hours_kept"], 4)
    stats["out"] = str(outp)
    stats["manifest_in"] = args.manifest
    sp = Path(args.summary) if args.summary else outp.with_name(outp.stem + "_summary.json")
    sp.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
