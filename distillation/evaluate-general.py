"""Evaluate the full Cantonese E12 text-to-waveform stack with local ASR."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import importlib.util
import json
import sys
import time
from math import gcd
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import soundfile as sf
import torch
from torch.nn import functional as F
from faster_whisper import WhisperModel
from scipy.signal import butter, resample_poly, sosfiltfilt
from vocos import Vocos

from e12_decoder import TinyVocosStudent


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_ASR_MODEL = HERE / "aligners" / "whisper-small-cantonese-ct2"
SAMPLE_RATE = 24000


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def seeded_noise(identifier: str, frames: int, channels: int) -> torch.Tensor:
    seed = int.from_bytes(hashlib.sha256(identifier.encode()).digest()[:8], "big")
    generator = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, channels, frames), generator=generator)


def normalize_text(value: str) -> str:
    return "".join(character.lower() for character in value if character.isalnum())


def edit_distance(source: str, hypothesis: str) -> int:
    if len(source) < len(hypothesis):
        source, hypothesis = hypothesis, source
    previous = list(range(len(hypothesis) + 1))
    for source_index, source_character in enumerate(source, 1):
        current = [source_index]
        for hypothesis_index, hypothesis_character in enumerate(hypothesis, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[hypothesis_index] + 1,
                    previous[hypothesis_index - 1]
                    + (source_character != hypothesis_character),
                )
            )
        previous = current
    return previous[-1]


def text_metrics(source: str, hypothesis: str) -> dict[str, Any]:
    source_normalized = normalize_text(source)
    hypothesis_normalized = normalize_text(hypothesis)
    errors = edit_distance(source_normalized, hypothesis_normalized)
    return {
        "source_normalized": source_normalized,
        "hypothesis_normalized": hypothesis_normalized,
        "edit_distance": errors,
        "cer": errors / max(len(source_normalized), 1),
        "sequence_ratio": (
            difflib.SequenceMatcher(
                None,
                source_normalized,
                hypothesis_normalized,
                autojunk=False,
            ).ratio()
            if source_normalized or hypothesis_normalized
            else 1.0
        ),
        "exact_match": source_normalized == hypothesis_normalized,
    }


def resample_16k(audio: np.ndarray) -> np.ndarray:
    divisor = gcd(SAMPLE_RATE, 16000)
    return resample_poly(
        audio,
        16000 // divisor,
        SAMPLE_RATE // divisor,
    ).astype(np.float32)


def transcribe(model: WhisperModel, audio: np.ndarray) -> str:
    segments, _ = model.transcribe(
        resample_16k(audio),
        language="zh",
        task="transcribe",
        beam_size=5,
        vad_filter=False,
        condition_on_previous_text=False,
    )
    return "".join(segment.text for segment in segments).strip()


def load_decoder(path: Path, device: torch.device) -> TinyVocosStudent:
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]
    decoder = TinyVocosStudent(
        n_mels=config["n_mels"],
        dim=config["width"],
        num_layers=config["num_layers"],
        expand=config["expand"],
        n_fft=config["n_fft"],
        noise_channels=config["noise_channels"],
    )
    decoder.load_state_dict(payload["model"])
    return decoder.eval().to(device)


def load_vocos(model_dir: Path, device: torch.device) -> Vocos:
    model = Vocos.from_hparams(str(model_dir / "config.yaml"))
    state = torch.load(
        model_dir / "pytorch_model.bin",
        map_location="cpu",
        weights_only=True,
    )
    model.load_state_dict(state)
    return model.eval().to(device)


def tiny_decoder_waveform(
    decoder: TinyVocosStudent,
    mel: torch.Tensor,
    noise: torch.Tensor,
    phase_iterations: int = 0,
    phase_smoothing: int = 1,
) -> torch.Tensor:
    projection = decoder.features(mel, noise)
    if phase_smoothing > 1:
        if phase_smoothing % 2 == 0:
            raise ValueError("phase smoothing must be an odd integer")
        bins = decoder.n_fft // 2 + 1
        magnitude = projection[:, :bins, :]
        phase = projection[:, bins:, :]
        padding = phase_smoothing // 2
        cosine = F.pad(
            torch.cos(phase),
            (padding, padding),
            mode="replicate",
        )
        sine = F.pad(
            torch.sin(phase),
            (padding, padding),
            mode="replicate",
        )
        cosine = F.avg_pool1d(
            cosine,
            kernel_size=phase_smoothing,
            stride=1,
        )
        sine = F.avg_pool1d(
            sine,
            kernel_size=phase_smoothing,
            stride=1,
        )
        projection = torch.cat(
            [magnitude, torch.atan2(sine, cosine)],
            dim=1,
        )
    if phase_iterations <= 0:
        window = torch.hann_window(
            decoder.n_fft,
            periodic=True,
            device=mel.device,
            dtype=mel.dtype,
        )
        return decoder.synthesize(projection, window)
    bins = decoder.n_fft // 2 + 1
    magnitude = torch.exp(torch.clamp(projection[:, :bins, :], max=20.0))
    magnitude = magnitude.clone()
    magnitude[:, 0, :] = 0.0
    magnitude[:, -1, :] = 0.0
    phase = projection[:, bins:, :]
    window = torch.hann_window(
        decoder.n_fft,
        periodic=True,
        device=mel.device,
        dtype=mel.dtype,
    )
    frames = projection.shape[-1]
    length = max(0, (frames - 1) * (decoder.n_fft // 4))
    for _ in range(phase_iterations):
        spectrum = torch.complex(
            magnitude * torch.cos(phase),
            magnitude * torch.sin(phase),
        )
        waveform = torch.istft(
            spectrum,
            n_fft=decoder.n_fft,
            hop_length=decoder.n_fft // 4,
            win_length=decoder.n_fft,
            window=window,
            center=True,
            normalized=False,
            length=length,
        )
        rebuilt = torch.stft(
            waveform,
            n_fft=decoder.n_fft,
            hop_length=decoder.n_fft // 4,
            win_length=decoder.n_fft,
            window=window,
            center=True,
            return_complex=True,
        )
        phase = torch.angle(rebuilt)
    spectrum = torch.complex(
        magnitude * torch.cos(phase),
        magnitude * torch.sin(phase),
    )
    return torch.istft(
        spectrum,
        n_fft=decoder.n_fft,
        hop_length=decoder.n_fft // 4,
        win_length=decoder.n_fft,
        window=window,
        center=True,
        normalized=False,
        length=length,
    )


def render_mode(
    mode: str,
    row: dict[str, Any],
    tensors: np.lib.npyio.NpzFile,
    teacher_mel: np.ndarray | None,
    duration_model,
    duration_config: dict[str, Any],
    duration_module,
    acoustic_model,
    acoustic_module,
    decoder: TinyVocosStudent | Vocos,
    decoder_backend: str,
    device: torch.device,
    duration_length_scale: float = 1.0,
    mel_highpass_gain: float = 1.0,
    mel_highpass_window: int = 5,
    mel_calibration: dict[str, Any] | None = None,
    phase_iterations: int = 0,
    phase_smoothing: int = 1,
) -> tuple[np.ndarray, dict[str, Any]]:
    token_ids = tensors["phoneme_ids"].astype(np.int64)
    oracle_durations = np.rint(tensors["w_ceil"]).astype(np.int64)
    if mode == "teacher":
        if teacher_mel is None:
            raise ValueError("teacher mode requires a teacher mel target")
        mel_input = (
            torch.from_numpy(teacher_mel)
            .transpose(0, 1)[None]
            .to(device=device, dtype=torch.float32)
        )
        with torch.inference_mode():
            if decoder_backend == "vocos":
                waveform = (
                    decoder.decode(mel_input)[0]
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(np.float32)
                )
            else:
                noise = seeded_noise(
                    row["row_id"],
                    mel_input.shape[-1],
                    decoder.noise_channels,
                ).to(device)
                waveform = (
                    tiny_decoder_waveform(
                        decoder,
                        mel_input,
                        noise,
                        phase_iterations=phase_iterations,
                        phase_smoothing=phase_smoothing,
                    )[0]
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(np.float32)
                )
        frames = int(mel_input.shape[-1])
        return waveform, {
            "frames": frames,
            "oracle_frames": int(oracle_durations.sum()),
            "frame_ratio": 1.0,
            "token_mae": 0.0,
            "audio_seconds": len(waveform) / SAMPLE_RATE,
        }
    if mode == "oracle":
        durations = np.maximum(oracle_durations, 1)
    elif mode == "predicted":
        tokens = torch.from_numpy(token_ids)[None].to(device)
        mask = torch.ones_like(tokens, dtype=torch.bool)
        with torch.inference_mode():
            durations = (
                duration_module.predict_durations(
                    duration_model,
                    tokens,
                    mask,
                    max_duration=int(duration_config["max_duration"]),
                    length_scale=float(duration_length_scale),
                )[0]
                .detach()
                .cpu()
                .numpy()
                .astype(np.int64)
            )
    else:
        raise ValueError(f"unsupported mode: {mode}")

    frames = int(durations.sum())
    sample = SimpleNamespace(
        row_id=row["row_id"],
        chunk_index=0,
        phoneme_ids=token_ids,
        durations=durations,
        target=torch.zeros((frames, 100), dtype=torch.float32),
    )
    with torch.inference_mode():
        features = acoustic_module.expand_features(sample, device)
        mel = acoustic_module.predict_latent_tensor(acoustic_model, features)
        if mode in ("predicted", "oracle") and float(mel_highpass_gain) != 1.0:
            if mel_highpass_window < 1 or mel_highpass_window % 2 == 0:
                raise ValueError("mel high-pass window must be a positive odd integer")
            series = mel.transpose(0, 1)[None].to(dtype=torch.float32)
            half = mel_highpass_window // 2
            padded = F.pad(series, (half, half), mode="replicate")
            coarse = F.avg_pool1d(
                padded,
                kernel_size=mel_highpass_window,
                stride=1,
            )
            mel = (
                coarse
                + float(mel_highpass_gain) * (series - coarse)
            ).squeeze(0).transpose(0, 1)
        if mel_calibration is not None:
            gain = torch.as_tensor(
                mel_calibration["gain"],
                device=mel.device,
                dtype=mel.dtype,
            )
            bias = torch.as_tensor(
                mel_calibration["bias"],
                device=mel.device,
                dtype=mel.dtype,
            )
            mel = mel * gain[None, :] + bias[None, :]
        mel_input = mel.transpose(0, 1)[None].to(device=device, dtype=torch.float32)
        if decoder_backend == "vocos":
            waveform = (
                decoder.decode(mel_input)[0]
                .detach()
                .cpu()
                .numpy()
                .astype(np.float32)
            )
        else:
            noise = seeded_noise(
                row["row_id"],
                mel_input.shape[-1],
                decoder.noise_channels,
            ).to(device)
            waveform = (
                tiny_decoder_waveform(
                    decoder,
                    mel_input,
                    noise,
                    phase_iterations=phase_iterations,
                    phase_smoothing=phase_smoothing,
                )[0]
                .detach()
                .cpu()
                .numpy()
                .astype(np.float32)
            )

    duration_summary = {
        "frames": frames,
        "oracle_frames": int(oracle_durations.sum()),
        "frame_ratio": frames / max(int(oracle_durations.sum()), 1),
        "token_mae": float(np.mean(np.abs(durations - oracle_durations))),
        "audio_seconds": len(waveform) / SAMPLE_RATE,
    }
    return waveform, duration_summary


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    successful = [row for row in rows if "error" not in row]
    metrics = [row["asr"] for row in successful]
    if not metrics:
        return {
            "rows": len(rows),
            "successful": 0,
            "exact_rate": 0.0,
            "mean_cer": None,
            "mean_sequence_ratio": None,
        }
    return {
        "rows": len(rows),
        "successful": len(successful),
        "exact_matches": sum(bool(item["exact_match"]) for item in metrics),
        "exact_rate": float(np.mean([item["exact_match"] for item in metrics])),
        "mean_cer": float(np.mean([item["cer"] for item in metrics])),
        "median_cer": float(np.median([item["cer"] for item in metrics])),
        "mean_sequence_ratio": float(
            np.mean([item["sequence_ratio"] for item in metrics])
        ),
        "mean_frame_ratio": float(
            np.mean([row["duration"]["frame_ratio"] for row in successful])
        ),
        "mean_token_duration_mae": float(
            np.mean([row["duration"]["token_mae"] for row in successful])
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", type=Path, required=True)
    parser.add_argument("--duration-checkpoint", type=Path, required=True)
    parser.add_argument("--acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--decoder-checkpoint", type=Path)
    parser.add_argument(
        "--decoder-backend",
        choices=("tiny", "vocos"),
        default="tiny",
    )
    parser.add_argument(
        "--vocos-dir",
        type=Path,
        default=HERE / "vocos-mel-24khz",
    )
    parser.add_argument("--asr-model", type=Path, default=DEFAULT_ASR_MODEL)
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=("predicted", "oracle", "teacher"),
        default=["predicted"],
    )
    parser.add_argument(
        "--target-dir",
        type=Path,
        help="Mel-100 target directory; required when evaluating teacher mode.",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument(
        "--asr-device",
        choices=("auto", "cpu", "cuda"),
        default="cpu",
    )
    parser.add_argument("--asr-compute-type", default="int8")
    parser.add_argument("--asr-threads", type=int, default=8)
    parser.add_argument("--duration-length-scale", type=float, default=1.0)
    parser.add_argument("--mel-highpass-gain", type=float, default=1.0)
    parser.add_argument("--mel-highpass-window", type=int, default=5)
    parser.add_argument("--mel-calibration-json", type=Path)
    parser.add_argument("--lowpass-hz", type=float)
    parser.add_argument("--high-shelf-cutoff-hz", type=float)
    parser.add_argument("--high-shelf-gain", type=float, default=1.0)
    parser.add_argument("--phase-iterations", type=int, default=0)
    parser.add_argument("--phase-smoothing", type=int, default=1)
    parser.add_argument("--keep-audio", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    device = torch.device(
        "cuda"
        if args.device == "auto" and torch.cuda.is_available()
        else "cpu"
        if args.device == "auto"
        else args.device
    )
    asr_device = (
        device
        if args.asr_device == "auto" and torch.cuda.is_available()
        else torch.device("cpu")
        if args.asr_device == "auto"
        else torch.device(args.asr_device)
    )
    if not args.asr_model.is_dir():
        raise SystemExit(f"ASR model directory missing: {args.asr_model}")
    mel_calibration = None
    if args.mel_calibration_json is not None:
        mel_calibration = json.loads(
            args.mel_calibration_json.read_text(encoding="utf-8")
        )
    target_index: dict[str, Path] = {}
    if "teacher" in args.modes:
        if args.target_dir is None:
            raise SystemExit("--target-dir is required when using teacher mode")
        manifest = args.target_dir / "manifest.jsonl"
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            target_index[str(row["row_id"])] = Path(row["target_npz"])

    duration_module = import_file(
        "cantonese_duration_eval",
        HERE / "reference-train_duration.py",
    )
    acoustic_module = import_file(
        "cantonese_acoustic_eval",
        HERE / "reference-train_latent.py",
    )
    duration_model, duration_config = duration_module.load_model_from_checkpoint(
        args.duration_checkpoint,
        device,
    )
    acoustic_model, _ = acoustic_module.load_model_from_checkpoint(
        args.acoustic_checkpoint,
        device,
    )
    duration_model.eval()
    acoustic_model.eval()
    if args.decoder_backend == "vocos":
        decoder = load_vocos(args.vocos_dir, device)
        decoder_path = args.vocos_dir
    else:
        if args.decoder_checkpoint is None:
            raise SystemExit("--decoder-checkpoint is required for tiny decoder")
        decoder = load_decoder(args.decoder_checkpoint, device)
        decoder_path = args.decoder_checkpoint
    asr = WhisperModel(
        str(args.asr_model),
        device=str(asr_device),
        compute_type=args.asr_compute_type,
        cpu_threads=args.asr_threads,
    )

    pack_rows = json.loads((args.pack_dir / "rows.json").read_text(encoding="utf-8"))
    if args.limit is not None:
        pack_rows = pack_rows[: args.limit]
    output_dir = args.output.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    results: dict[str, list[dict[str, Any]]] = {
        mode: [] for mode in args.modes
    }

    for row_index, row in enumerate(pack_rows, 1):
        chunk = row["chunks"][0]
        tensors = np.load(chunk["tensor_npz"])
        record: dict[str, Any] = {
            "row_id": row["row_id"],
            "text": row["text"],
        }
        try:
            teacher_mel = None
            if "teacher" in args.modes:
                teacher_path = target_index.get(row["row_id"])
                if teacher_path is None:
                    raise RuntimeError(f"missing teacher target for {row['row_id']}")
                teacher_mel = np.load(teacher_path)["mel100"].astype(np.float32)
            for mode in args.modes:
                waveform, duration_summary = render_mode(
                    mode,
                    row,
                    tensors,
                    teacher_mel,
                    duration_model,
                    duration_config,
                    duration_module,
                    acoustic_model,
                    acoustic_module,
                    decoder,
                    args.decoder_backend,
                    device,
                    duration_length_scale=args.duration_length_scale,
                    mel_highpass_gain=args.mel_highpass_gain,
                    mel_highpass_window=args.mel_highpass_window,
                    mel_calibration=mel_calibration,
                    phase_iterations=args.phase_iterations,
                    phase_smoothing=args.phase_smoothing,
                )
                if args.lowpass_hz is not None:
                    if args.lowpass_hz <= 0.0 or args.lowpass_hz >= SAMPLE_RATE / 2:
                        raise ValueError("--lowpass-hz must be between 0 and 12 kHz")
                    coefficients = butter(
                        4,
                        float(args.lowpass_hz),
                        btype="lowpass",
                        fs=SAMPLE_RATE,
                        output="sos",
                    )
                    waveform = sosfiltfilt(
                        coefficients, waveform
                    ).astype(np.float32)
                if args.high_shelf_cutoff_hz is not None:
                    if (
                        args.high_shelf_cutoff_hz <= 0.0
                        or args.high_shelf_cutoff_hz >= SAMPLE_RATE / 2
                    ):
                        raise ValueError(
                            "--high-shelf-cutoff-hz must be between 0 and 12 kHz"
                        )
                    if not 0.0 <= args.high_shelf_gain <= 1.5:
                        raise ValueError(
                            "--high-shelf-gain must be between 0 and 1.5"
                        )
                    shelf_coefficients = butter(
                        2,
                        float(args.high_shelf_cutoff_hz),
                        btype="lowpass",
                        fs=SAMPLE_RATE,
                        output="sos",
                    )
                    low_band = sosfiltfilt(
                        shelf_coefficients, waveform
                    ).astype(np.float32)
                    waveform = (
                        low_band
                        + float(args.high_shelf_gain) * (waveform - low_band)
                    ).astype(np.float32)
                hypothesis = transcribe(asr, waveform)
                entry = {
                    **record,
                    "duration": duration_summary,
                    "asr": {
                        "transcript": hypothesis,
                        **text_metrics(row["text"], hypothesis),
                    },
                }
                if args.keep_audio:
                    audio_dir = output_dir / "audio" / mode
                    audio_dir.mkdir(parents=True, exist_ok=True)
                    audio_path = audio_dir / f"{row['row_id']}.wav"
                    sf.write(audio_path, waveform, SAMPLE_RATE, subtype="PCM_16")
                    entry["audio"] = str(audio_path.resolve())
                results[mode].append(entry)
        except Exception as exc:  # noqa: BLE001 - keep evaluating other rows
            for mode in args.modes:
                results[mode].append({**record, "error": repr(exc)})
        print(
            f"[{row_index}/{len(pack_rows)}] {row['row_id']} "
            + " ".join(
                f"{mode}="
                + (
                    f"{results[mode][-1]['asr']['cer']:.3f}"
                    if "asr" in results[mode][-1]
                    else "ERR"
                )
                for mode in args.modes
            ),
            flush=True,
        )

    report = {
        "schema": "cantonese-e12-full-stack-evaluation/1",
        "pack_dir": str(args.pack_dir.resolve()),
        "duration_checkpoint": str(args.duration_checkpoint.resolve()),
        "acoustic_checkpoint": str(args.acoustic_checkpoint.resolve()),
        "decoder_checkpoint": str(decoder_path.resolve()),
        "decoder_backend": args.decoder_backend,
        "mel_calibration_json": (
            str(args.mel_calibration_json.resolve())
            if args.mel_calibration_json is not None
            else None
        ),
        "lowpass_hz": args.lowpass_hz,
        "high_shelf_cutoff_hz": args.high_shelf_cutoff_hz,
        "high_shelf_gain": args.high_shelf_gain,
        "phase_iterations": args.phase_iterations,
        "phase_smoothing": args.phase_smoothing,
        "asr_model": str(args.asr_model.resolve()),
        "device": str(device),
        "asr_device": str(asr_device),
        "seconds": time.perf_counter() - started,
        "summary": {
            mode: aggregate(results[mode]) for mode in args.modes
        },
        "results": results,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
