"""Measure oracle-duration waveform fidelity of an acoustic+decoder pair."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from torch.nn import functional as F

from e12_decoder import TinyVocosStudent


HERE = Path(__file__).resolve().parent


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_decoder(path: Path, device: torch.device) -> TinyVocosStudent:
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]
    model = TinyVocosStudent(
        n_mels=config["n_mels"],
        dim=config["width"],
        num_layers=config["num_layers"],
        expand=config["expand"],
        n_fft=config["n_fft"],
        noise_channels=config["noise_channels"],
    )
    model.load_state_dict(payload["model"])
    return model.eval().to(device)


def seeded_noise(identifier: str, frames: int, channels: int) -> torch.Tensor:
    import hashlib

    seed = int.from_bytes(hashlib.sha256(identifier.encode()).digest()[:8], "big")
    generator = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, channels, frames), generator=generator)


def frame_cosine(predicted: torch.Tensor, target: torch.Tensor) -> float:
    predicted = predicted - predicted.mean(dim=1, keepdim=True)
    target = target - target.mean(dim=1, keepdim=True)
    numerator = (predicted * target).sum(dim=1)
    denominator = (
        torch.sqrt(predicted.square().sum(dim=1))
        * torch.sqrt(target.square().sum(dim=1))
        + 1.0e-8
    )
    return float((numerator / denominator).mean())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", type=Path, required=True)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--decoder-checkpoint", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    device = torch.device(
        "cuda"
        if args.device == "auto" and torch.cuda.is_available()
        else "cpu"
        if args.device == "auto"
        else args.device
    )
    acoustic_module = import_file(
        "wave_quality_acoustic",
        HERE / "reference-train_latent.py",
    )
    calibration_module = import_file(
        "wave_quality_loss",
        HERE / "calibrate-acoustic-wave.py",
    )
    acoustic, acoustic_config = acoustic_module.load_model_from_checkpoint(
        args.acoustic_checkpoint,
        device,
    )
    acoustic.eval()
    decoder = load_decoder(args.decoder_checkpoint, device)
    criterion = calibration_module.WaveLoss(device)
    target_index = {}
    for line in (
        args.target_dir / "manifest.jsonl"
    ).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            target_index[(row["row_id"], int(row.get("chunk_index") or 0))] = row
    rows = json.loads((args.pack_dir / "rows.json").read_text(encoding="utf-8"))
    if args.limit is not None:
        rows = rows[: args.limit]
    details = []
    for index, row in enumerate(rows, 1):
        tensors = np.load(row["chunks"][0]["tensor_npz"])
        token_ids = tensors["phoneme_ids"].astype(np.int64)
        durations = np.rint(tensors["w_ceil"]).astype(np.int64)
        target_row = target_index[(row["row_id"], 0)]
        target_mel_np = np.load(target_row["target_npz"])["mel100"].astype(
            np.float32
        )
        target_wave_np = np.load(target_row["teacher_wave"]).astype(np.float32)
        frames = int(durations.sum())
        sample = SimpleNamespace(
            row_id=row["row_id"],
            chunk_index=0,
            phoneme_ids=token_ids,
            durations=durations,
            target=np.zeros((frames, int(acoustic_config["out_channels"])), dtype=np.float32),
        )
        with torch.inference_mode():
            features = acoustic_module.expand_features(sample, device)
            predicted_mel = acoustic_module.predict_latent_tensor(acoustic, features)
            mel_input = predicted_mel.transpose(0, 1)[None].to(dtype=torch.float32)
            noise = seeded_noise(
                row["row_id"],
                mel_input.shape[-1],
                decoder.noise_channels,
            ).to(device)
            predicted_wave = decoder(mel_input, noise)
            target_wave = torch.from_numpy(target_wave_np)[None].to(device)
            wave_loss, components = criterion(predicted_wave, target_wave)
            target_mel = torch.from_numpy(target_mel_np).to(device)
            mel_l1 = float(F.l1_loss(predicted_mel, target_mel))
            centered_cosine = frame_cosine(predicted_mel, target_mel)
        details.append(
            {
                "row_id": row["row_id"],
                "wave_loss": float(wave_loss),
                "mel_l1": mel_l1,
                "frame_centered_cosine": centered_cosine,
                **components,
            }
        )
        print(f"[{index}/{len(rows)}] {row['row_id']}", flush=True)

    def mean(key: str) -> float:
        return float(np.mean([row[key] for row in details]))

    report = {
        "schema": "cantonese-e12-wave-quality/1",
        "pack_dir": str(args.pack_dir.resolve()),
        "target_dir": str(args.target_dir.resolve()),
        "acoustic_checkpoint": str(args.acoustic_checkpoint.resolve()),
        "decoder_checkpoint": str(args.decoder_checkpoint.resolve()),
        "summary": {
            "rows": len(details),
            "wave_loss": mean("wave_loss"),
            "wave_l1": mean("wave_l1"),
            "log_mag_l1": mean("log_mag_l1"),
            "complex_l1": mean("complex_l1"),
            "mel_l1": mean("mel_l1"),
            "frame_centered_cosine": mean("frame_centered_cosine"),
        },
        "details": details,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
