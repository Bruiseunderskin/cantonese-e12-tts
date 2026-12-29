"""Build E12 pack rows, mel-100 targets and frozen-Vocos decoder targets."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from vocos import Vocos


SAMPLE_RATE = 24000
N_FFT = 1024
HOP = 256


def save_npz(path: Path, **arrays: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        np.savez(handle, **arrays)
    temporary.replace(path)


def load_vocos(model_dir: Path, device: torch.device) -> Vocos:
    model = Vocos.from_hparams(str(model_dir / "config.yaml"))
    state = torch.load(
        model_dir / "pytorch_model.bin",
        map_location="cpu",
        weights_only=True,
    )
    model.load_state_dict(state)
    return model.eval().to(device)


def build_split(
    split_dir: Path,
    output: Path,
    split: str,
    vocos: Vocos,
    device: torch.device,
    write_teacher_waves: bool,
) -> dict:
    rows = []
    manifest_lines = []
    skipped = 0
    for row_index, alignment_path in enumerate(sorted(split_dir.glob("*.json")), 1):
        alignment = json.loads(alignment_path.read_text(encoding="utf-8"))
        identifier = alignment["id"]
        ids = np.asarray(alignment["token_ids"], dtype=np.int64)
        durations = np.asarray(alignment["durations"], dtype=np.int64)
        frames = int(alignment["frames"])
        if len(ids) != len(durations) or int(durations.sum()) != frames:
            raise RuntimeError(f"{identifier}: invalid alignment counts")

        pack_path = output / "packs" / split / "tensors" / f"{identifier}.npz"
        target_path = (
            output / "targets" / split / "mel100" / f"{identifier}.npz"
        )
        teacher_path = output / "teacher-waves" / split / f"{identifier}.npy"
        audio_path = Path(alignment["audio_file"])
        if not audio_path.is_absolute():
            audio_path = Path(args_current_corpus) / audio_path
        audio, sample_rate = sf.read(audio_path, dtype="float32")
        if sample_rate != SAMPLE_RATE or audio.ndim != 1:
            raise RuntimeError(f"{identifier}: expected mono 24 kHz audio")
        trim_start = int(alignment.get("audio_trim_start_sample") or 0)
        trim_end = int(alignment.get("audio_trim_end_sample") or len(audio))
        if not (0 <= trim_start < trim_end <= len(audio)):
            raise RuntimeError(
                f"{identifier}: invalid trim range [{trim_start}, {trim_end}) "
                f"for {len(audio)} samples"
            )
        audio = audio[trim_start:trim_end]
        expected_frames = 1 + len(audio) // HOP
        if frames != expected_frames:
            raise RuntimeError(
                f"{identifier}: alignment frames {frames} != expected {expected_frames}"
            )

        teacher_ready = teacher_path.is_file() or not write_teacher_waves
        if pack_path.is_file() and target_path.is_file() and teacher_ready:
            skipped += 1
        else:
            waveform = torch.from_numpy(audio).unsqueeze(0).to(device)
            with torch.inference_mode():
                mel = vocos.feature_extractor(waveform)
                teacher_wave = vocos.decode(mel) if write_teacher_waves else None
            if mel.shape != (1, 100, frames):
                raise RuntimeError(
                    f"{identifier}: mel shape {tuple(mel.shape)} != (1,100,{frames})"
                )
            if teacher_wave is not None:
                expected_wave = (frames - 1) * HOP
                if teacher_wave.shape[-1] != expected_wave:
                    raise RuntimeError(
                        f"{identifier}: Vocos length {teacher_wave.shape[-1]} "
                        f"!= {expected_wave}"
                    )
            mel_np = mel.squeeze(0).transpose(0, 1).cpu().numpy().astype(np.float16)
            save_npz(pack_path, phoneme_ids=ids, w_ceil=durations.astype(np.float32),
                     generator_input=np.empty((1,), dtype=np.float32))
            save_npz(target_path, mel100=mel_np)
            if teacher_wave is not None:
                teacher_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = teacher_path.with_suffix(".npy.tmp.npy")
                with temporary.open("wb") as handle:
                    np.save(
                        handle,
                        teacher_wave.squeeze(0).cpu().numpy().astype(np.float16),
                    )
                temporary.replace(teacher_path)

        rows.append(
            {
                "row_id": identifier,
                "text": alignment["text"],
                "index": row_index,
                "sample_rate": SAMPLE_RATE,
                "chunks": [
                    {
                        "chunk_index": 0,
                        "tensor_npz": str(pack_path.resolve()),
                    }
                ],
            }
        )
        manifest_lines.append(
            {
                "row_id": identifier,
                "chunk_index": 0,
                "target_npz": str(target_path.resolve()),
                "teacher_wave": str(teacher_path.resolve()),
                "frames": frames,
            }
        )
        print(f"{split}: {identifier} frames={frames} {'skip' if pack_path.is_file() else 'built'}")

    pack_dir = output / "packs" / split
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "rows.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    target_root = output / "targets" / split
    target_root.mkdir(parents=True, exist_ok=True)
    (target_root / "manifest.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in manifest_lines),
        encoding="utf-8",
    )
    (target_root / "summary.json").write_text(
        json.dumps(
            {
                "schema": "cantonese-e12-mel100-targets/1",
                "rows": len(rows),
                "channels": 100,
                "sample_rate": SAMPLE_RATE,
                "n_fft": N_FFT,
                "hop": HOP,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return {"split": split, "rows": len(rows), "skipped_existing": skipped}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aligned", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--vocos",
        type=Path,
        default=Path(__file__).resolve().parent / "vocos-mel-24khz",
    )
    parser.add_argument(
        "--teacher-waves",
        action="store_true",
        help=(
            "Also decode every mel through Vocos and store a teacher waveform. "
            "The acoustic route only needs mel targets; enable this when "
            "training or extending the decoder on the same rows."
        ),
    )
    parser.add_argument("--device", choices=("cpu", "cuda"), default="auto")
    return parser.parse_args()


def main() -> int:
    global args_current_corpus
    args = parse_args()
    args_current_corpus = args.corpus.resolve()
    device = torch.device(
        "cuda" if args.device == "auto" and torch.cuda.is_available()
        else "cpu" if args.device == "auto"
        else args.device
    )
    vocos = load_vocos(args.vocos, device)
    reports = []
    for split in ("train", "dev", "sealed-test"):
        directory = args.aligned / split
        if directory.is_dir():
            reports.append(
                build_split(
                    directory,
                    args.output,
                    split,
                    vocos,
                    device,
                    write_teacher_waves=bool(args.teacher_waves),
                )
            )
    (args.output / "summary.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
