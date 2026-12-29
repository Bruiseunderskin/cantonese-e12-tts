"""Combine E12 mel target manifests without copying their NPZ files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    lines: list[str] = []
    seen: set[tuple[str, int]] = set()
    for directory in args.input_dir:
        manifest = directory / "manifest.jsonl"
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            key = (str(row["row_id"]), int(row.get("chunk_index") or 0))
            if key in seen:
                continue
            seen.add(key)
            lines.append(json.dumps(row, ensure_ascii=False))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "manifest.jsonl").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    summary = {
        "schema": "cantonese-e12-mel100-targets/1",
        "rows": len(lines),
        "channels": 100,
        "sample_rate": 24000,
        "n_fft": 1024,
        "hop": 256,
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
