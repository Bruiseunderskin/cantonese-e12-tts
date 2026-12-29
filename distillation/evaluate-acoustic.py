"""Compare precomputed acoustic mel predictions with held-out teacher mels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np


def pearson(a: np.ndarray, b: np.ndarray) -> float:
    a_flat = np.asarray(a, dtype=np.float64).reshape(-1)
    b_flat = np.asarray(b, dtype=np.float64).reshape(-1)
    a_centered = a_flat - a_flat.mean()
    b_centered = b_flat - b_flat.mean()
    denominator = np.linalg.norm(a_centered) * np.linalg.norm(b_centered)
    if denominator <= 1.0e-12:
        return 0.0
    return float(np.dot(a_centered, b_centered) / denominator)


def frame_cosine(prediction: np.ndarray, target: np.ndarray) -> np.ndarray:
    numerator = np.sum(prediction * target, axis=1)
    denominator = np.linalg.norm(prediction, axis=1) * np.linalg.norm(
        target,
        axis=1,
    )
    return numerator / np.maximum(denominator, 1.0e-12)


def evaluate_row(prediction: np.ndarray, target: np.ndarray) -> dict[str, float]:
    if prediction.shape != target.shape:
        raise ValueError(f"shape mismatch {prediction.shape} != {target.shape}")
    prediction = prediction.astype(np.float64)
    target = target.astype(np.float64)
    prediction_frame_mean = prediction.mean(axis=1)
    target_frame_mean = target.mean(axis=1)
    prediction_delta = np.diff(prediction, axis=0)
    target_delta = np.diff(target, axis=0)
    cosine = frame_cosine(prediction, target)
    prediction_centered = prediction - prediction.mean(axis=1, keepdims=True)
    target_centered = target - target.mean(axis=1, keepdims=True)
    centered_cosine = frame_cosine(prediction_centered, target_centered)
    return {
        "flat_correlation": pearson(prediction, target),
        "mean_frame_cosine": float(cosine.mean()),
        "median_frame_cosine": float(np.median(cosine)),
        "mean_frame_centered_cosine": float(centered_cosine.mean()),
        "energy_correlation": pearson(
            prediction_frame_mean,
            target_frame_mean,
        ),
        "delta_flat_correlation": pearson(prediction_delta, target_delta),
        "mel_l1": float(np.mean(np.abs(prediction - target))),
        "mel_rmse": float(np.sqrt(np.mean(np.square(prediction - target)))),
        "frame_mean_mae": float(
            np.mean(np.abs(prediction_frame_mean - target_frame_mean))
        ),
        "frame_std_mae": float(
            np.mean(np.abs(prediction.std(axis=1) - target.std(axis=1)))
        ),
        "pred_mean": float(prediction.mean()),
        "pred_std": float(prediction.std()),
        "target_mean": float(target.mean()),
        "target_std": float(target.std()),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--prediction-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest = args.target_dir / "manifest.jsonl"
    rows = [
        json.loads(line)
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.limit is not None:
        rows = rows[: args.limit]
    details = []
    for index, row in enumerate(rows, 1):
        chunk = int(row.get("chunk_index") or 0)
        prediction_path = (
            args.prediction_dir
            / f"{row['row_id']}__chunk{chunk:03d}.npy"
        )
        if not prediction_path.is_file():
            raise SystemExit(f"missing prediction: {prediction_path}")
        target = np.load(row["target_npz"])["mel100"].astype(np.float32)
        prediction = np.load(prediction_path).astype(np.float32)
        details.append(
            {
                "row_id": row["row_id"],
                **evaluate_row(prediction, target),
            }
        )
        print(f"[{index}/{len(rows)}] {row['row_id']}", flush=True)
    numeric_keys = [
        key
        for key, value in details[0].items()
        if key != "row_id" and isinstance(value, (int, float))
    ]
    summary = {
        key: float(np.mean([row[key] for row in details]))
        for key in numeric_keys
    }
    summary["rows"] = len(details)
    report: dict[str, Any] = {
        "schema": "cantonese-e12-acoustic-evaluation/1",
        "target_dir": str(args.target_dir.resolve()),
        "prediction_dir": str(args.prediction_dir.resolve()),
        "summary": summary,
        "details": details,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
