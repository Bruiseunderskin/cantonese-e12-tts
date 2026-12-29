"""Fine-tune acoustic mel predictions through the frozen E12 waveform decoder."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import shutil
import sys
import time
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


def noise_for(row_id: str, frames: int) -> torch.Tensor:
    seed = int.from_bytes(hashlib.sha256(row_id.encode()).digest()[:8], "big")
    generator = torch.Generator().manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, 4, frames), generator=generator)


class WaveLoss:
    resolutions = ((256, 64), (512, 128), (1024, 256))

    def __init__(self, device: torch.device) -> None:
        self.windows = [
            torch.hann_window(n_fft, device=device) for n_fft, _ in self.resolutions
        ]

    def __call__(self, prediction: torch.Tensor, target: torch.Tensor):
        length = min(prediction.shape[-1], target.shape[-1])
        prediction, target = prediction[..., :length], target[..., :length]
        wave_l1 = F.l1_loss(prediction, target)
        spectral = prediction.new_tensor(0.0)
        complex_loss = prediction.new_tensor(0.0)
        for window, (n_fft, hop) in zip(self.windows, self.resolutions):
            pred_spec = torch.stft(
                prediction, n_fft=n_fft, hop_length=hop, win_length=n_fft,
                window=window, center=True, return_complex=True,
            )
            target_spec = torch.stft(
                target, n_fft=n_fft, hop_length=hop, win_length=n_fft,
                window=window, center=True, return_complex=True,
            )
            pred_mag = torch.sqrt(pred_spec.real.square() + pred_spec.imag.square() + 1e-5)
            target_mag = torch.sqrt(target_spec.real.square() + target_spec.imag.square() + 1e-5)
            spectral = spectral + F.l1_loss(torch.log(pred_mag + 1e-5), torch.log(target_mag + 1e-5))
            complex_loss = complex_loss + (
                F.l1_loss(pred_spec.real, target_spec.real)
                + F.l1_loss(pred_spec.imag, target_spec.imag)
            )
        spectral = spectral / len(self.resolutions)
        complex_loss = complex_loss / len(self.resolutions)
        return 5.0 * wave_l1 + spectral + 2.0 * complex_loss, {
            "wave_l1": float(wave_l1.detach()),
            "log_mag_l1": float(spectral.detach()),
            "complex_l1": float(complex_loss.detach()),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--decoder-checkpoint", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=20000)
    parser.add_argument("--lr", type=float, default=2.0e-4)
    parser.add_argument("--train-decoder", action="store_true")
    parser.add_argument(
        "--qat",
        choices=("off", "c-int8"),
        default="off",
    )
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    args = parser.parse_args()
    device = torch.device(
        "cuda" if args.device == "auto" and torch.cuda.is_available()
        else "cpu" if args.device == "auto" else args.device
    )
    acoustic_mod = import_file("cal_acoustic", HERE / "reference-train_latent.py")
    acoustic, config = acoustic_mod.load_model_from_checkpoint(
        args.acoustic_checkpoint, device
    )
    acoustic.train()
    if args.qat == "c-int8":
        acoustic_mod.qat_ste.enable_dense_conv1d_qat(acoustic)
        config["qat"] = {
            "scheme": "c-int8",
            "weights": "per-output-channel symmetric int8, round-half-even",
            "activations": "per-output-column window int8, round-half-away",
        }
    decoder_payload = torch.load(
        args.decoder_checkpoint, map_location="cpu", weights_only=False
    )
    decoder_config = decoder_payload["config"]
    decoder = TinyVocosStudent(
        n_mels=decoder_config["n_mels"],
        dim=decoder_config["width"],
        num_layers=decoder_config["num_layers"],
        expand=decoder_config["expand"],
        n_fft=decoder_config["n_fft"],
        noise_channels=decoder_config["noise_channels"],
    )
    decoder.load_state_dict(decoder_payload["model"])
    decoder.eval().to(device)
    for parameter in decoder.parameters():
        parameter.requires_grad_(args.train_decoder)

    target_index = {}
    for line in (args.target_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            target_index[(row["row_id"], int(row.get("chunk_index") or 0))] = row
    rows = []
    for row in json.loads(
        (args.target_dir.parent.parent / "packs" / args.target_dir.name / "rows.json").read_text(
            encoding="utf-8"
        )
    ):
        chunk = row["chunks"][0]
        tensors = np.load(chunk["tensor_npz"])
        target_row = target_index[(row["row_id"], 0)]
        target_mel = np.load(target_row["target_npz"])["mel100"].astype("float32")
        teacher_wave = np.load(target_row["teacher_wave"]).astype("float32")
        rows.append(
            {
                "id": row["row_id"],
                "tokens": torch.tensor(tensors["phoneme_ids"], dtype=torch.long),
                "durations": torch.tensor(np.rint(tensors["w_ceil"]), dtype=torch.long),
                "target_np": target_mel,
                "target_wave": torch.from_numpy(teacher_wave),
            }
        )
    trainable = list(acoustic.parameters())
    if args.train_decoder:
        trainable += list(decoder.parameters())
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=1e-5)
    criterion = WaveLoss(device)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    for step in range(1, args.steps + 1):
        row = rows[random.randrange(len(rows))]
        durations = row["durations"].to(device)
        target_mel = torch.from_numpy(row["target_np"]).to(device)
        sample = SimpleNamespace(
            row_id=row["id"],
            chunk_index=0,
            phoneme_ids=row["tokens"].numpy(),
            durations=durations.cpu().numpy(),
            target=np.zeros(tuple(target_mel.shape), dtype=np.float32),
        )
        features = acoustic_mod.expand_features(sample, device)
        predicted_mel = acoustic_mod.predict_latent_tensor(acoustic, features)
        mel_input = predicted_mel.transpose(0, 1)[None]
        noise = noise_for(row["id"], predicted_mel.shape[0]).to(device)
        predicted_wave = decoder(mel_input, noise)
        target_wave = row["target_wave"][None].to(device)
        wave_loss, components = criterion(predicted_wave, target_wave)
        mel_loss = F.l1_loss(predicted_mel, target_mel)
        loss = wave_loss + 0.1 * mel_loss
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        grad = torch.nn.utils.clip_grad_norm_(acoustic.parameters(), 5.0)
        optimizer.step()
        if step == 1 or step % 1000 == 0:
            print(
                json.dumps(
                    {
                        "step": step,
                        "loss": float(loss.detach()),
                        "mel_l1": float(mel_loss.detach()),
                        "grad_norm": float(grad),
                        **components,
                    }
                ),
                flush=True,
            )
        if step % 5000 == 0:
            torch.save(
                {
                    "model_state_dict": acoustic.state_dict(),
                    "config": config,
                    "step": step,
                    "calibration": {
                        "decoder_checkpoint": str(args.decoder_checkpoint),
                        "steps": step,
                    },
                },
                args.out_dir / "latent-student.pt",
            )
            shutil.copy2(
                args.out_dir / "latent-student.pt",
                args.out_dir / f"latent-step{step:06d}.pt",
            )
            if args.train_decoder:
                torch.save(
                    {
                        "schema": "cantonese-e12-decoder-checkpoint/1",
                        "step": step,
                        "model": decoder.state_dict(),
                        "config": decoder.checkpoint_config(),
                        "calibration": {
                            "acoustic_checkpoint": str(args.acoustic_checkpoint),
                            "steps": step,
                        },
                    },
                    args.out_dir / "decoder-student.pt",
                )
    torch.save(
        {
            "model_state_dict": acoustic.state_dict(),
            "config": config,
            "step": args.steps,
            "calibration": {
                "decoder_checkpoint": str(args.decoder_checkpoint),
                "steps": args.steps,
            },
        },
        args.out_dir / "latent-student.pt",
    )
    if args.train_decoder:
        torch.save(
            {
                "schema": "cantonese-e12-decoder-checkpoint/1",
                "step": args.steps,
                "model": decoder.state_dict(),
                "config": decoder.checkpoint_config(),
                "calibration": {
                    "acoustic_checkpoint": str(args.acoustic_checkpoint),
                    "steps": args.steps,
                },
            },
            args.out_dir / "decoder-student.pt",
        )
    print(json.dumps({"complete": True, "seconds": time.perf_counter() - started}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
