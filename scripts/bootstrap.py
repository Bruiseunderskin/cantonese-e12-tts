#!/usr/bin/env python3
"""Fetch third-party runtime dependencies and optionally stage ESP32-S3."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_COMMIT = "fda16d2e12deff2bafa9214db26bcff4329b3d5a"
UPSTREAM_TARBALL = (
    f"https://codeload.github.com/Ampixa/sanoTTS/tar.gz/{UPSTREAM_COMMIT}"
)
VENDOR_RUNTIME_FILES = [
    "snt_nano.c",
    "snt_nano.h",
    "snt_port.h",
    "snt_arch.h",
    "snt_kernels_esp32s3.c",
    "snt_kernels_ref.c",
    "snt_matvec_esp32s3_asm.c",
]
VENDOR_STAGE_FILES = [
    "nano_q8_meta.h",
    "sanotts_model_data.c",
    "sanotts_model_data.h",
    "sanotts_golden.c",
    "sanotts_golden.h",
]
VOCOS_FILES = {
    "config.yaml": (
        "https://huggingface.co/charactr/vocos-mel-24khz/"
        "resolve/main/config.yaml"
    ),
    "pytorch_model.bin": (
        "https://huggingface.co/charactr/vocos-mel-24khz/"
        "resolve/main/pytorch_model.bin"
    ),
    "README.md": (
        "https://huggingface.co/charactr/vocos-mel-24khz/"
        "resolve/main/README.md"
    ),
}


def download(url: str, destination: Path) -> None:
    if destination.is_file() and destination.stat().st_size > 0:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    with urllib.request.urlopen(url) as response, temporary.open("wb") as out:
        shutil.copyfileobj(response, out)
    temporary.replace(destination)
    try:
        shown = destination.relative_to(ROOT)
    except ValueError:
        shown = destination
    print(f"downloaded {shown}")


def fetch_vocos() -> None:
    target = ROOT / "distillation" / "vocos-mel-24khz"
    for name, url in VOCOS_FILES.items():
        download(url, target / name)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stage_vendor() -> None:
    """Stage the pinned upstream runtime subset for the Stage 2 IDF project.

    The upstream repository is treated as GPL-3.0 (see THIRD_PARTY_NOTICES.md);
    the runtime subset is fetched only by this script and is gitignored.
    """
    stage = ROOT / "esp32-s3" / "stage"
    for name in VENDOR_STAGE_FILES:
        if not (stage / name).is_file():
            raise SystemExit(f"missing staged ESP32 file: {stage / name}")
    vendor = ROOT / "firmware" / "vendor" / "sanotts"
    if vendor.exists():
        shutil.rmtree(vendor)
    vendor.mkdir(parents=True)
    extracted: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as temp_dir:
        archive_path = Path(temp_dir) / "upstream.tar.gz"
        download(UPSTREAM_TARBALL, archive_path)
        with tarfile.open(archive_path, "r:gz") as archive:
            marker = "/esphome/components/sanotts/"
            for member in archive.getmembers():
                if not member.isfile() or marker not in member.name:
                    continue
                relative = member.name.split(marker, 1)[1]
                if relative not in VENDOR_RUNTIME_FILES:
                    continue
                source = archive.extractfile(member)
                if source is None:
                    raise RuntimeError(f"cannot extract {member.name}")
                (vendor / relative).write_bytes(source.read())
                extracted[relative] = member.name
    missing = [name for name in VENDOR_RUNTIME_FILES if name not in extracted]
    if missing:
        raise SystemExit(f"upstream tarball missing runtime files: {missing}")
    for name in VENDOR_STAGE_FILES:
        shutil.copy2(stage / name, vendor / name)
    stage_manifest = json.loads((stage / "stage-manifest.json").read_text())
    files = []
    for name in VENDOR_RUNTIME_FILES + VENDOR_STAGE_FILES:
        path = vendor / name
        if name in extracted:
            source_desc = f"upstream:{extracted[name]}"
        else:
            source_desc = f"repo:esp32-s3/stage/{name}"
        files.append(
            {
                "name": name,
                "source": source_desc,
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    manifest = {
        "schema": "cantonese-e12-stage2-vendor/1",
        "upstream": {
            "repo": "https://github.com/Ampixa/sanoTTS",
            "commit": UPSTREAM_COMMIT,
            "tarball": UPSTREAM_TARBALL,
            "licence": "GPL-3.0 (upstream repository default; see THIRD_PARTY_NOTICES.md)",
        },
        "model": {
            "front_q8_bytes": stage_manifest["front_q8_bytes"],
            "front_q8_sha256": stage_manifest["front_q8_sha256"],
            "model_q8_bytes": stage_manifest["model_q8_bytes"],
            "model_q8_sha256": stage_manifest["model_q8_sha256"],
            "sample_rate": stage_manifest["sample_rate"],
            "hop": stage_manifest["hop"],
            "vocab": stage_manifest["vocab"],
        },
        "files": files,
    }
    (vendor / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"staged Stage 2 runtime at {vendor} ({len(files)} files)")


def stage_esp32() -> None:
    stage = ROOT / "esp32-s3" / "stage"
    required = [
        "sanotts_model_data.c",
        "sanotts_model_data.h",
        "sanotts_golden.c",
        "sanotts_golden.h",
        "nano_q8_meta.h",
    ]
    for name in required:
        if not (stage / name).is_file():
            raise SystemExit(f"missing staged ESP32 file: {stage / name}")
    component = ROOT / "esp32-s3" / "components" / "sanotts"
    if component.exists():
        shutil.rmtree(component)
    component.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp_dir:
        archive_path = Path(temp_dir) / "upstream.tar.gz"
        download(UPSTREAM_TARBALL, archive_path)
        with tarfile.open(archive_path, "r:gz") as archive:
            marker = "/esphome/components/sanotts/"
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                if marker not in member.name:
                    continue
                relative = member.name.split(marker, 1)[1]
                destination = component / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise RuntimeError(f"cannot extract {member.name}")
                destination.write_bytes(source.read())
    for name in required:
        shutil.copy2(stage / name, component / name)
    source_path = component / "sanotts.cpp"
    source = source_path.read_text(encoding="utf-8")
    needle = (
        "  PcmSink sink;\n"
        "  sink.self = this;\n"
        "  sink.ref = SANOTTS_R00_AUDIO;\n"
        "  sink.ref_n = SANOTTS_R00_SAMPLES;\n"
    )
    replacement = needle + (
        "\n"
        "  /* Cantonese friend-test build: play the correctness utterance too. */\n"
        "  if (this->i2s_start_(SANOTTS_SAMPLE_RATE)) {\n"
        "    sink.i2s = this->i2s_tx_;\n"
        "    sink.volume = this->volume_;\n"
        "  }\n"
    )
    if needle not in source:
        raise RuntimeError("upstream sanotts.cpp changed; refusing silent patch")
    source = source.replace(needle, replacement, 1)
    source = source.replace(
        "Voice: en_us_e12nano, 294,642 params",
        "Voice: cantonese_e12, 299,472 params",
    )
    source = source.replace(
        "phoneme id outside the 62-symbol vocabulary",
        "phoneme id outside the model vocabulary",
    )
    source = source.replace(
        "#include <cstring>\n",
        "#include <cstring>\n#include <cstdlib>\n",
        1,
    )
    say_needle = (
        "void SanoTTS::say(const std::string &text) {\n"
        "  if (!this->g2p_ready_) {\n"
        '    ESP_LOGE(TAG, "say() refused: the G2P failed its self-check at boot");\n'
        "    return;\n"
        "  }\n"
        "  if (text.empty()) {\n"
        '    ESP_LOGW(TAG, "say() called with empty text");\n'
        "    return;\n"
        "  }\n"
        "\n"
        "  static int32_t ids[MAX_IDS];\n"
        "  const int n = nano_lex_g2p_text_to_ids(text.c_str(), ids, MAX_IDS);\n"
        "  if (n < 0) {\n"
        '    ESP_LOGE(TAG, "G2P failed for \\"%s\\": %s (%d)", text.c_str(), nano_lex_g2p_strerror(n), n);\n'
        "    return;\n"
        "  }\n"
    )
    say_replacement = """void SanoTTS::say(const std::string &text) {
  if (text.empty()) {
    ESP_LOGW(TAG, "say() called with empty text");
    return;
  }

  static int32_t ids[MAX_IDS];
  int n = -1;
  if (text.rfind("ids:", 0) == 0) {
    n = 0;
    const char *cursor = text.c_str() + 4;
    while (*cursor && n < MAX_IDS) {
      while (*cursor == ',' || *cursor == ' ') cursor++;
      if (!*cursor) break;
      char *next = nullptr;
      long value = strtol(cursor, &next, 10);
      if (next == cursor || value < 0 || value > 65535) {
        ESP_LOGE(TAG, "invalid Cantonese token-list string");
        return;
      }
      ids[n++] = static_cast<int32_t>(value);
      cursor = next;
    }
  } else {
    if (!this->g2p_ready_) {
      ESP_LOGE(TAG, "say() refused: prefix text with ids: for Cantonese tokens");
      return;
    }
    n = nano_lex_g2p_text_to_ids(text.c_str(), ids, MAX_IDS);
    if (n < 0) {
      ESP_LOGE(TAG, "G2P failed for \\"%s\\": %s (%d)", text.c_str(),
               nano_lex_g2p_strerror(n), n);
      return;
    }
  }
"""
    if say_needle not in source:
        raise RuntimeError("upstream say() changed; refusing token-list patch")
    source = source.replace(say_needle, say_replacement, 1)
    source_path.write_text(source, encoding="utf-8")
    print(f"staged GPL-3.0 ESPHome component at {component}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-vocos", action="store_true")
    parser.add_argument("--esp32", action="store_true")
    parser.add_argument(
        "--vendor", action="store_true", help="stage Stage 2 firmware runtime"
    )
    args = parser.parse_args()
    if not args.no_vocos:
        fetch_vocos()
    if args.esp32:
        stage_esp32()
    if args.vendor:
        stage_vendor()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
