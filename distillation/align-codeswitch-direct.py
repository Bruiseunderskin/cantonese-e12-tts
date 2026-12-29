"""Create code-switch alignments from known concatenated clip boundaries."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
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


def allocate_unit_times(units, start: float, end: float) -> None:
    weights = []
    for unit in units:
        if unit.kind == "pause":
            weights.append(0.12)
        else:
            weights.append(max(1, len(unit.key)))
    total = sum(weights)
    cursor = start
    for unit, weight in zip(units, weights, strict=True):
        span = (end - start) * weight / total
        unit.start = cursor
        unit.end = cursor + span
        cursor += span


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus",
        type=Path,
        default=HERE / "data" / "codeswitch-corpus",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=HERE / "data" / "codeswitch-direct-aligned",
    )
    args = parser.parse_args()
    align_mod = import_file("direct_align_module", HERE / "align-cantonese.py")
    corpus_mod = import_file(
        "direct_corpus_module", HERE / "build-codeswitch-corpus.py"
    )
    frontend = CantoneseFrontend()
    rows = [
        json.loads(line)
        for line in (args.corpus / "metadata.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    built = 0
    for row in rows:
        identifier = row["id"]
        phrase_index = int(identifier.split("-")[1])
        variant = int(identifier.split("-v")[1])
        prefix_index = variant % len(corpus_mod.CANTONESE_PREFIXES)
        suffix_index = (variant // len(corpus_mod.CANTONESE_PREFIXES)) % len(
            corpus_mod.CANTONESE_SUFFIXES
        )
        prefix_text = corpus_mod.CANTONESE_PREFIXES[prefix_index]
        suffix_text = corpus_mod.CANTONESE_SUFFIXES[suffix_index]
        suffix_for_alignment = (
            suffix_text
            if suffix_text[:1] in "，。？！"
            else "，" + suffix_text
        )
        phrase = row["english_phrase"]
        assert (
            row["text"]
            == prefix_text + "，" + phrase + suffix_for_alignment
        )

        audio_path = args.corpus / row["audio_file"]
        waveform, sample_rate = sf.read(audio_path, dtype="float32")
        if sample_rate != 24000 or waveform.ndim != 1:
            raise RuntimeError(f"{identifier}: expected mono 24 kHz audio")
        tokenized, units = align_mod.unitize(frontend, row["text"])
        _, prefix_units = align_mod.unitize(
            frontend, prefix_text + "，"
        )
        _, english_units = align_mod.unitize(frontend, phrase)
        _, suffix_units = align_mod.unitize(
            frontend, suffix_for_alignment
        )
        rebuilt_units = [*prefix_units, *english_units, *suffix_units]
        if (
            [unit.key for unit in units]
            != [unit.key for unit in rebuilt_units]
        ):
            raise RuntimeError(f"{identifier}: unit decomposition mismatch")

        prefix_clip = (
            args.corpus / "clips" / "yue" / f"prefix-{prefix_index:03d}.flac"
        )
        suffix_clip = (
            args.corpus / "clips" / "yue" / f"suffix-{suffix_index:03d}.flac"
        )
        english_clip = args.corpus / row["english_clip"]
        prefix_audio, _ = corpus_mod.load_trimmed(prefix_clip)
        suffix_audio, _ = corpus_mod.load_trimmed(suffix_clip)
        english_audio, _ = corpus_mod.load_trimmed(english_clip)
        prefix_end = len(prefix_audio) / 24000
        english_start = prefix_end + 0.055
        english_end = english_start + len(english_audio) / 24000
        suffix_start = english_end + 0.115
        suffix_end = suffix_start + len(suffix_audio) / 24000
        expected = (len(prefix_audio) + len(english_audio) + len(suffix_audio)) / 24000
        expected += 0.055 + 0.115
        actual = len(waveform) / 24000
        if abs(expected - actual) > 0.002:
            raise RuntimeError(
                f"{identifier}: clip duration {expected:.4f} != audio {actual:.4f}"
            )

        if prefix_units[-1].kind != "pause":
            raise RuntimeError(f"{identifier}: missing prefix pause")
        allocate_unit_times(prefix_units[:-1], 0.0, prefix_end)
        prefix_units[-1].start = prefix_end
        prefix_units[-1].end = english_start
        allocate_unit_times(english_units, english_start, english_end)
        if suffix_units[0].kind != "pause":
            raise RuntimeError(f"{identifier}: missing suffix pause")
        suffix_units[0].start = english_end
        suffix_units[0].end = suffix_start
        allocate_unit_times(suffix_units[1:], suffix_start, suffix_end)
        total_frames = 1 + len(waveform) // 256
        durations = align_mod.allocate_durations(units, total_frames)
        if len(durations) != len(tokenized.token_ids):
            raise RuntimeError(f"{identifier}: aligned token count mismatch")
        result = {
            "schema": "cantonese-e12-alignment/1",
            "id": identifier,
            "split": row["split"],
            "text": row["text"],
            "normalized_text": tokenized.normalized_text,
            "audio_file": row["audio_file"],
            "audio_seconds": actual,
            "sample_rate": 24000,
            "hop": 256,
            "frames": total_frames,
            "token_ids": list(tokenized.token_ids),
            "token_texts": list(tokenized.token_texts),
            "durations": durations,
            "duration_frames": sum(durations),
            "alignment": {
                "method": "known same-voice clip boundaries",
                "source": row["source"],
                "clip_boundaries": {
                    "prefix_end": prefix_end,
                    "english_start": english_start,
                    "english_end": english_end,
                    "suffix_start": suffix_start,
                },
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
        destination = (
            args.output / row["split"] / f"{identifier}.json"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
        built += 1
        if built % 50 == 0:
            print(f"built={built}", flush=True)
    print(json.dumps({"rows": len(rows), "built": built}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
