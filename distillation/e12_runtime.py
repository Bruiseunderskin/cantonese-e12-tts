"""Self-contained MIT inference runtime for the frozen E12-nano checkpoints."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import torch
from torch import nn


class ResidualBlock(nn.Module):
    def __init__(self, channels: int, kernel_size: int) -> None:
        super().__init__()
        padding = kernel_size // 2
        self.net = nn.Sequential(
            nn.Conv1d(channels, channels, kernel_size, padding=padding),
            nn.SiLU(),
            nn.Conv1d(channels, channels, kernel_size, padding=padding),
        )
        self.scale = nn.Parameter(torch.tensor(0.1))

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        return values + self.scale * self.net(values)

    def forward_masked(
        self, values: torch.Tensor, mask: torch.Tensor
    ) -> torch.Tensor:
        mask_values = mask[:, None, :].to(values.dtype)
        residual = self.net(values * mask_values)
        return (values + self.scale * residual) * mask_values


@dataclass(frozen=True)
class ExpandedFeatures:
    ids: torch.Tensor
    durations: torch.Tensor
    expanded_ids: torch.Tensor
    frame_pos: torch.Tensor
    token_pos: torch.Tensor
    duration_pos: torch.Tensor


class DurationStudent(nn.Module):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__()
        hidden = int(config["hidden"])
        kernel = int(config["kernel_size"])
        self.max_tokens = int(config["max_tokens"])
        self.embedding = nn.Embedding(
            int(config["vocab_size"]), hidden
        )
        self.input_proj = nn.Conv1d(hidden + 3, hidden, 1)
        self.blocks = nn.ModuleList(
            [
                ResidualBlock(hidden, kernel)
                for _ in range(int(config["depth"]))
            ]
        )
        self.output = nn.Conv1d(hidden, 1, 1)

    def forward(
        self, ids: torch.Tensor, mask: torch.Tensor
    ) -> torch.Tensor:
        batch, tokens = ids.shape
        positions = torch.linspace(
            0.0, 1.0, tokens, device=ids.device
        ).expand(batch, tokens)
        lengths = mask.sum(dim=1).clamp_min(1).float()
        length_hint = (
            torch.log1p(lengths) / math.log1p(float(self.max_tokens))
        )[:, None].expand(batch, tokens)
        valid_hint = mask.float()
        embedded = self.embedding(ids).transpose(1, 2)
        hints = torch.stack(
            [positions, length_hint, valid_hint], dim=1
        )
        values = self.input_proj(torch.cat([embedded, hints], dim=1))
        for block in self.blocks:
            values = block.forward_masked(values, mask)
        output = self.output(values).squeeze(1)
        return output * mask.to(output.dtype)


class ContextualAcousticStudent(nn.Module):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__()
        hidden = int(config["hidden"])
        kernel = int(config["kernel_size"])
        self.embedding = nn.Embedding(
            int(config["vocab_size"]), hidden
        )
        self.token_input_proj = nn.Conv1d(hidden + 2, hidden, 1)
        self.token_blocks = nn.ModuleList(
            [
                ResidualBlock(hidden, kernel)
                for _ in range(int(config["token_depth"]))
            ]
        )
        self.frame_input_proj = nn.Conv1d(hidden + 3, hidden, 1)
        self.frame_blocks = nn.ModuleList(
            [
                ResidualBlock(hidden, kernel)
                for _ in range(int(config["depth"]))
            ]
        )
        self.output = nn.Conv1d(
            hidden, int(config["out_channels"]), 1
        )

    def forward(self, features: ExpandedFeatures) -> torch.Tensor:
        ids = features.ids
        durations = features.durations
        count = int(ids.numel())
        token_position = torch.linspace(
            0.0, 1.0, count, device=ids.device
        )
        durations_float = durations.float()
        max_duration = torch.clamp(durations_float.max(), min=1.0)
        duration_hint = torch.log1p(durations_float) / torch.log1p(
            max_duration
        )
        token_values = (
            self.embedding(ids).transpose(0, 1).unsqueeze(0)
        )
        token_features = torch.stack(
            [token_position, duration_hint], dim=0
        ).unsqueeze(0)
        token_values = self.token_input_proj(
            torch.cat([token_values, token_features], dim=1)
        )
        for block in self.token_blocks:
            token_values = block(token_values)
        contextual = token_values.squeeze(0).transpose(0, 1)
        expanded = torch.repeat_interleave(
            contextual, durations, dim=0
        )
        frame_values = expanded.transpose(0, 1).unsqueeze(0)
        frame_features = torch.stack(
            [
                features.frame_pos,
                features.token_pos,
                features.duration_pos,
            ],
            dim=0,
        ).unsqueeze(0)
        frame_values = self.frame_input_proj(
            torch.cat([frame_values, frame_features], dim=1)
        )
        for block in self.frame_blocks:
            frame_values = block(frame_values)
        return (
            self.output(frame_values)
            .squeeze(0)
            .transpose(0, 1)
        )


class _ConvNeXtBlock(nn.Module):
    def __init__(self, dim: int, hidden: int) -> None:
        super().__init__()
        self.dwconv = nn.Conv1d(
            dim, dim, 7, padding=3, groups=dim
        )
        self.norm = nn.LayerNorm(dim)
        self.pwconv1 = nn.Linear(dim, hidden)
        self.pwconv2 = nn.Linear(hidden, dim)
        self.gamma = nn.Parameter(torch.full((dim,), 1.0e-6))

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        residual = values
        hidden = self.dwconv(values).transpose(1, 2)
        hidden = self.norm(hidden)
        hidden = torch.nn.functional.gelu(
            self.pwconv1(hidden), approximate="none"
        )
        hidden = self.pwconv2(hidden).transpose(1, 2)
        return residual + hidden * self.gamma[None, :, None]


class TinyVocosDecoder(nn.Module):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__()
        dim = int(config["width"])
        hidden = dim * int(config["expand"])
        self.n_fft = int(config["n_fft"])
        self.noise_channels = int(config["noise_channels"])
        self.embed = nn.Conv1d(
            int(config["n_mels"]), dim, 7, padding=3
        )
        self.noise_adapter = nn.Conv1d(
            self.noise_channels, dim, 7, padding=3
        )
        self.norm = nn.LayerNorm(dim)
        self.blocks = nn.ModuleList(
            [
                _ConvNeXtBlock(dim, hidden)
                for _ in range(int(config["num_layers"]))
            ]
        )
        self.final_norm = nn.LayerNorm(dim)
        self.head = nn.Linear(
            dim, 2 * (self.n_fft // 2 + 1)
        )

    def features(
        self, mel: torch.Tensor, noise: torch.Tensor
    ) -> torch.Tensor:
        values = self.embed(mel) + self.noise_adapter(noise)
        values = self.norm(values.transpose(1, 2)).transpose(1, 2)
        for block in self.blocks:
            values = block(values)
        values = self.final_norm(values.transpose(1, 2))
        return self.head(values).transpose(1, 2)

    def forward(
        self, mel: torch.Tensor, noise: torch.Tensor
    ) -> torch.Tensor:
        projection = self.features(mel, noise)
        bins = self.n_fft // 2 + 1
        magnitude = torch.exp(
            torch.clamp(projection[:, :bins], max=60.0)
        ).clone()
        magnitude[:, 0, :] = 0.0
        magnitude[:, -1, :] = 0.0
        phase = projection[:, bins:]
        spectrum = torch.complex(
            magnitude * torch.cos(phase),
            magnitude * torch.sin(phase),
        )
        frames = projection.shape[-1]
        length = max(0, (frames - 1) * (self.n_fft // 4))
        window = torch.hann_window(
            self.n_fft,
            periodic=True,
            device=mel.device,
            dtype=mel.dtype,
        )
        return torch.istft(
            spectrum,
            n_fft=self.n_fft,
            hop_length=self.n_fft // 4,
            win_length=self.n_fft,
            window=window,
            center=True,
            normalized=False,
            length=length,
        )


def load_duration_checkpoint(
    path: Path, device: torch.device
) -> tuple[DurationStudent, dict[str, Any]]:
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]
    model = DurationStudent(config)
    model.load_state_dict(payload["model_state_dict"])
    return model.to(device).eval(), config


def load_acoustic_checkpoint(
    path: Path, device: torch.device
) -> tuple[ContextualAcousticStudent, dict[str, Any]]:
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]
    model = ContextualAcousticStudent(config)
    model.load_state_dict(payload["model_state_dict"])
    return model.to(device).eval(), config


def load_decoder_checkpoint(
    path: Path, device: torch.device
) -> tuple[TinyVocosDecoder, dict[str, Any]]:
    payload = torch.load(path, map_location="cpu", weights_only=False)
    config = payload["config"]
    model = TinyVocosDecoder(config)
    model.load_state_dict(payload["model"])
    return model.to(device).eval(), config


def predict_durations(
    model: DurationStudent,
    ids: torch.Tensor,
    mask: torch.Tensor,
    *,
    max_duration: int,
    length_scale: float = 1.0,
) -> torch.Tensor:
    prediction = torch.round(
        torch.exp(model(ids, mask)).clamp_min(1.0)
        * float(length_scale)
    )
    prediction = torch.clamp(
        prediction, 1.0, float(max_duration)
    ).long()
    return prediction.masked_fill(~mask, 0)


def expand_features(sample, device: torch.device) -> ExpandedFeatures:
    ids = torch.as_tensor(
        sample.phoneme_ids, dtype=torch.long, device=device
    )
    durations = torch.as_tensor(
        sample.durations, dtype=torch.long, device=device
    )
    expanded = torch.repeat_interleave(ids, durations)
    frames = int(expanded.numel())
    if frames != int(sample.target.shape[0]):
        raise RuntimeError(
            f"expanded frames {frames} != target frames {sample.target.shape[0]}"
        )
    frame_position = torch.linspace(0.0, 1.0, frames, device=device)
    token_positions: list[float] = []
    duration_positions: list[float] = []
    token_denominator = max(int(ids.numel()) - 1, 1)
    for token_index, duration in enumerate(
        durations.tolist()
    ):
        if duration <= 0:
            continue
        token_positions.extend(
            [token_index / token_denominator] * int(duration)
        )
        if duration == 1:
            duration_positions.append(0.0)
        else:
            duration_positions.extend(
                index / (duration - 1)
                for index in range(int(duration))
            )
    token_position = torch.tensor(
        token_positions, dtype=torch.float32, device=device
    )
    duration_position = torch.tensor(
        duration_positions, dtype=torch.float32, device=device
    )
    return ExpandedFeatures(
        ids=ids,
        durations=durations,
        expanded_ids=expanded,
        frame_pos=frame_position,
        token_pos=token_position,
        duration_pos=duration_position,
    )


def predict_latent_tensor(
    model: ContextualAcousticStudent,
    features: ExpandedFeatures,
) -> torch.Tensor:
    return model(features)


def count_parameters(model: nn.Module) -> int:
    return sum(parameter.numel() for parameter in model.parameters())
