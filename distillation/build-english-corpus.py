"""Build a pure-English same-voice corpus from cached Qwen clips."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=HERE / "data" / "codeswitch-corpus",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=HERE / "data" / "english-corpus",
    )
    args = parser.parse_args()
    source_mod = import_file(
        "english_corpus_source",
        HERE / "build-codeswitch-corpus.py",
    )
    rows = []
    for index, (split, phrase) in enumerate(source_mod.ENGLISH_PHRASES):
        clip = args.source / "clips" / "en" / f"en-{index:03d}.flac"
        if not clip.is_file():
            raise FileNotFoundError(clip)
        rows.append(
            {
                "id": f"en-{index:03d}",
                "split": split,
                "text": phrase,
                "audio_file": str(clip.relative_to(args.source)).replace(
                    "\\", "/"
                ),
                "source": "Qwen3-TTS language=en same speaker",
                "license": "Apache-2.0 model / CC0 voice",
            }
        )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "metadata.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    summary = {
        "rows": len(rows),
        "train": sum(row["split"] == "train" for row in rows),
        "dev": sum(row["split"] == "dev" for row in rows),
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
