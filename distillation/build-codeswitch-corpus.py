"""Build a same-voice Cantonese-English corpus from verified Qwen subclips."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RUNTIME = (
    ROOT
    / "local_teachers"
    / "ggtts-runtime"
    / "ggtts-v1.1.4-x86_64-windows-cpu-ggml-af97976"
    / "ggtts-render.exe"
)
DEFAULT_TALKER = (
    ROOT
    / "local_teachers"
    / "qwen3-cantonese"
    / "qwen-talker-hk-cantonese-cc0-v0.0.6-q4_0.gguf"
)
DEFAULT_CODEC = (
    ROOT
    / "local_teachers"
    / "qwen3-cantonese"
    / "qwen-tokenizer-12hz-q8_0.gguf"
)

ENGLISH_PHRASES = [
    ("train", "turn on the computer"),
    ("train", "open Zoom"),
    ("train", "send the file to me"),
    ("train", "check my email"),
    ("train", "update the meeting schedule"),
    ("train", "join the video call"),
    ("train", "share your screen"),
    ("train", "download this app"),
    ("train", "restart the router"),
    ("train", "connect to Wi-Fi"),
    ("train", "charge the battery"),
    ("train", "book a table for tonight"),
    ("train", "order a coffee"),
    ("train", "pay by credit card"),
    ("train", "take the MTR"),
    ("train", "call a taxi"),
    ("train", "check the weather forecast"),
    ("train", "buy two tickets"),
    ("train", "cancel the reservation"),
    ("train", "confirm the booking"),
    ("train", "read the news"),
    ("train", "watch a movie"),
    ("train", "play some music"),
    ("train", "take a photo"),
    ("train", "save the document"),
    ("train", "print this page"),
    ("train", "try again later"),
    ("train", "wait a minute"),
    ("train", "no problem"),
    ("train", "thank you very much"),
    ("dev", "happy hour"),
    ("dev", "work from home"),
    ("dev", "keep in touch"),
    ("dev", "make a decision"),
    ("dev", "good idea"),
    ("dev", "see you tomorrow"),
]

CANTONESE_PREFIXES = [
    "幫我",
    "我想",
    "今日要",
    "可唔可以",
    "記得",
    "而家去",
    "試下",
    "等陣",
]

CANTONESE_SUFFIXES = [
    "，唔該。",
    "，好嗎？",
    "，之後話我知。",
    "，快啲啦。",
    "，再講。",
    "，得唔得？",
    "，多謝。",
    "啦。",
]


def render_clip(
    *,
    text: str,
    language: str,
    output: Path,
    seed: int,
    runtime: Path,
    talker: Path,
    codec: Path,
    threads: int,
) -> None:
    if output.is_file() and output.stat().st_size > 0:
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(runtime),
        "--model",
        str(talker),
        "--codec",
        str(codec),
        "--offline",
        "--profile",
        "desktop-cpu",
        "--threads",
        str(threads),
        "--language",
        language,
        "--speaker",
        "hk_voice_343",
        "--seed",
        str(seed),
        "--text",
        text,
        "--out",
        str(output),
    ]
    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    if result.returncode != 0 or not output.is_file():
        raise RuntimeError(
            f"teacher failed for {text!r}: "
            f"{(result.stderr or result.stdout)[-1200:]}"
        )


def trim_audio(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    audio = audio.astype(np.float32, copy=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak <= 1.0e-6:
        raise RuntimeError("silent teacher clip")
    active = np.flatnonzero(np.abs(audio) >= peak * 0.018)
    pad = int(round(0.012 * sample_rate))
    start = max(0, int(active[0]) - pad)
    end = min(len(audio), int(active[-1]) + 1 + pad)
    trimmed = audio[start:end].copy()
    fade = min(int(round(0.008 * sample_rate)), len(trimmed) // 2)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        trimmed[:fade] *= ramp
        trimmed[-fade:] *= ramp[::-1]
    return trimmed


def load_trimmed(path: Path) -> tuple[np.ndarray, int]:
    audio, sample_rate = sf.read(path, dtype="float32")
    return trim_audio(audio, sample_rate), sample_rate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "distillation" / "data" / "codeswitch-corpus",
    )
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--talker", type=Path, default=DEFAULT_TALKER)
    parser.add_argument("--codec", type=Path, default=DEFAULT_CODEC)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--seed-base", type=int, default=20261231)
    parser.add_argument("--variants", type=int, default=6)
    args = parser.parse_args()
    clips = args.output / "clips"
    audio_root = args.output / "audio"
    started = time.perf_counter()

    english_paths: list[Path] = []
    for index, (_split, phrase) in enumerate(ENGLISH_PHRASES):
        output = clips / "en" / f"en-{index:03d}.flac"
        render_clip(
            text=phrase,
            language="en",
            output=output,
            seed=args.seed_base + index,
            runtime=args.runtime,
            talker=args.talker,
            codec=args.codec,
            threads=args.threads,
        )
        english_paths.append(output)
        print(f"[en {index + 1}/{len(ENGLISH_PHRASES)}] {phrase}", flush=True)

    prefix_paths: list[Path] = []
    for index, phrase in enumerate(CANTONESE_PREFIXES):
        output = clips / "yue" / f"prefix-{index:03d}.flac"
        render_clip(
            text=phrase,
            language="zh",
            output=output,
            seed=args.seed_base + 100 + index,
            runtime=args.runtime,
            talker=args.talker,
            codec=args.codec,
            threads=args.threads,
        )
        prefix_paths.append(output)
        print(f"[prefix {index + 1}/{len(CANTONESE_PREFIXES)}] {phrase}", flush=True)

    suffix_paths: list[Path] = []
    for index, phrase in enumerate(CANTONESE_SUFFIXES):
        output = clips / "yue" / f"suffix-{index:03d}.flac"
        render_clip(
            text=phrase,
            language="zh",
            output=output,
            seed=args.seed_base + 200 + index,
            runtime=args.runtime,
            talker=args.talker,
            codec=args.codec,
            threads=args.threads,
        )
        suffix_paths.append(output)
        print(f"[suffix {index + 1}/{len(CANTONESE_SUFFIXES)}] {phrase}", flush=True)

    prefix_audio = [load_trimmed(path) for path in prefix_paths]
    suffix_audio = [load_trimmed(path) for path in suffix_paths]
    rows = []
    for phrase_index, ((split, phrase), english_path) in enumerate(
        zip(ENGLISH_PHRASES, english_paths, strict=True)
    ):
        english, sample_rate = load_trimmed(english_path)
        for variant in range(args.variants):
            prefix_index = variant % len(prefix_audio)
            suffix_index = (variant // len(prefix_audio)) % len(suffix_audio)
            prefix, prefix_rate = prefix_audio[prefix_index]
            suffix, suffix_rate = suffix_audio[suffix_index]
            if {sample_rate, prefix_rate, suffix_rate} != {24000}:
                raise RuntimeError("all teacher clips must be 24 kHz")
            gap_short = np.zeros(int(round(0.055 * 24000)), dtype=np.float32)
            gap_long = np.zeros(int(round(0.115 * 24000)), dtype=np.float32)
            waveform = np.concatenate(
                [prefix, gap_short, english, gap_long, suffix]
            ).astype(np.float32)
            identifier = f"cs-{phrase_index:03d}-v{variant:02d}"
            audio_path = audio_root / split / "audio" / f"{identifier}.flac"
            audio_path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(audio_path, waveform, 24000, subtype="PCM_16")
            suffix_text = CANTONESE_SUFFIXES[suffix_index]
            suffix_with_boundary = (
                suffix_text
                if suffix_text[:1] in "，。？！"
                else "，" + suffix_text
            )
            text = (
                CANTONESE_PREFIXES[prefix_index]
                + "，"
                + phrase
                + suffix_with_boundary
            )
            rows.append(
                {
                    "id": identifier,
                    "split": split,
                    "text": text,
                    "audio_file": str(audio_path.relative_to(args.output))
                    .replace("\\", "/"),
                    "source": "concatenated Qwen3-TTS same-speaker subclips",
                    "license": "Apache-2.0 model / CC0 voice",
                    "english_phrase": phrase,
                    "english_clip": str(english_path.relative_to(args.output)).replace(
                        "\\", "/"
                    ),
                }
            )
    metadata = args.output / "metadata.jsonl"
    metadata.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    summary = {
        "rows": len(rows),
        "train": sum(row["split"] == "train" for row in rows),
        "dev": sum(row["split"] == "dev" for row in rows),
        "english_phrases": len(ENGLISH_PHRASES),
        "cantonese_prefixes": len(CANTONESE_PREFIXES),
        "cantonese_suffixes": len(CANTONESE_SUFFIXES),
        "seconds": time.perf_counter() - started,
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
