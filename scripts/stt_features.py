#!/usr/bin/env python3
"""STT audio frontend: 16 kHz mono -> 80-bin log-mel @ 10 ms hop.

Shared contract between scripts/stt_train.py and firmware/main/stt/stt_features.c:
  sr=16000, win_len=400 (25 ms), hop=160 (10 ms), n_fft=512,
  periodic Hann window, power spectrum, 80 triangular mel filters 0..8000 Hz,
  natural log(mel + 1e-6), then fixed affine normalization (mean/std from model header).

Complete frames only: T = 1 + (N - win_len) // hop_len for N >= win_len.
Streaming emits frames as soon as win_len samples are available and never
back-pads a partial frame; tail < (win_len - 1) samples is discarded.
"""
from __future__ import annotations

import numpy as np

SR = 16000
WIN_LEN = 400
HOP_LEN = 160
N_FFT = 512
N_MELS = 80
EPS = 1e-6


def hann_periodic(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n, dtype=np.float64) / n)


def mel_filterbank(sr: int = SR, n_fft: int = N_FFT, n_mels: int = N_MELS) -> np.ndarray:
    """(n_mels, n_fft//2+1) float32 triangular mel filters matching the C frontend."""
    n_stft = n_fft // 2 + 1
    hz_to_mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
    mel_to_hz = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
    mels = np.linspace(hz_to_mel(0.0), hz_to_mel(sr / 2.0), n_mels + 2)
    hz = mel_to_hz(mels)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    fb = np.zeros((n_mels, n_stft), dtype=np.float32)
    for m in range(1, n_mels + 1):
        l, c, r = int(bins[m - 1]), int(bins[m]), int(bins[m + 1])
        for k in range(max(0, l), min(n_stft, c)):
            if c > l:
                fb[m - 1, k] = (k - l) / float(c - l)
        for k in range(max(0, c), min(n_stft, r)):
            if r > c:
                fb[m - 1, k] = (r - k) / float(r - c)
    return fb


def frames_from_audio(wave: np.ndarray, win_len: int = WIN_LEN, hop_len: int = HOP_LEN) -> np.ndarray:
    """Return (T, win_len) float32 frames; complete frames only."""
    x = np.asarray(wave, dtype=np.float32).reshape(-1)
    if x.size < win_len:
        return np.zeros((0, win_len), dtype=np.float32)
    n = 1 + (x.size - win_len) // hop_len
    idx = np.arange(win_len)[None, :] + (np.arange(n) * hop_len)[:, None]
    return x[idx]


def log_mel(wave: np.ndarray, mean: float = 0.0, std: float = 1.0) -> np.ndarray:
    """Compute (T, 80) normalized float32 log-mel features (numpy; parity target for C)."""
    x = np.asarray(wave, dtype=np.float32).reshape(-1)
    fr = frames_from_audio(x)
    if fr.shape[0] == 0:
        return np.zeros((0, N_MELS), dtype=np.float32)
    win = hann_periodic(WIN_LEN).astype(np.float32)
    spec = np.fft.rfft(fr * win[None, :], n=N_FFT, axis=1)
    power = (spec.real.astype(np.float32) ** 2 + spec.imag.astype(np.float32) ** 2)
    fb = mel_filterbank()
    mel = power @ fb.T
    out = np.log(mel + np.float32(EPS)).astype(np.float32)
    if mean != 0.0 or std != 1.0:
        out = (out - np.float32(mean)) / np.float32(std)
    return out


def log_mel_torch(waveform, mean: float = 0.0, std: float = 1.0):
    """Torch batch version: waveform (B, N) -> (B, T, 80) float32, exact frames-only contract."""
    import torch
    import torch.nn.functional as F
    x = waveform.float()
    b, n = x.shape
    if n < WIN_LEN:
        return torch.zeros((b, 0, N_MELS), dtype=torch.float32, device=x.device)
    frames = x.unfold(1, WIN_LEN, HOP_LEN)  # (B, T, win)
    win = torch.tensor(hann_periodic(WIN_LEN), dtype=torch.float32, device=x.device)
    spec = torch.fft.rfft(frames * win, n=N_FFT, dim=-1)
    power = spec.real.square() + spec.imag.square()
    fb = torch.tensor(mel_filterbank(), dtype=torch.float32, device=x.device)
    mel = power @ fb.T
    out = torch.log(mel + EPS)
    if mean != 0.0 or std != 1.0:
        out = (out - mean) / std
    return out


class StreamingLogMel:
    """Sample-by-sample streaming frontend; exact parity with log_mel() on complete frames."""

    def __init__(self, mean: float = 0.0, std: float = 1.0):
        self.mean = float(mean)
        self.std = float(std)
        self._buf = np.zeros(0, dtype=np.float32)
        self._fb = mel_filterbank()
        self._win = hann_periodic(WIN_LEN).astype(np.float32)

    def push(self, samples) -> np.ndarray:
        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        if x.size:
            self._buf = np.concatenate([self._buf, x])
        out = []
        while self._buf.size >= WIN_LEN:
            fr = self._buf[:WIN_LEN] * self._win
            spec = np.fft.rfft(fr, n=N_FFT)
            power = spec.real.astype(np.float32) ** 2 + spec.imag.astype(np.float32) ** 2
            mel = self._fb @ power
            log = np.log(mel.astype(np.float32) + np.float32(EPS))
            out.append((log - np.float32(self.mean)) / np.float32(self.std))
            self._buf = self._buf[HOP_LEN:]
        return np.stack(out) if out else np.zeros((0, N_MELS), dtype=np.float32)

    def reset(self) -> None:
        self._buf = np.zeros(0, dtype=np.float32)


def compute_mel_stats(clips) -> tuple[float, float]:
    """Compute mean/std over raw log-mel frames across clips (iterable of float arrays)."""
    total = 0.0
    total_sq = 0.0
    count = 0
    fb = mel_filterbank()
    win = hann_periodic(WIN_LEN).astype(np.float32)
    for wave in clips:
        fr = frames_from_audio(np.asarray(wave, dtype=np.float32))
        if fr.shape[0] == 0:
            continue
        spec = np.fft.rfft(fr * win[None, :], n=N_FFT, axis=1)
        power = spec.real.astype(np.float32) ** 2 + spec.imag.astype(np.float32) ** 2
        log = np.log((power @ fb.T) + np.float32(EPS), dtype=np.float32)
        total += float(log.sum(dtype=np.float64))
        total_sq += float((log.astype(np.float64) ** 2).sum())
        count += log.size
    if count == 0:
        return 0.0, 1.0
    mean = total / count
    var = max(1e-6, total_sq / count - mean * mean)
    return mean, float(var ** 0.5)


if __name__ == "__main__":
    # Self-check: streaming equals offline on random audio.
    rng = np.random.default_rng(123)
    w = rng.standard_normal(int(16000 * 1.3)).astype(np.float32) * 0.1
    a = log_mel(w, -6.0, 3.0)
    s = StreamingLogMel(-6.0, 3.0)
    b = s.push(w)
    assert a.shape == b.shape, (a.shape, b.shape)
    err = float(np.max(np.abs(a - b)))
    print(f"stt_features_selftest_ok shape={a.shape} max_abs_err={err:.3e}")
    assert err < 1e-4
