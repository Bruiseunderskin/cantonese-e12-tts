"""Build a pack JSON that upweights established rows before newly added rows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load_rows(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-pack-dir", type=Path, required=True)
    parser.add_argument("--full-pack-dir", type=Path, required=True)
    parser.add_argument("--output-pack-dir", type=Path, required=True)
    parser.add_argument("--old-repeat", type=int, default=3)
    parser.add_argument("--extra-pack-dir", type=Path)
    parser.add_argument("--extra-repeat", type=int, default=1)
    args = parser.parse_args()
    old_rows = load_rows(args.old_pack_dir / "rows.json")
    full_rows = load_rows(args.full_pack_dir / "rows.json")
    old_ids = {str(row["row_id"]) for row in old_rows}
    new_rows = [row for row in full_rows if str(row["row_id"]) not in old_ids]
    extra_rows = (
        load_rows(args.extra_pack_dir / "rows.json")
        if args.extra_pack_dir is not None
        else []
    )
    mixed = (
        [*old_rows] * args.old_repeat
        + new_rows
        + [*extra_rows] * args.extra_repeat
    )
    args.output_pack_dir.mkdir(parents=True, exist_ok=True)
    destination = args.output_pack_dir / "rows.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(mixed, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(destination)
    print(
        json.dumps(
            {
                "old": len(old_rows),
                "new": len(new_rows),
                "extra": len(extra_rows),
                "old_repeat": args.old_repeat,
                "extra_repeat": args.extra_repeat,
                "rows": len(mixed),
                "new_probability": len(new_rows) / len(mixed),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
