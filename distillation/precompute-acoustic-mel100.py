"""Precompute acoustic-student mel predictions for decoder co-adaptation."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch


HERE = Path(__file__).resolve().parent


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", type=Path, required=True)
    parser.add_argument("--acoustic-checkpoint", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    args = parser.parse_args()
    device = torch.device(
        "cuda" if args.device == "auto" and torch.cuda.is_available()
        else "cpu" if args.device == "auto"
        else args.device
    )
    module = import_file("cantonese_acoustic", HERE / "reference-train_latent.py")
    model, config = module.load_model_from_checkpoint(args.acoustic_checkpoint, device)
    model.eval()
    rows = json.loads((args.pack_dir / "rows.json").read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for row in rows:
        for chunk in row["chunks"]:
            tensors = np.load(chunk["tensor_npz"])
            ids = tensors["phoneme_ids"].astype("int64")
            durations = np.rint(tensors["w_ceil"]).astype("int64")
            frames = int(durations.sum())
            sample = SimpleNamespace(
                row_id=row["row_id"],
                chunk_index=int(chunk.get("chunk_index") or 0),
                phoneme_ids=ids,
                durations=durations,
                target=np.zeros((frames, int(config["out_channels"])), dtype=np.float32),
            )
            with torch.inference_mode():
                features = module.expand_features(sample, device)
                predicted = (
                    module.predict_latent_tensor(model, features)
                    .detach()
                    .cpu()
                    .numpy()
                )
            if predicted.shape != (frames, 100):
                raise RuntimeError(
                    f"{row['row_id']}: prediction {predicted.shape} != {(frames, 100)}"
                )
            path = args.out_dir / f"{row['row_id']}__chunk{int(chunk.get('chunk_index') or 0):03d}.npy"
            np.save(path, predicted.astype(np.float16))
            count += 1
    print(json.dumps({"rows": count, "out_dir": str(args.out_dir)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
