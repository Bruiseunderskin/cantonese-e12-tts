"""Generate and split a diverse English corpus with one Qwen story render."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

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

PHRASES = [
    # Technology
    "Open the application on your computer.",
    "Check your email before the meeting.",
    "Download the file from the website.",
    "Upload the photo to the shared folder.",
    "Connect your laptop to the Wi-Fi network.",
    "Restart the router and try again.",
    "Charge the battery before you leave.",
    "Update the software on your phone.",
    "Share your screen with the team.",
    "Save the document under a new name.",
    "Print this page for the manager.",
    "Turn off notifications during the call.",
    # Work
    "Schedule a meeting for Friday afternoon.",
    "Send the report to the client today.",
    "Review the budget before we approve it.",
    "Finish the design by the end of the week.",
    "Update the project timeline.",
    "Ask the team for their feedback.",
    "Join the video call at three o'clock.",
    "Prepare a short presentation.",
    "Confirm the deadline with everyone.",
    "Keep in touch after the conference.",
    "Make a decision before Monday morning.",
    "Book a room for the interview.",
    # Daily life
    "Order a coffee and a sandwich.",
    "Buy two tickets for tonight.",
    "Pay by credit card or phone.",
    "Book a table for four people.",
    "Call a taxi to the station.",
    "Take the train to the city center.",
    "Check the weather before going out.",
    "Pick up some milk on the way home.",
    "Cook dinner for the whole family.",
    "Clean the kitchen after lunch.",
    "Water the plants on the balcony.",
    "Take out the rubbish tonight.",
    # Travel
    "Show your passport at the airport.",
    "Find the gate number on your ticket.",
    "Board the plane before the doors close.",
    "Book a hotel near the beach.",
    "Ask for a map at the information desk.",
    "Take the bus to the museum.",
    "Confirm your reservation at the front desk.",
    "Keep your luggage with you at all times.",
    "Exchange some money before you travel.",
    "Check the local time after landing.",
    "Meet the guide outside the station.",
    "Call the hotel if you get lost.",
    # Shopping
    "Look at the price before you buy it.",
    "Try on the jacket in the fitting room.",
    "Ask for a larger size.",
    "Pay at the counter by the entrance.",
    "Keep the receipt in a safe place.",
    "Order the item online instead.",
    "Compare the two options carefully.",
    "Choose the blue one.",
    "Check the delivery date.",
    "Return the package tomorrow.",
    "Share the discount code with your friend.",
    "Write a short review of the product.",
    # Social
    "Invite your friends for dinner.",
    "Tell me about your weekend.",
    "Send me a message when you arrive.",
    "Meet us outside the cinema.",
    "Bring a jacket because it may be cold.",
    "Wait a minute while I check.",
    "Take a photo of the group.",
    "Play some music for the party.",
    "Talk about the plan for tomorrow.",
    "Help me carry these bags.",
    "Thank you very much for your help.",
    "See you tomorrow morning.",
    # Media
    "Watch a movie on Friday night.",
    "Listen to the news every morning.",
    "Read the article before you share it.",
    "Play the next song.",
    "Record a short voice message.",
    "Edit the video on your computer.",
    "Follow the instructions in the post.",
    "Search online for more information.",
    "Write a comment below the video.",
    "Subscribe to the channel.",
    "Download the podcast for the journey.",
    "Turn up the volume a little.",
    # General
    "Think carefully before you answer.",
    "Start the engine and check the lights.",
    "Lock the door when you go out.",
    "Find a quiet place to study.",
    "Keep the window open for fresh air.",
    "Try again later if the page fails.",
    "Remember to bring your keys.",
    "Leave a note on the table.",
    "Call me when you are ready.",
    "Give me a little more time.",
    "Take care of yourself.",
    "Have a wonderful day.",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "distillation" / "data" / "english-long-corpus",
    )
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--talker", type=Path, default=DEFAULT_TALKER)
    parser.add_argument("--codec", type=Path, default=DEFAULT_CODEC)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261237)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    story_path = args.output / "story.txt"
    story_path.write_text(
        "English phrases for speech training\n"
        + "\n".join(PHRASES)
        + "\n",
        encoding="utf-8",
    )
    combined = args.output / "combined.flac"
    duration_report = args.output / "durations.json"
    command = [
        str(args.runtime),
        "--model",
        str(args.talker),
        "--codec",
        str(args.codec),
        "--offline",
        "--profile",
        "desktop-cpu",
        "--threads",
        str(args.threads),
        "--language",
        "en",
        "--read-language",
        "en",
        "--speaker",
        "hk_voice_343",
        "--seed",
        str(args.seed),
        "--story",
        str(story_path),
        "--split-at-sentence-end",
        "--duration-report",
        str(duration_report),
        "--out",
        str(combined),
    ]
    if not (combined.is_file() and duration_report.is_file()):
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
        if result.returncode != 0 or not combined.is_file():
            raise RuntimeError((result.stderr or result.stdout)[-3000:])
    raw_report = json.loads(duration_report.read_text(encoding="utf-8"))
    report = json.loads(raw_report) if isinstance(raw_report, str) else raw_report
    chunks = report["chunks"]
    if len(chunks) != len(PHRASES):
        raise RuntimeError(
            f"chunk count {len(chunks)} != phrase count {len(PHRASES)}"
        )
    audio, sample_rate = sf.read(combined, dtype="float32")
    if sample_rate != 24000 or audio.ndim != 1:
        raise RuntimeError("story audio must be mono 24 kHz")
    join_total = int(report.get("join_samples") or 0)
    gap_count = max(0, len(chunks) - 1)
    if gap_count and join_total % gap_count != 0:
        raise RuntimeError(
            f"join_samples {join_total} is not divisible by {gap_count} gaps"
        )
    join_samples = join_total // gap_count if gap_count else 0
    cursor = 0
    rows = []
    dev_start = len(PHRASES) - 12
    for index, (phrase, chunk) in enumerate(
        zip(PHRASES, chunks, strict=True)
    ):
        samples = int(chunk["trimmed_samples"])
        waveform = audio[cursor : cursor + samples]
        if len(waveform) != samples:
            raise RuntimeError(f"chunk {index}: insufficient audio")
        cursor += samples
        if index + 1 < len(chunks):
            cursor += join_samples
        split = "dev" if index >= dev_start else "train"
        identifier = f"enlong-{index:03d}"
        audio_path = args.output / split / "audio" / f"{identifier}.flac"
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(audio_path, waveform, 24000, subtype="PCM_16")
        rows.append(
            {
                "id": identifier,
                "split": split,
                "text": phrase,
                "audio_file": str(audio_path.relative_to(args.output)).replace(
                    "\\", "/"
                ),
                "source": "Qwen3-TTS language=en one-shot story",
                "license": "Apache-2.0 model / CC0 voice",
            }
        )
    (args.output / "metadata.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    summary = {
        "rows": len(rows),
        "train": sum(row["split"] == "train" for row in rows),
        "dev": sum(row["split"] == "dev" for row in rows),
        "audio_seconds": len(audio) / 24000,
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
