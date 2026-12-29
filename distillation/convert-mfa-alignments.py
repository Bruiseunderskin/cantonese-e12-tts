"""Convert MFA word/phone CSV alignments into E12 token-duration JSON rows."""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from cantonese_frontend import CantoneseFrontend


HERE = Path(__file__).resolve().parent
SAMPLE_RATE = 24000
HOP = 256
FRAME_RATE = SAMPLE_RATE / HOP


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_mfa_csv(path: Path) -> tuple[list[dict], list[dict]]:
    words = []
    phones = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            item = {
                "label": str(row["Label"]),
                "start": float(row["Begin"]),
                "end": float(row["End"]),
            }
            if row["Type"] == "words":
                words.append(item)
            elif row["Type"] == "phones":
                phones.append(item)
    return words, phones


def allocate(
    units: list[Any],
    words: list[dict],
    phones: list[dict],
    total_frames: int,
) -> tuple[list[int], dict[str, Any]] | None:
    content_units = [unit for unit in units if unit.kind != "pause"]
    if not content_units or len(content_units) != len(words):
        return None
    for unit, word in zip(content_units, words, strict=True):
        if unit.text != word["label"]:
            return None

    word_by_start = iter(words)
    next_word = next(word_by_start, None)
    durations: list[int] = [1]  # BOS
    cursor = 1
    word_frames = []
    for unit in units:
        if unit.kind == "pause":
            durations.append(1)
            cursor += 1
            continue
        assert next_word is not None
        word = next_word
        next_word = next(word_by_start, None)
        target_start = int(round(word["start"] * FRAME_RATE))
        target_end = int(round(word["end"] * FRAME_RATE))
        frames = max(4, target_end - target_start)
        gap = target_start - cursor
        if gap > 0:
            durations[-1] += gap
            cursor += gap

        contained = [
            phone
            for phone in phones
            if phone["start"] >= word["start"] - 0.02
            and phone["end"] <= word["end"] + 0.02
        ]
        if len(contained) < 2:
            return None
        onset, final = contained[0], contained[1]
        onset_frames = int(round((onset["end"] - onset["start"]) * FRAME_RATE))
        onset_frames = max(1, min(frames - 3, onset_frames))
        tail = frames - onset_frames
        final_frames = max(1, int(round(0.70 * tail)))
        tone_frames = max(1, int(round(0.20 * tail)))
        syllable_frames = tail - final_frames - tone_frames
        if syllable_frames < 1:
            syllable_frames = 1
            final_frames = max(1, tail - tone_frames - syllable_frames)
        char_frames = [
            onset_frames,
            final_frames,
            tone_frames,
            syllable_frames,
        ]
        if len(unit.tokens) != 4:
            # The current Cantonese units always have onset/final/tone/syllable.
            return None
        durations.extend(char_frames)
        cursor += sum(char_frames)
        word_frames.append(
            {
                "text": unit.text,
                "start_frame": target_start,
                "end_frame": target_start + sum(char_frames),
                "onset_frames": onset_frames,
                "tail_frames": tail,
            }
        )

    trailing = total_frames - cursor
    durations.append(max(1, trailing))  # EOS absorbs trailing silence
    if sum(durations) != total_frames:
        difference = total_frames - sum(durations)
        # Normalize edge frames while keeping every token positive.
        index = len(durations) - 1
        while difference != 0 and index >= 0:
            if difference > 0:
                durations[index] += difference
                difference = 0
            elif durations[index] > 1:
                take = min(durations[index] - 1, -difference)
                durations[index] -= take
                difference += take
            index -= 1
        if difference != 0:
            return None
    return durations, {"words": word_frames}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mfa-aligned", type=Path, required=True)
    parser.add_argument("--extra-mfa-aligned", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "dev"), default="train")
    parser.add_argument("--old-aligned-dir", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    align_mod = import_file("mfa_source_align", HERE / "align-cantonese.py")
    frontend = CantoneseFrontend()
    rows = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.limit is not None:
        rows = rows[: args.limit]
    built = 0
    skipped: dict[str, int] = {}
    for row in rows:
        row_id = row["row_id"]
        if args.old_aligned_dir is not None:
            old_path = args.old_aligned_dir / args.split / f"{row_id}.json"
            if not old_path.is_file():
                skipped["old_missing"] = skipped.get("old_missing", 0) + 1
                continue
            old = json.loads(old_path.read_text(encoding="utf-8"))
            source = "".join(ch.lower() for ch in old["normalized_text"] if ch.isalnum())
            heard = "".join(
                ch.lower()
                for ch in old["alignment"]["transcript"]
                if ch.isalnum()
            )
            if (
                float(old["alignment"]["character_similarity"]) < 0.9
                or len(heard) / max(len(source), 1) > 1.05
            ):
                skipped["strict_filter"] = skipped.get("strict_filter", 0) + 1
                continue
        csv_path = args.mfa_aligned / f"{row_id}.csv"
        if (
            not csv_path.is_file()
            and args.extra_mfa_aligned is not None
        ):
            csv_path = args.extra_mfa_aligned / f"{row_id}.csv"
        audio_path = (
            args.corpus / args.split / "audio" / f"{row_id}.flac"
        )
        if not csv_path.is_file() or not audio_path.is_file():
            skipped["missing"] = skipped.get("missing", 0) + 1
            continue
        words, phones = read_mfa_csv(csv_path)
        if not words:
            skipped["no_words"] = skipped.get("no_words", 0) + 1
            continue
        tokenized, units = align_mod.unitize(frontend, row["text"])
        audio, sample_rate = sf.read(audio_path, dtype="float32")
        if sample_rate != SAMPLE_RATE or audio.ndim != 1:
            skipped["audio_format"] = skipped.get("audio_format", 0) + 1
            continue
        trim_start_seconds = max(0.0, min(word["start"] for word in words) - 0.10)
        trim_end_seconds = min(
            len(audio) / SAMPLE_RATE,
            max(word["end"] for word in words) + 0.10,
        )
        trim_start_sample = max(
            0, int(round(trim_start_seconds * SAMPLE_RATE))
        )
        trim_end_sample = min(
            len(audio),
            int(round(trim_end_seconds * SAMPLE_RATE)),
        )
        trimmed_samples = trim_end_sample - trim_start_sample
        if trimmed_samples <= 0:
            skipped["empty_trim"] = skipped.get("empty_trim", 0) + 1
            continue
        relative_words = [
            {
                **word,
                "start": max(0.0, word["start"] - trim_start_seconds),
                "end": min(
                    trimmed_samples / SAMPLE_RATE,
                    word["end"] - trim_start_seconds,
                ),
            }
            for word in words
        ]
        relative_phones = [
            {
                **phone,
                "start": max(0.0, phone["start"] - trim_start_seconds),
                "end": min(
                    trimmed_samples / SAMPLE_RATE,
                    phone["end"] - trim_start_seconds,
                ),
            }
            for phone in phones
            if phone["end"] > trim_start_seconds
            and phone["start"] < trim_end_seconds
        ]
        frames = 1 + trimmed_samples // HOP
        allocated = allocate(units, relative_words, relative_phones, frames)
        if allocated is None:
            skipped["unit_mismatch"] = skipped.get("unit_mismatch", 0) + 1
            continue
        durations, alignment_meta = allocated
        if len(durations) != len(tokenized.token_ids):
            skipped["shape"] = skipped.get("shape", 0) + 1
            continue
        output = {
            "schema": "cantonese-e12-alignment/1",
            "id": row_id,
            "split": args.split,
            "text": row["text"],
            "normalized_text": tokenized.normalized_text,
            "audio_file": f"{args.split}/audio/{row_id}.flac",
            "audio_seconds": trimmed_samples / SAMPLE_RATE,
            "audio_trim_start_sample": trim_start_sample,
            "audio_trim_end_sample": trim_end_sample,
            "sample_rate": SAMPLE_RATE,
            "hop": HOP,
            "frames": frames,
            "token_ids": list(tokenized.token_ids),
            "token_texts": list(tokenized.token_texts),
            "durations": durations,
            "duration_frames": sum(durations),
            "alignment": {
                "method": "Montreal Forced Aligner word/phone intervals",
                "model": "Cantonese MFA acoustic model",
                **alignment_meta,
            },
        }
        destination = args.output / args.split / f"{row_id}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(output, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
        built += 1
        if built % 100 == 0:
            print(f"built={built} skipped={skipped}", flush=True)
    print(
        json.dumps(
            {
                "manifest_rows": len(rows),
                "built": built,
                "skipped": skipped,
                "output": str(args.output),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
