#!/usr/bin/env python3
"""Generate the gitignored firmware Wi-Fi header from esp32-s3/secrets.yaml.

Never prints credentials. The generated header is ignored by git.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ROOT / "esp32-s3" / "secrets.yaml"
TARGET = ROOT / "firmware" / "main" / "secrets_wifi.h"


def c_string(value: object) -> str:
    text = str(value)
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--secrets", type=Path, default=SECRETS)
    parser.add_argument("--out", type=Path, default=TARGET)
    args = parser.parse_args()
    data = yaml.safe_load(args.secrets.read_text(encoding="utf-8"))
    if "wifi_ssid" not in data or "wifi_password" not in data:
        raise SystemExit("secrets.yaml is missing wifi_ssid or wifi_password")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "/* Local Wi-Fi credentials for firmware bench. Gitignored; never commit or log. */\n"
        "#pragma once\n"
        f"#define BENCH_WIFI_SSID {c_string(data['wifi_ssid'])}\n"
        f"#define BENCH_WIFI_PASSWORD {c_string(data['wifi_password'])}\n"
        f"#define BENCH_AP_PASSWORD {c_string(data.get('ota_password', 'ap-password-change-me'))}\n",
        encoding="utf-8",
    )
    print(f"wrote {args.out} (values omitted)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
