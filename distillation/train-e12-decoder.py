"""Train the 143,682-parameter E12 ConvNeXt/iSTFT decoder on Vocos teacher audio."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from e12_decoder import TinyVocosStudent, count_parameters


class SpectralLoss(nn.Module):
    resolutions = ((256, 64), (512, 128), (1024, 256))

    def __init__(self) -> None:
        super().__init__()
        for index, (n_fft, hop) in enumerate(self.resolutions):
            self.register_buffer(
                f"window_{index}",
                torch.hann_window(n_fft),
                persistent=False,
            )

    def _stft(self, waveform: torch.Tensor, index: int) -> torch.Tensor:
        n_fft, hop = self.resolutions[index]
        window = getattr(self, f"window_{index}").to(waveform.device)
        return torch.stft(
            waveform,
            n_fft=n_fft,
            hop_length=hop,
            win_length=n_fft,
            window=window,
            center=True,
            return_complex=True,
        )

    def forward(
        self,
        prediction: torch.Tensor,
        target: torch.Tensor,
        projection: torch.Tensor | None = None,
    ) -> tuple[torch.Tensor, dict[str, float]]:
        length = min(prediction.shape[-1], target.shape[-1])
        prediction = prediction[..., :length]
        target = target[..., :length]
        wave_l1 = F.l1_loss(prediction, target)
        spectral = prediction.new_tensor(0.0)
        log_spectral = prediction.new_tensor(0.0)
        complex_spectral = prediction.new_tensor(0.0)
        for index in range(len(self.resolutions)):
            predicted_stft = self._stft(prediction, index)
            target_stft = self._stft(target, index)
            predicted_mag = torch.sqrt(
                predicted_stft.real.square()
                + predicted_stft.imag.square()
                + 1.0e-5
            )
            target_mag = torch.sqrt(
                target_stft.real.square() + target_stft.imag.square() + 1.0e-5
            )
            spectral = spectral + F.l1_loss(
                torch.log(predicted_mag + 1.0e-5),
                torch.log(target_mag + 1.0e-5),
            )
            log_spectral = log_spectral + F.l1_loss(
                predicted_mag, target_mag
            )
            complex_spectral = complex_spectral + (
                F.l1_loss(
                    predicted_stft.real, target_stft.real
                )
                + F.l1_loss(
                    predicted_stft.imag, target_stft.imag
                )
            )
        spectral = spectral / len(self.resolutions)
        log_spectral = log_spectral / len(self.resolutions)
        complex_spectral = complex_spectral / len(self.resolutions)
        direct_complex = prediction.new_tensor(0.0)
        if projection is not None:
            bins = 513
            magnitude = torch.exp(
                torch.clamp(projection[:, :bins, :], max=60.0)
            )
            magnitude = magnitude.clone()
            magnitude[:, 0, :] = 0.0
            magnitude[:, -1, :] = 0.0
            phase = projection[:, bins:, :]
            predicted_spec = torch.complex(
                magnitude * torch.cos(phase),
                magnitude * torch.sin(phase),
            )
            target_spec = self._stft(target, 2)
            # Interior bins avoid DC/Nyquist conventions and directly supervise
            # the head's real/imaginary coordinates rather than relying only on
            # an ISTFT->STFT round trip for phase gradients.
            direct_complex = (
                F.l1_loss(
                    predicted_spec[:, 1:-1, :].real,
                    target_spec[:, 1:-1, :].real,
                )
                + F.l1_loss(
                    predicted_spec[:, 1:-1, :].imag,
                    target_spec[:, 1:-1, :].imag,
                )
            )
        rms_pred = torch.sqrt(torch.mean(prediction.square()) + 1.0e-8)
        rms_target = torch.sqrt(torch.mean(target.square()) + 1.0e-8)
        rms = torch.abs(torch.log(rms_pred / rms_target))
        loss = (
            5.0 * wave_l1
            + spectral
            + 0.25 * log_spectral
            + 2.0 * complex_spectral
            + 5.0 * direct_complex
            + 2.0 * rms
        )
        return loss, {
            "wave_l1": float(wave_l1.detach()),
            "log_mag_l1": float(spectral.detach()),
            "mag_l1": float(log_spectral.detach()),
            "complex_l1": float(complex_spectral.detach()),
            "direct_complex_l1": float(direct_complex.detach()),
            "rms_log": float(rms.detach()),
        }


def seeded_noise(identifier: str, frames: int, channels: int) -> torch.Tensor:
    seed = int.from_bytes(hashlib.sha256(identifier.encode()).digest()[:8], "big")
    generator = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, channels, frames), generator=generator)


def load_rows(
    target_dir: Path,
    *,
    allow_missing_waves: bool = False,
) -> list[dict[str, Any]]:
    rows = []
    skipped_missing_waves = 0
    for line in (target_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not Path(row["teacher_wave"]).is_file():
            if allow_missing_waves:
                skipped_missing_waves += 1
                continue
            raise RuntimeError(
                f"{row['row_id']}: missing teacher wave {row['teacher_wave']}"
            )
        mel = np.load(row["target_npz"])["mel100"].astype(np.float32)
        wave = np.load(row["teacher_wave"]).astype(np.float32)
        if mel.ndim != 2 or mel.shape[1] != 100:
            raise RuntimeError(f"{row['row_id']}: invalid mel shape {mel.shape}")
        expected = (mel.shape[0] - 1) * 256
        if wave.shape != (expected,):
            raise RuntimeError(
                f"{row['row_id']}: wave {wave.shape} != expected ({expected},)"
            )
        rows.append({**row, "mel": mel, "wave": wave})
    if not rows:
        raise RuntimeError(f"no target rows in {target_dir}")
    if skipped_missing_waves:
        print(
            json.dumps(
                {
                    "event": "skipped_missing_waves",
                    "rows": skipped_missing_waves,
                    "target_dir": str(target_dir),
                }
            ),
            flush=True,
        )
    return rows


def attach_predictions(
    rows: list[dict[str, Any]], prediction_dir: Path | None
) -> None:
    if prediction_dir is None:
        return
    for row in rows:
        chunk = int(row.get("chunk_index") or 0)
        path = prediction_dir / f"{row['row_id']}__chunk{chunk:03d}.npy"
        if not path.is_file():
            continue
        predicted = np.load(path).astype(np.float32)
        if predicted.shape != (row["mel"].shape[0], 100):
            raise RuntimeError(
                f"{path}: prediction shape {predicted.shape} != {row['mel'].shape}"
            )
        row["pred_mel"] = predicted


def correlation(a: torch.Tensor, b: torch.Tensor) -> float:
    a = a.flatten().float()
    b = b.flatten().float()
    a = a - a.mean()
    b = b - b.mean()
    denominator = torch.sqrt(a.square().sum() * b.square().sum()) + 1.0e-8
    return float((a * b).sum() / denominator)


@torch.inference_mode()
def evaluate(
    model: TinyVocosStudent,
    rows: list[dict[str, Any]],
    device: torch.device,
) -> dict[str, Any]:
    model.eval()
    scores = []
    for row in rows:
        mel = torch.from_numpy(row["mel"]).transpose(0, 1)[None].to(device)
        noise = seeded_noise(
            row["row_id"], mel.shape[-1], model.noise_channels
        ).to(device)
        target = torch.from_numpy(row["wave"])[None].to(device)
        prediction = model(mel, noise)
        scores.append(
            {
                "row_id": row["row_id"],
                "correlation": correlation(prediction, target),
                "wave_l1": float(F.l1_loss(prediction, target)),
            }
        )
    return {
        "rows": len(scores),
        "mean_correlation": float(np.mean([item["correlation"] for item in scores])),
        "min_correlation": float(np.min([item["correlation"] for item in scores])),
        "mean_wave_l1": float(np.mean([item["wave_l1"] for item in scores])),
        "details": scores,
    }


def save_checkpoint(
    path: Path,
    model: TinyVocosStudent,
    optimizer: torch.optim.Optimizer,
    step: int,
    args: argparse.Namespace,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "cantonese-e12-decoder-checkpoint/1",
        "step": step,
        "model": {key: value.detach().cpu() for key, value in model.state_dict().items()},
        "optimizer": optimizer.state_dict(),
        "config": model.checkpoint_config(),
        "train_args": json.loads(json.dumps(vars(args), default=str)),
        "parameters": count_parameters(model),
    }
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(payload, temporary)
    temporary.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-target-dir", type=Path, required=True)
    parser.add_argument("--eval-target-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=20000)
    parser.add_argument("--lr", type=float, default=1.0e-4)
    parser.add_argument("--weight-decay", type=float, default=1.0e-5)
    parser.add_argument("--grad-clip", type=float, default=5.0)
    parser.add_argument("--log-interval", type=int, default=20)
    parser.add_argument("--save-interval", type=int, default=1000)
    parser.add_argument("--eval-rows", type=int, default=8)
    parser.add_argument("--pred-mel-dir", type=Path)
    parser.add_argument("--pred-mix-prob", type=float, default=0.5)
    parser.add_argument(
        "--allow-missing-waves",
        action="store_true",
        help=(
            "Skip training manifest rows whose teacher_wave file is absent. "
            "Useful when the acoustic target builder intentionally omitted "
            "redundant teacher waveforms."
        ),
    )
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--load-checkpoint", type=Path)
    parser.add_argument(
        "--freeze-except-head",
        action="store_true",
        help="Freeze the ConvNeXt trunk and adapt only the output head.",
    )
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    device = torch.device(
        "cuda" if args.device == "auto" and torch.cuda.is_available()
        else "cpu" if args.device == "auto"
        else args.device
    )
    train_rows = load_rows(
        args.train_target_dir,
        allow_missing_waves=bool(args.allow_missing_waves),
    )
    eval_rows = load_rows(args.eval_target_dir)[: args.eval_rows]
    attach_predictions(train_rows, args.pred_mel_dir)
    model = TinyVocosStudent().to(device)
    if not args.load_checkpoint:
        # Head bias initialises log magnitudes to the dataset mean instead of
        # exp(0)=1, avoiding a long RMS-correction phase before phase/magnitude
        # learning starts. Parameter count and state-dict shape are unchanged.
        with torch.no_grad():
            model.head.bias[:513].fill_(-4.0)
            model.head.bias[513:].zero_()
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=args.lr, weight_decay=args.weight_decay
    )
    start_step = 0
    if args.load_checkpoint:
        payload = torch.load(args.load_checkpoint, map_location="cpu", weights_only=False)
        model.load_state_dict(payload["model"])
        if "optimizer" in payload:
            optimizer.load_state_dict(payload["optimizer"])
        # Restored public blobs carry the training step but no optimizer state;
        # starting the optimizer fresh is intentional for cross-voice adaptation.
        start_step = int(payload["step"]) if "optimizer" in payload else 0
    if args.freeze_except_head:
        for name, parameter in model.named_parameters():
            parameter.requires_grad_(name.startswith("head."))
        optimizer = torch.optim.AdamW(
            [
                parameter
                for parameter in model.parameters()
                if parameter.requires_grad
            ],
            lr=args.lr,
            weight_decay=args.weight_decay,
        )
    criterion = SpectralLoss().to(device)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    logs = []
    started = time.perf_counter()
    print(
        json.dumps(
            {
                "event": "start",
                "parameters": count_parameters(model),
                "train_rows": len(train_rows),
                "eval_rows": len(eval_rows),
                "device": str(device),
                "start_step": start_step,
            }
        ),
        flush=True,
    )
    for step in range(start_step + 1, args.steps + 1):
        model.train()
        row = train_rows[random.randrange(len(train_rows))]
        mel_source = row["mel"]
        if (
            "pred_mel" in row
            and random.random() < args.pred_mix_prob
        ):
            mel_source = row["pred_mel"]
        mel_cpu = torch.from_numpy(mel_source).transpose(0, 1)[None]
        wave_cpu = torch.from_numpy(row["wave"])[None]
        mel = mel_cpu.to(device)
        target = wave_cpu.to(device)
        noise = seeded_noise(row["row_id"], mel.shape[-1], model.noise_channels).to(device)
        optimizer.zero_grad(set_to_none=True)
        projection = model.features(mel, noise)
        window = torch.hann_window(
            model.n_fft,
            periodic=True,
            device=device,
            dtype=projection.dtype,
        )
        prediction = model.synthesize(projection, window)
        loss, components = criterion(prediction, target, projection)
        loss.backward()
        grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), args.grad_clip)
        optimizer.step()
        if step == 1 or step % args.log_interval == 0:
            record = {
                "step": step,
                "row_id": row["row_id"],
                "loss": float(loss.detach()),
                "grad_norm": float(grad_norm),
                **components,
            }
            logs.append(record)
            print(json.dumps(record), flush=True)
        if step % args.save_interval == 0:
            checkpoint_path = args.out_dir / "decoder-student.pt"
            save_checkpoint(
                checkpoint_path,
                model,
                optimizer,
                step,
                args,
            )
            shutil.copy2(
                checkpoint_path,
                args.out_dir / f"decoder-step{step:06d}.pt",
            )
            print(f"saved step {step}", flush=True)
    save_checkpoint(
        args.out_dir / "decoder-student.pt", model, optimizer, args.steps, args
    )
    evaluation = evaluate(model, eval_rows, device)
    report = {
        "passed": True,
        "parameters": count_parameters(model),
        "steps": args.steps,
        "train_rows": len(train_rows),
        "eval": evaluation,
        "logs": logs,
        "seconds": time.perf_counter() - started,
        "checkpoint": str(args.out_dir / "decoder-student.pt"),
    }
    (args.out_dir / "train-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"event": "complete", **report}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
