"""Align pure-English clips by phone-count weighting within known words."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import soundfile as sf

from cantonese_frontend import CantoneseFrontend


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
        "--corpus",
        type=Path,
        default=HERE / "data" / "english-corpus",
    )
    parser.add_argument(
        "--audio-root",
        type=Path,
        default=HERE / "data" / "codeswitch-corpus",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=HERE / "data" / "english-aligned",
    )
    args = parser.parse_args()
    align_mod = import_file(
        "english_direct_align", HERE / "align-cantonese.py"
    )
    frontend = CantoneseFrontend()
    rows = [
        json.loads(line)
        for line in (args.corpus / "metadata.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    for row in rows:
        audio_path = args.audio_root / row["audio_file"]
        audio, sample_rate = sf.read(audio_path, dtype="float32")
        if sample_rate != 24000 or audio.ndim != 1:
            raise RuntimeError(f"{row['id']}: invalid audio")
        tokenized, units = align_mod.unitize(frontend, row["text"])
        weights = [
            max(1, len(unit.tokens) - 2) if unit.kind == "english" else 1
            for unit in units
        ]
        total_weight = sum(weights)
        duration = len(audio) / 24000
        cursor = 0.0
        for unit, weight in zip(units, weights, strict=True):
            span = duration * weight / total_weight
            unit.start = cursor
            unit.end = cursor + span
            cursor += span
        total_frames = 1 + len(audio) // 256
        durations = align_mod.allocate_durations(units, total_frames)
        result = {
            "schema": "cantonese-e12-alignment/1",
            "id": row["id"],
            "split": row["split"],
            "text": row["text"],
            "normalized_text": tokenized.normalized_text,
            "audio_file": row["audio_file"],
            "audio_seconds": duration,
            "sample_rate": 24000,
            "hop": 256,
            "frames": total_frames,
            "token_ids": list(tokenized.token_ids),
            "token_texts": list(tokenized.token_texts),
            "durations": durations,
            "duration_frames": sum(durations),
            "alignment": {
                "method": "known English word spans + CMU phone-count weights",
                "units": [
                    {
                        "text": unit.text,
                        "kind": unit.kind,
                        "start": unit.start,
                        "end": unit.end,
                        "tokens": unit.tokens,
                    }
                    for unit in units
                ],
            },
        }
        destination = args.output / row["split"] / f"{row['id']}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps({"rows": len(rows)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
