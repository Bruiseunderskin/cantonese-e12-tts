#!/usr/bin/env python3
"""Generate C arrays consumed by the upstream ESPHome sanotts component."""

from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import struct
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release" / "cantonese-e12-weighted5k-int8"
GOLDEN = RELEASE / "golden"
STAGE = ROOT / "esp32-s3" / "stage"

BANNER = """/* Generated for Cantonese E12 (299,472 parameters).
 * SPDX-License-Identifier: MIT
 * Upstream inference runtime is fetched separately under GPL-3.0.
 */
"""


def emit_bytes(name: str, data: bytes) -> str:
    lines = [
        f"const unsigned char {name}[{len(data)}] "
        "__attribute__((aligned(16))) = {"
    ]
    for index in range(0, len(data), 24):
        lines.append(
            "  "
            + "".join(f"0x{byte:02x}," for byte in data[index : index + 24])
        )
    lines.append("};")
    return "\n".join(lines)


def emit_i32(name: str, values: list[int]) -> str:
    lines = [f"const int32_t {name}[{len(values)}] = {{"]
    for index in range(0, len(values), 16):
        lines.append(
            "  "
            + "".join(f"{value}," for value in values[index : index + 16])
        )
    lines.append("};")
    return "\n".join(lines)


def emit_f32(name: str, values: list[float]) -> str:
    lines = [
        f"const float {name}[{len(values)}] __attribute__((aligned(16))) = {{"
    ]
    for index in range(0, len(values), 8):
        lines.append(
            "  "
            + "".join(
                f"{value!r}f," for value in values[index : index + 8]
            )
        )
    lines.append("};")
    return "\n".join(lines)


def read_i32(path: Path) -> list[int]:
    data = path.read_bytes()
    return list(struct.unpack(f"<{len(data) // 4}i", data))


def read_f32(path: Path) -> list[float]:
    data = path.read_bytes()
    return list(struct.unpack(f"<{len(data) // 4}f", data))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    STAGE.mkdir(parents=True, exist_ok=True)
    front = (RELEASE / "front_q8.bin").read_bytes()
    decoder = (RELEASE / "model_q8.bin").read_bytes()
    r00_ids = read_i32(GOLDEN / "r00_ids.bin")
    r00_durs = read_i32(GOLDEN / "r00_durs.bin")
    r00_audio = read_f32(GOLDEN / "r00_audio.bin")
    r06_ids = read_i32(GOLDEN / "r06_ids.bin")
    r06_durs = read_i32(GOLDEN / "r06_durs.bin")
    report = json.loads((RELEASE / "export-report.json").read_text())
    r00 = report["golden_rows"][0]
    r06 = report["golden_rows"][6]

    model_header = [
        BANNER,
        "#pragma once",
        "",
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "",
        f"/* front_q8.bin {len(front)} B sha256 {sha256(front)} */",
        f"extern const unsigned char SANOTTS_FRONT_BLOB[{len(front)}];",
        f"/* model_q8.bin {len(decoder)} B sha256 {sha256(decoder)} */",
        f"extern const unsigned char SANOTTS_DEC_BLOB[{len(decoder)}];",
        "",
        f"#define SANOTTS_FRONT_BLOB_BYTES {len(front)}",
        f"#define SANOTTS_DEC_BLOB_BYTES {len(decoder)}",
        "",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "",
    ]
    (STAGE / "sanotts_model_data.h").write_text(
        "\n".join(model_header), encoding="utf-8"
    )
    model_body = [
        BANNER,
        f"/* generated {datetime.date.today().isoformat()} */",
        '#include "sanotts_model_data.h"',
        "",
        emit_bytes("SANOTTS_FRONT_BLOB", front),
        "",
        emit_bytes("SANOTTS_DEC_BLOB", decoder),
        "",
    ]
    (STAGE / "sanotts_model_data.c").write_text(
        "\n".join(model_body), encoding="utf-8"
    )

    golden_header = [
        BANNER,
        "#pragma once",
        "",
        "#include <stdint.h>",
        "",
        "#define SANOTTS_ARENA_FIXED 84208",
        "#define SANOTTS_ARENA_PER_FRAME 0",
        "#define SANOTTS_SAMPLE_RATE 24000",
        "#define SANOTTS_HOP 256",
        "",
        f'#define SANOTTS_R00_ID "{r00["row_id"]}"',
        f'#define SANOTTS_R00_TOKENS {len(r00_ids)}',
        f'#define SANOTTS_R00_FRAMES {r00["frames"]}',
        f'#define SANOTTS_R00_SAMPLES {r00["samples"]}',
        f'#define SANOTTS_R00_SEED {r00["seed_u64"]}ULL',
        f"extern const int32_t SANOTTS_R00_IDS[{len(r00_ids)}];",
        f"extern const int32_t SANOTTS_R00_DURS[{len(r00_durs)}];",
        f"extern const float SANOTTS_R00_AUDIO[{len(r00_audio)}];",
        "",
        f'#define SANOTTS_R06_ID "{r06["row_id"]}"',
        f'#define SANOTTS_R06_TOKENS {len(r06_ids)}',
        f'#define SANOTTS_R06_FRAMES {r06["frames"]}',
        f'#define SANOTTS_R06_SAMPLES {r06["samples"]}',
        f'#define SANOTTS_R06_SEED {r06["seed_u64"]}ULL',
        f"extern const int32_t SANOTTS_R06_IDS[{len(r06_ids)}];",
        f"extern const int32_t SANOTTS_R06_DURS[{len(r06_durs)}];",
        "",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "",
    ]
    golden_header.insert(5, '#ifdef __cplusplus\nextern "C" {\n#endif')
    (STAGE / "sanotts_golden.h").write_text(
        "\n".join(golden_header), encoding="utf-8"
    )
    golden_body = [
        BANNER,
        f"/* generated {datetime.date.today().isoformat()} */",
        '#include "sanotts_golden.h"',
        "",
        emit_i32("SANOTTS_R00_IDS", r00_ids),
        emit_i32("SANOTTS_R00_DURS", r00_durs),
        emit_i32("SANOTTS_R06_IDS", r06_ids),
        emit_i32("SANOTTS_R06_DURS", r06_durs),
        emit_f32("SANOTTS_R00_AUDIO", r00_audio),
        "",
    ]
    (STAGE / "sanotts_golden.c").write_text(
        "\n".join(golden_body), encoding="utf-8"
    )
    shutil.copy2(RELEASE / "nano_q8_meta.h", STAGE / "nano_q8_meta.h")
    manifest = {
        "schema": "cantonese-e12-esp32-stage/1",
        "voice": "cantonese_e12_weighted5k",
        "parameters": 299472,
        "sample_rate": 24000,
        "hop": 256,
        "vocab": 131,
        "front_q8_bytes": len(front),
        "model_q8_bytes": len(decoder),
        "front_q8_sha256": sha256(front),
        "model_q8_sha256": sha256(decoder),
        "golden": [
            {
                "index": 0,
                "row_id": r00["row_id"],
                "tokens": len(r00_ids),
                "frames": r00["frames"],
            },
            {
                "index": 6,
                "row_id": r06["row_id"],
                "tokens": len(r06_ids),
                "frames": r06["frames"],
            },
        ],
    }
    (STAGE / "stage-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
