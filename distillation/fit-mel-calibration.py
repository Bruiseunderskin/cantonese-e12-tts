"""Fit a per-channel affine calibration from predicted mel to target mel."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prediction-dir", type=Path, required=True)
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    channels = 100
    pred_count = 0
    target_count = 0
    pred_sum = np.zeros(channels, dtype=np.float64)
    pred_sq_sum = np.zeros(channels, dtype=np.float64)
    target_sum = np.zeros(channels, dtype=np.float64)
    target_sq_sum = np.zeros(channels, dtype=np.float64)
    rows_used = 0

    manifest = args.target_dir / "manifest.jsonl"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        chunk = int(row.get("chunk_index") or 0)
        pred_path = args.prediction_dir / (
            f"{row['row_id']}__chunk{chunk:03d}.npy"
        )
        if not pred_path.is_file():
            continue
        predicted = np.load(pred_path).astype(np.float64)
        target = np.load(row["target_npz"])["mel100"].astype(np.float64)
        if predicted.shape != target.shape:
            raise RuntimeError(
                f"{row['row_id']}: prediction {predicted.shape} != {target.shape}"
            )
        pred_sum += predicted.sum(axis=0)
        pred_sq_sum += np.square(predicted).sum(axis=0)
        target_sum += target.sum(axis=0)
        target_sq_sum += np.square(target).sum(axis=0)
        pred_count += predicted.shape[0]
        target_count += target.shape[0]
        rows_used += 1

    if rows_used == 0:
        raise RuntimeError("no matching prediction/target rows")
    if pred_count != target_count:
        raise RuntimeError("prediction and target frame counts differ")

    pred_mean = pred_sum / pred_count
    target_mean = target_sum / target_count
    pred_std = np.sqrt(
        np.maximum(pred_sq_sum / pred_count - pred_mean**2, 0.0)
    )
    target_std = np.sqrt(
        np.maximum(target_sq_sum / target_count - target_mean**2, 0.0)
    )
    gain = target_std / np.maximum(pred_std, 1.0e-6)
    bias = target_mean - pred_mean * gain
    report = {
        "schema": "cantonese-mel-affine-calibration/1",
        "rows": rows_used,
        "frames": pred_count,
        "prediction_dir": str(args.prediction_dir.resolve()),
        "target_dir": str(args.target_dir.resolve()),
        "global": {
            "pred_mean": float(pred_mean.mean()),
            "pred_std": float(np.sqrt(
                np.mean(np.square(pred_std) + np.square(pred_mean))
                - np.square(pred_mean.mean())
            )),
            "target_mean": float(target_mean.mean()),
            "target_std": float(np.sqrt(
                np.mean(np.square(target_std) + np.square(target_mean))
                - np.square(target_mean.mean())
            )),
        },
        "gain": gain.tolist(),
        "bias": bias.tolist(),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({k: report[k] for k in ("rows", "frames", "global")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
