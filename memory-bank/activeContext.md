# Active Context

## Workspace

- Repo: `/Users/wed/Documents/project/GitHub/cantonese-e12-tts` (git, branch `main`,
  base commit `dce4bd4`).
- Note: this repo did not contain `AGENTS.md`, `PIPELINE.md` or `memory-bank/` when
  this session started; the pipeline workflow was referenced from the user prompt and
  this memory-bank was created for Stage 1 continuity.
- Stage 2 architecture docs (attached by user, not yet copied into repo):
  `~/Downloads/cantonese-tts-s3-docs.zip` → `cantonese-tts-s3/GLOSSARY.md` and
  `docs/adr/0001..0005` (Accepted ADRs; do not silently change).

## Current stage

- **Stage 1 (ESPHome friend test): COMPLETE — PASS.** Report written and verified.
- **Stage 2 (ESP-IDF architecture + local TTS): PLAN REVISED — awaiting Wed approval
  gate before M0.** Multi-session task (M0–M5, stop at every gate). No Stage 2 code yet.
  - Artifact: `docs/STAGE2-ESPIDF-PLAN.md` (revised), `GLOSSARY.md`,
    `docs/adr/0001`–`0005`, `memory-bank/plans/2026-12-30-stage2-espidf/`
    (`discovery.md`, `research/astra-plan-audit-2026-12-30.md`,
    `research/jev-plan-audit-2026-12-30.md`).
  - Gate: Wed approves the revised plan → start **M0 only**; every M0–M5 gate stops for
    explicit approval.
  - Answers/decisions: Wed "全部照建議" → D1–D9 in plan; D10 IDF v5.5.4 pin.
  - External audits: Astra (Poe GPT-6.3-Astra via Brave) APPROVE WITH FIXES (B1–B5
    incorporated); Jev `revise_then_m0` 0.99 (verify: 4 contradicted / 2 verified).
  - Blocking fixed items: M0 protocol/fixture/PROF builds/latency/WiFi/kill gate;
    upstream GPL-3.0 boundary for `snt_kernels_esp32s3.c` (vendor + source offer);
    dictionary ToJyutping BSD-2 provenance; v1-strict G2P oracle; exact serial
    commands/log tags/API paths; milestone stop gates; OTA/data partition design.

## Stage 1 deliverables

- `docs/esp32-s3-friend-test-report.md` — friend-test report (measurements,
  pass/fail, caveats, reproduction steps).
- `docs/evidence/serial-boot-gate-2026-12-30.log`
- `docs/evidence/api-session-2026-12-30.log`
- `docs/evidence/board-probe-2026-12-30.txt`
- `memory-bank/plans/2026-12-30-stage1-friend-test/{audit,test-plan,verification}.md`

## Local changes (uncommitted)

- `scripts/generate_esp32_stage.py` — fixed missing `#endif` in golden header insert.
- `esp32-s3/stage/sanotts_golden.h` — added missing `#endif` (CRLF preserved).
- `esp32-s3/sanotts-cantonese-s3.yaml` — `framework.version: 5.5.4`; I2S XiaoZhi
  wiring (BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7); logger `hardware_uart:
  USB_SERIAL_JTAG`; dropped `baud_rate: 921600` for USB logger.
- Untracked: `docs/evidence/`, `memory-bank/`.
- Gitignored local: `esp32-s3/secrets.yaml` (real Wi-Fi creds from Wed; OTA password
  still placeholder), `esp32-s3/components/sanotts/` (staged upstream GPL component).

## Hardware / bench facts (today only)

- Port `/dev/cu.usbmodem1101` (native USB-Serial/JTAG); ESP32-S3 QFN56 rev v0.2,
  16 MB flash (quad), 8 MB octal PSRAM, 40 MHz crystal, MAC `10:20:ba:6f:12:80`.
- Wiring: XiaoZhi — MAX98357A DIN=GPIO7, BCLK=GPIO15, LRC=GPIO16.
- Device on Wi-Fi (DHCP, last seen 192.168.128.120), API encrypted with
  `secrets.api_key`; mDNS name `cantonese-e12-s3.local`.
- Do not print/log secrets; evidence logs sanitized (SSID/BSSID redacted).

## Toolchain

- Official ESP-IDF **v5.5.4** at `~/esp/esp-idf` (symlink to `~/esp/esp-idf-v5.5.4`).
  Must use a clean env with Python 3.12 first (`/tmp/idfpy/python3` symlink exists):
  ```bash
  env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
    PATH="/tmp/idfpy:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    bash -c 'cd ~/esp/esp-idf && source ./export.sh; ...'
  ```
- ESPHome 2026.12.3 (`~/.local/bin/esphome`, uv tool). Build with
  `IDF_CCACHE_ENABLE=1 ESPHOME_CCACHE_ENABLE=1` (ccache 4.14.4 installed via brew).
- Build artifacts: `esp32-s3/.esphome/build/cantonese-e12-s3/build/`
  (`cantonese-e12-s3.bin`, `firmware.ota.bin`, `firmware.factory.bin`.

## Recovery

1. Read this file, `SESSION.md`, Stage 1 report, and for Stage 2 read
   `docs/STAGE2-ESPIDF-PLAN.md` + `plans/2026-12-30-stage2-espidf/discovery.md`
   (decisions + audits resolved; awaiting plan approval).
2. Stage 1 is closed; do not rerun hardware tests unless changing the board/firmware.
3. Stage 2 is at Plan-approval gate: wait for Wed to approve `docs/STAGE2-ESPIDF-PLAN.md`,
   then start **M0 only** (pure compute RTF via ids, no G2P/website). Read
   `memory-bank/plans/2026-12-30-stage2-espidf/discovery.md` + `research/` audits for
   decisions and Astra/Jev findings. Stage 1 inputs: all `rtf` numbers include I2S
   back-pressure; pure compute RTF and first-audio latency are unmeasured.
4. If committing: ask Wed first (repo rule: no push/publication without confirmation).

*Last Updated: 2026-12-30 (Stage 2 plan revised, awaiting approval)*
