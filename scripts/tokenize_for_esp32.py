#!/usr/bin/env python3
"""Tokenize Cantonese text into the 131-token E12 inventory for ESP32 tests."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "distillation"))

from cantonese_frontend import CantoneseFrontend  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="+")
    parser.add_argument("--ids-only", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    frontend = CantoneseFrontend()
    rows = []
    for text in args.text:
        tokenized = frontend.tokenize(text)
        ids_string = "ids:" + ",".join(map(str, tokenized.token_ids))
        row = {
            "text": text,
            "normalized_text": tokenized.normalized_text,
            "ids": list(tokenized.token_ids),
            "ids_string": ids_string,
        }
        rows.append(row)
        if args.ids_only:
            print(ids_string)
        else:
            print(json.dumps(row, ensure_ascii=False))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
