"""Render Cantonese E12 checkpoints through the host float stack."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile as sf
import torch
from scipy.signal import butter, sosfiltfilt
from vocos import Vocos

from cantonese_frontend import CantoneseFrontend
from e12_runtime import (
    expand_features,
    load_acoustic_checkpoint,
    load_decoder_checkpoint,
    load_duration_checkpoint,
    predict_durations,
    predict_latent_tensor,
)


HERE = Path(__file__).resolve().parent


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def seeded_noise(identifier: str, frames: int) -> torch.Tensor:
    seed = int.from_bytes(hashlib.sha256(identifier.encode()).digest()[:8], "big")
    generator = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, 4, frames), generator=generator)


class HostRenderer:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.device = torch.device(
            "cuda"
            if args.device == "auto" and torch.cuda.is_available()
            else "cpu"
            if args.device == "auto"
            else args.device
        )
        started = time.perf_counter()
        torch.set_num_threads(min(8, torch.get_num_threads()))
        self.frontend = CantoneseFrontend()
        self.duration_model, self.duration_cfg = (
            load_duration_checkpoint(
                args.duration_checkpoint, self.device
            )
        )
        self.acoustic_model, self.acoustic_cfg = (
            load_acoustic_checkpoint(
                args.acoustic_checkpoint, self.device
            )
        )
        self.decoder_backend = args.decoder_backend
        if args.decoder_backend == "vocos":
            decoder = Vocos.from_hparams(str(args.vocos_dir / "config.yaml"))
            state = torch.load(
                args.vocos_dir / "pytorch_model.bin",
                map_location="cpu",
                weights_only=True,
            )
            decoder.load_state_dict(state)
            self.decoder = decoder.eval().to(self.device)
        else:
            self.decoder, _ = load_decoder_checkpoint(
                args.decoder_checkpoint, self.device
            )
        self.load_ms = round((time.perf_counter() - started) * 1000)
        self.lowpass = None
        if args.lowpass_hz is not None:
            if args.lowpass_hz <= 0.0 or args.lowpass_hz >= 12000.0:
                raise ValueError("--lowpass-hz must be between 0 and 12 kHz")
            self.lowpass = butter(
                4,
                float(args.lowpass_hz),
                btype="lowpass",
                fs=24000,
                output="sos",
            )
        self.high_shelf = None
        if args.high_shelf_cutoff_hz is not None:
            if (
                args.high_shelf_cutoff_hz <= 0.0
                or args.high_shelf_cutoff_hz >= 12000.0
            ):
                raise ValueError(
                    "--high-shelf-cutoff-hz must be between 0 and 12 kHz"
                )
            if not 0.0 <= args.high_shelf_gain <= 1.5:
                raise ValueError(
                    "--high-shelf-gain must be between 0 and 1.5"
                )
            self.high_shelf = butter(
                2,
                float(args.high_shelf_cutoff_hz),
                btype="lowpass",
                fs=24000,
                output="sos",
            )

    def render(
        self,
        *,
        text: str,
        seed: int,
        output: Path,
        timing_report: Path | None,
    ) -> dict:
        started = time.perf_counter()
        tokenized = self.frontend.tokenize(text)
        render_started = time.perf_counter()
        tokens = torch.tensor(
            tokenized.token_ids, dtype=torch.long, device=self.device
        )[None]
        mask = torch.ones_like(tokens, dtype=torch.bool)
        with torch.inference_mode():
            durations = predict_durations(
                self.duration_model,
                tokens,
                mask,
                max_duration=int(self.duration_cfg["max_duration"]),
                length_scale=self.args.duration_length_scale,
            )[0].cpu().numpy().astype("int64")
            sample = SimpleNamespace(
                row_id=f"text-{seed}",
                chunk_index=0,
                phoneme_ids=tokens[0].cpu().numpy().astype("int64"),
                durations=durations,
                target=torch.zeros((int(durations.sum()), 100), dtype=torch.float32),
            )
            features = expand_features(sample, self.device)
            mel = predict_latent_tensor(
                self.acoustic_model, features
            )
            mel_cpu = torch.as_tensor(mel)
            mel_input = mel_cpu.transpose(0, 1)[None].to(self.device)
            if self.decoder_backend == "vocos":
                waveform = self.decoder.decode(mel_input)[0].cpu()
            else:
                noise = seeded_noise(
                    f"{tokenized.normalized_text}:{seed}", mel_cpu.shape[0]
                ).to(self.device)
                waveform = self.decoder(mel_input, noise)[0].cpu()
            if self.lowpass is not None:
                waveform = torch.from_numpy(
                    sosfiltfilt(
                        self.lowpass, waveform.numpy()
                    ).astype(np.float32)
                )
            if self.high_shelf is not None:
                waveform_np = waveform.numpy()
                low_band = sosfiltfilt(
                    self.high_shelf, waveform_np
                ).astype(np.float32)
                waveform = torch.from_numpy(
                    low_band
                    + self.args.high_shelf_gain
                    * (waveform_np - low_band)
                )
        render_ms = round((time.perf_counter() - render_started) * 1000)
        audio_seconds = waveform.numel() / 24000
        output.parent.mkdir(parents=True, exist_ok=True)
        sf.write(output, waveform.numpy(), 24000, subtype="PCM_16")
        report = {
            "schema": "cantonese-e12-host-render/1",
            "text": text,
            "normalized_text": tokenized.normalized_text,
            "token_count": len(tokenized.token_ids),
            "frames": int(mel_cpu.shape[0]),
            "samples": int(waveform.numel()),
            "audio_seconds": float(audio_seconds),
            "load_ms": self.load_ms,
            "render_ms": render_ms,
            "render_rtf": render_ms / max(audio_seconds * 1000.0, 1.0e-9),
            "wall_ms": round((time.perf_counter() - started) * 1000),
            "engine": "cantonese-e12-nano-host",
            "backend": self.device.type,
            "parity": "float-reference",
            "duration_checkpoint": str(self.args.duration_checkpoint),
            "acoustic_checkpoint": str(self.args.acoustic_checkpoint),
            "decoder_backend": self.decoder_backend,
            "decoder_checkpoint": (
                str(self.args.vocos_dir)
                if self.decoder_backend == "vocos"
                else str(self.args.decoder_checkpoint)
            ),
            "duration_length_scale": self.args.duration_length_scale,
            "lowpass_hz": self.args.lowpass_hz,
            "high_shelf_cutoff_hz": self.args.high_shelf_cutoff_hz,
            "high_shelf_gain": self.args.high_shelf_gain,
            "rtf": (time.perf_counter() - started)
            / max(audio_seconds, 1.0e-9),
        }
        if timing_report is not None:
            timing_report.parent.mkdir(parents=True, exist_ok=True)
            timing_report.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--text")
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--timing-report", type=Path)
    parser.add_argument("--duration-checkpoint", type=Path, required=True)
    parser.add_argument("--acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--decoder-checkpoint", type=Path, required=True)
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
    parser.add_argument("--duration-length-scale", type=float, default=1.0)
    parser.add_argument("--lowpass-hz", type=float)
    parser.add_argument("--high-shelf-cutoff-hz", type=float)
    parser.add_argument("--high-shelf-gain", type=float, default=1.0)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument(
        "--device", choices=("auto", "cpu", "cuda"), default="auto"
    )
    args = parser.parse_args()
    if not args.worker and (not args.text or args.out is None):
        parser.error("--text and --out are required unless --worker is used")
    return args


def main() -> int:
    args = parse_args()
    renderer = HostRenderer(args)
    if not args.worker:
        report = renderer.render(
            text=args.text,
            seed=args.seed,
            output=args.out,
            timing_report=args.timing_report,
        )
        print(json.dumps(report, ensure_ascii=False), flush=True)
        return 0

    print(
        json.dumps(
            {
                "event": "ready",
                "backend": renderer.device.type,
                "load_ms": renderer.load_ms,
            }
        ),
        flush=True,
    )
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            report = renderer.render(
                text=str(request["text"]),
                seed=int(request.get("seed", args.seed)),
                output=Path(request["output"]),
                timing_report=(
                    Path(request["timing"])
                    if request.get("timing")
                    else None
                ),
            )
            print(
                json.dumps(
                    {"ok": True, "report": report},
                    ensure_ascii=False,
                ),
                flush=True,
            )
        except Exception as exc:  # keep the worker alive after request errors
            print(
                json.dumps(
                    {"ok": False, "error": repr(exc)},
                    ensure_ascii=False,
                ),
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
