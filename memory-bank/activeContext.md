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

- **Stage 1 (ESPHome friend test): COMPLETE — PASS.**
- **Stage 2 M0: COMPLETE — PASS** (official ESP-IDF v6.1, tag `v6.1` commit
  `fff9895c82d744c7237be8847347bdd1b07c6643`, GCC 15.2.0, Python 3.14.4).
  - `docs/stage2-m0-report.md`; raw logs `docs/evidence/stage2-m0-*.log`,
    `stage2-m0-env-2026-12-30.txt`.
  - Gate PASS: `corr=0.985955 rms_ratio=1.013893`; arena_peak 84,208 B;
    `macs_scalar=0`; M0 golden compute median RTF 0.3339 (included reference compare).
  - Persistent internal arena pool 86,416 B fixed WiFi heap fragmentation that caused
    scalar fallback; model loaded from `model` data partition @0xA20000 (25 ms, hashes OK).
- **Stage 1 speed follow-up: COMPLETE** (2026-12-30) — `docs/stage2-speed-followup-report.md`.
  Real hardware, 4 sentences (incl. full paragraph s4 85 Han chars / 348 tokens), 10 runs
  each, modes 1–5 + PROF:
  - Pure compute median RTF 0.2876–0.2949 (Core1 WiFi+API on); first PCM 174–256 ms.
  - PROF: decoder 76.5–77.0% (`head int8+spec` ~22.8%, `ifft` ~18.7%), acoustic 21–22%,
    duration 1.4–1.5%.
  - WiFi/API adds ~1.8–2.7% compute, +4.7–5.3 ms first PCM; Core1 pinning keeps API loss
    3.4% vs Core0 87.7%.
  - Clause streaming s4 first I2S 185 ms vs whole 258 ms; playback finish 22.53 s vs
    23.13 s; 0 underruns. Volume 0.30 for I2S runs; drain wait 60 ms.
  - 2 MB model projection: linear ~1.60–1.64 RTF (2 MiB ~1.68–1.72); fixed iFFT/OLA
    ~1.22–1.25 → >1.0 fail; recommend don't enlarge to 2 MB yet.
  - PyroArts lookup: no public PyroArts TTS/ESP32 repo/product found; existing
    Cantonese TTS projects are PC/server-class.
- **Stage 2 M1–M5: PAUSED before feature work** per Wed's speed-follow-up instruction.
  Do not add G2P/website/STT until Wed says resume. (Astra follow-up approved IDF 6.1;
  Jev earlier `revise_then_m0` 0.99.)
- Git: pushed Stage 1 + Stage 2 plan + M0 first commit `cf1df7b`; speed follow-up
  commit pending final push.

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

1. Read this file, `SESSION.md`, `docs/stage2-m0-report.md`,
   `docs/stage2-speed-followup-report.md`, `docs/STAGE2-ESPIDF-PLAN.md`, and
   `plans/2026-12-30-stage2-espidf/discovery.md` + `research/` audits.
2. Stage 1/M0/speed follow-up are closed; hardware board is on
   `/dev/cu.usbmodem1101`, currently flashed with mode 4 speed firmware (volume 0.30).
3. Next: wait for Wed on whether to resume M1–M5 feature work; if resuming, use
   IDF v6.1 (`~/.espressif/v6.1/esp-idf`, env `idf6.1_py3.14_env`, GCC 15.2.0).
   Keep TTS on Core1, Core0 control; keep persistent arena pool; model @0xA20000,
   dict @0xC20000, partition table in `firmware/partitions.csv`.
4. Local setup: `scripts/bootstrap.py --no-vocos --vendor` (may need
   `SSL_CERT_FILE=/etc/ssl/cert.pem`), `scripts/build_model_partition.py`,
   `scripts/sync_wifi_secrets.py`; `~/.espressif/idf-env.json` v6.1 targets had
   `esp32s3` added locally (backup `.bak-stage2-idf61`).
5. Git: first push `cf1df7b`; speed follow-up push done after 2026-12-30 report.
   No secrets committed; vendor/build/secrets gitignored.

*Last Updated: 2026-12-30 (M0 + speed follow-up complete; M1–M5 paused)*
