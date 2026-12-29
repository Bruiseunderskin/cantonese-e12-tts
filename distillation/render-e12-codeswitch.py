"""Render Cantonese-English mixed text with dual E12 fronts and a shared decoder."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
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
from en_us_e12_frontend import EnglishE12Frontend


HERE = Path(__file__).resolve().parent
LATIN_RUN = re.compile(
    r"[A-Za-z][A-Za-z0-9+#.'-]*(?:\s+[A-Za-z][A-Za-z0-9+#.'-]*)*"
)


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def seeded_noise(identifier: str, frames: int, channels: int = 4) -> torch.Tensor:
    seed = int.from_bytes(hashlib.sha256(identifier.encode()).digest()[:8], "big")
    generator = torch.Generator(device="cpu").manual_seed(seed & 0x7FFFFFFFFFFFFFFF)
    return torch.randn((1, channels, frames), generator=generator)


def split_language_spans(text: str) -> list[tuple[str, str]]:
    spans: list[tuple[str, str]] = []
    cursor = 0
    for match in LATIN_RUN.finditer(text):
        if match.start() > cursor:
            part = text[cursor : match.start()].strip()
            if part:
                spans.append(("yue", part))
        english = match.group(0).strip()
        if english:
            spans.append(("en", english))
        cursor = match.end()
    if cursor < len(text):
        part = text[cursor:].strip()
        if part:
            spans.append(("yue", part))
    return spans


def fade_edges(audio: np.ndarray, sample_rate: int = 24000) -> np.ndarray:
    audio = audio.astype(np.float32, copy=True)
    fade = min(int(round(0.008 * sample_rate)), len(audio) // 2)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        audio[:fade] *= ramp
        audio[-fade:] *= ramp[::-1]
    return audio


class MixedRenderer:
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
        self.yue_frontend = CantoneseFrontend()
        self.en_frontend = EnglishE12Frontend()
        self.yue_duration, self.yue_duration_cfg = (
            load_duration_checkpoint(
                args.yue_duration_checkpoint, self.device
            )
        )
        self.en_duration, self.en_duration_cfg = (
            load_duration_checkpoint(
                args.en_duration_checkpoint, self.device
            )
        )
        self.yue_acoustic, _ = load_acoustic_checkpoint(
            args.yue_acoustic_checkpoint, self.device
        )
        self.en_acoustic, _ = load_acoustic_checkpoint(
            args.en_acoustic_checkpoint, self.device
        )
        for model in (
            self.yue_duration,
            self.en_duration,
            self.yue_acoustic,
            self.en_acoustic,
        ):
            model.eval()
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
        self.lowpass = (
            butter(
                4,
                float(args.lowpass_hz),
                btype="lowpass",
                fs=24000,
                output="sos",
            )
            if args.lowpass_hz is not None
            else None
        )
        self.high_shelf = (
            butter(
                2,
                float(args.high_shelf_cutoff_hz),
                btype="lowpass",
                fs=24000,
                output="sos",
            )
            if args.high_shelf_cutoff_hz is not None
            else None
        )

    def _render_segment(
        self,
        kind: str,
        text: str,
        seed: int,
        index: int,
    ) -> tuple[np.ndarray, dict]:
        started = time.perf_counter()
        if kind == "en":
            token_ids = self.en_frontend.tokenize(text)
            duration_model = self.en_duration
            duration_cfg = self.en_duration_cfg
            acoustic_model = self.en_acoustic
            length_scale = self.args.en_duration_length_scale
        else:
            token_ids = self.yue_frontend.tokenize(text).token_ids
            duration_model = self.yue_duration
            duration_cfg = self.yue_duration_cfg
            acoustic_model = self.yue_acoustic
            length_scale = self.args.yue_duration_length_scale
        tokens = torch.tensor(token_ids, dtype=torch.long, device=self.device)[None]
        mask = torch.ones_like(tokens, dtype=torch.bool)
        with torch.inference_mode():
            durations = predict_durations(
                duration_model,
                tokens,
                mask,
                max_duration=int(duration_cfg["max_duration"]),
                length_scale=length_scale,
            )[0].cpu().numpy().astype("int64")
            sample = SimpleNamespace(
                row_id=f"mixed-{index}",
                chunk_index=0,
                phoneme_ids=np.asarray(token_ids, dtype=np.int64),
                durations=durations,
                target=torch.zeros((int(durations.sum()), 100), dtype=torch.float32),
            )
            features = expand_features(sample, self.device)
            mel = predict_latent_tensor(
                acoustic_model, features
            )
            mel_input = mel.transpose(0, 1)[None].to(self.device)
            if self.decoder_backend == "vocos":
                waveform = self.decoder.decode(mel_input)[0].cpu().numpy()
            else:
                noise = seeded_noise(
                    f"{kind}:{text}:{seed}:{index}", mel.shape[0]
                ).to(self.device)
                waveform = (
                    self.decoder(mel_input, noise)[0].cpu().numpy()
                )
        waveform = fade_edges(waveform.astype(np.float32))
        return waveform, {
            "kind": kind,
            "text": text,
            "tokens": len(token_ids),
            "frames": int(durations.sum()),
            "audio_seconds": len(waveform) / 24000,
            "compute_ms": round((time.perf_counter() - started) * 1000),
        }

    def render(
        self,
        *,
        text: str,
        seed: int,
        output: Path,
        timing_report: Path | None,
    ) -> dict:
        started = time.perf_counter()
        spans = split_language_spans(text)
        if not spans:
            raise ValueError("empty text")
        pieces: list[np.ndarray] = []
        segment_reports: list[dict] = []
        gap = np.zeros(int(round(0.075 * 24000)), dtype=np.float32)
        for index, (kind, segment_text) in enumerate(spans):
            waveform, report = self._render_segment(
                kind, segment_text, seed, index
            )
            if pieces:
                pieces.append(gap)
            pieces.append(waveform)
            segment_reports.append(report)
        waveform = np.concatenate(pieces).astype(np.float32)
        if self.lowpass is not None:
            waveform = sosfiltfilt(self.lowpass, waveform).astype(np.float32)
        if self.high_shelf is not None:
            low_band = sosfiltfilt(
                self.high_shelf, waveform
            ).astype(np.float32)
            waveform = (
                low_band
                + self.args.high_shelf_gain * (waveform - low_band)
            ).astype(np.float32)
        render_ms = round((time.perf_counter() - started) * 1000)
        audio_seconds = len(waveform) / 24000
        output.parent.mkdir(parents=True, exist_ok=True)
        sf.write(output, waveform, 24000, subtype="PCM_16")
        report = {
            "schema": "cantonese-e12-dual-front-render/1",
            "text": text,
            "audio_seconds": audio_seconds,
            "samples": len(waveform),
            "load_ms": self.load_ms,
            "render_ms": render_ms,
            "render_rtf": render_ms / max(audio_seconds * 1000.0, 1e-9),
            "engine": "cantonese-e12-dual-front",
            "backend": self.device.type,
            "parity": "float-dual-front",
            "decoder_backend": self.decoder_backend,
            "segments": segment_reports,
            "yue_duration_checkpoint": str(
                self.args.yue_duration_checkpoint
            ),
            "yue_acoustic_checkpoint": str(
                self.args.yue_acoustic_checkpoint
            ),
            "en_duration_checkpoint": str(
                self.args.en_duration_checkpoint
            ),
            "en_acoustic_checkpoint": str(
                self.args.en_acoustic_checkpoint
            ),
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
    parser.add_argument("--yue-duration-checkpoint", type=Path, required=True)
    parser.add_argument("--yue-acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--en-duration-checkpoint", type=Path, required=True)
    parser.add_argument("--en-acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--decoder-checkpoint", type=Path, required=True)
    parser.add_argument(
        "--decoder-backend", choices=("tiny", "vocos"), default="vocos"
    )
    parser.add_argument(
        "--vocos-dir", type=Path, default=HERE / "vocos-mel-24khz"
    )
    parser.add_argument("--yue-duration-length-scale", type=float, default=1.06)
    parser.add_argument("--en-duration-length-scale", type=float, default=1.0)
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
    renderer = MixedRenderer(args)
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
        except Exception as exc:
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
