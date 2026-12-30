#!/usr/bin/env python3
"""Parse Stage 1 speed follow-up serial logs into median/min/max tables."""

from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

KV_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|\S+)")
PROF_BEGIN_RE = re.compile(r"prof_begin sentence=(\S+) run=(\d+)")
PROF_END_RE = re.compile(r"prof_end sentence=(\S+) run=(\d+)")
PROF_LINE_RE = re.compile(
    r"^\S+\s+(?:\d{2}:\d{2}:\d{2}\s+)?\s*(duration|acoustic|embed\+stemLN|trunk dw\+LN|"
    r"trunk pw int8|head LN\+quant|head int8\+spec par|ifft|ola\+emit\+dc|TOTAL\(profiled\))\s+"
    r"(\d+)\s+([\d.]+)%\s+(\d+)"
)


def parse_value(value: str):
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def summarize(vals: list[float]) -> dict:
    return {
        "n": len(vals),
        "median": round(statistics.median(vals), 4),
        "min": round(min(vals), 4),
        "max": round(max(vals), 4),
        "mean": round(statistics.mean(vals), 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    runs = []
    prof: dict[tuple[str, str, int], dict] = {}
    current_prof = None
    for path in args.logs:
        text = path.read_text(encoding="utf-8", errors="replace")
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if "prof_begin sentence=" in line:
                m = PROF_BEGIN_RE.search(line)
                if m:
                    current_prof = {"sentence": m.group(1), "run": int(m.group(2)), "stages": {}}
                continue
            if "prof_end sentence=" in line:
                m = PROF_END_RE.search(line)
                if m and current_prof:
                    key = (str(path), current_prof["sentence"], current_prof["run"])
                    prof[key] = current_prof["stages"]
                current_prof = None
                continue
            if current_prof is not None:
                m = PROF_LINE_RE.match(raw_line)
                if m:
                    current_prof["stages"][m.group(1)] = int(m.group(2))
                    continue
            if "[BENCH]" in line and " speed " in line:
                head = line.split(" speed ", 1)[1]
                fields = {k: parse_value(v) for k, v in KV_RE.findall(head)}
                fields["_log"] = str(path)
                runs.append(fields)

    measured = [r for r in runs if r.get("phase") == "measure"]
    groups = defaultdict(list)
    for r in measured:
        groups[(r.get("mode"), r.get("sentence"), r.get("core"))].append(r)

    summary = {"groups": {}, "prof": {}}
    metrics = [
        "tokens",
        "frames",
        "samples",
        "audio_s",
        "to_synth_us",
        "wall_us",
        "internal_us",
        "compute_rtf",
        "first_pcm_us",
        "first_i2s_start_us",
        "first_i2s_end_us",
        "feed_us",
        "playback_finish_us",
        "playback_rtf",
        "synth_sum_us",
        "arena_peak",
        "macs_simd",
        "macs_scalar",
        "rms",
        "underruns",
    ]
    for key, rows in sorted(groups.items()):
        mode, sentence, core = key
        out = {"n": len(rows), "metrics": {}}
        for metric in metrics:
            vals = [r[metric] for r in rows if metric in r and isinstance(r[metric], (int, float))]
            if vals:
                out["metrics"][metric] = summarize([float(v) for v in vals])
        summary["groups"][f"{mode}/{sentence}/core{core}"] = out

    # Group prof stages by sentence
    prof_groups = defaultdict(list)
    for (log, sentence, run), stages in prof.items():
        prof_groups[sentence].append(stages)
    for sentence, rows in sorted(prof_groups.items()):
        out = {"n": len(rows), "stages": {}}
        stage_names = [
            "duration",
            "acoustic",
            "embed+stemLN",
            "trunk dw+LN",
            "trunk pw int8",
            "head LN+quant",
            "head int8+spec par",
            "ifft",
            "ola+emit+dc",
            "TOTAL(profiled)",
        ]
        decoder_stages = [
            "embed+stemLN",
            "trunk dw+LN",
            "trunk pw int8",
            "head LN+quant",
            "head int8+spec par",
            "ifft",
            "ola+emit+dc",
        ]
        for stage in stage_names:
            vals = [float(row[stage]) for row in rows if stage in row]
            if vals:
                out["stages"][stage] = summarize(vals)
        dec = [float(sum(row[s] for s in decoder_stages)) for row in rows if all(s in row for s in decoder_stages)]
        if dec:
            out["stages"]["decoder(total)"] = summarize(dec)
        summary["prof"][sentence] = out

    text = json.dumps(summary, indent=2)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text + "\n", encoding="utf-8")

    for key, group in summary["groups"].items():
        print(f"== {key} n={group['n']}")
        for metric, s in group["metrics"].items():
            print(f"  {metric:20s} median={s['median']:12.4f} min={s['min']:12.4f} max={s['max']:12.4f}")
    for sentence, group in summary["prof"].items():
        print(f"== prof {sentence} n={group['n']}")
        for stage, s in group["stages"].items():
            print(f"  {stage:20s} median_us={s['median']:10.1f} min={s['min']:10.1f} max={s['max']:10.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
