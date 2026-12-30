# Stage 1 test plan — ESPHome friend test

Date: 2026-12-30
Source of truth: `docs/esp32-s3-friend-test.md` (do not add Stage 2 features).

## Preconditions

- Board: ESP32-S3-N16R8 on `/dev/cu.usbmodem1101`, MAC `10:20:ba:6f:12:80`.
- Wiring: XiaoZhi I2S — BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7.
- `esp32-s3/secrets.yaml` contains real Wi-Fi SSID/password, OTA password, API key
  (never printed or committed).
- ESPHome 2026.12.3, ESP-IDF v5.5.4 (`~/esp/esp-idf`), ccache 4.14.4.

## Build (CC-1)

```bash
env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
  PATH="/tmp/idfpy:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
  bash -c '
    cd ~/esp/esp-idf && source ./export.sh
    export IDF_CCACHE_ENABLE=1 ESPHOME_CCACHE_ENABLE=1
    cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts
    esphome compile esp32-s3/sanotts-cantonese-s3.yaml
  '
```

Expected: exit 0, `firmware.bin` / `firmware.ota.bin` produced under
`esp32-s3/.esphome/build/cantonese-e12-s3/build/`; `ccache -s` shows cache activity
and `CMakeCache.txt` contains `CCACHE_ENABLE:UNINITIALIZED=1` (or equivalent) with
compile rules launched via ccache.

## Test cases

### T1 — Boot & configuration

- Flash with `esphome upload esp32-s3/sanotts-cantonese-s3.yaml --device /dev/cu.usbmodem1101`
  (or `esptool write_flash` of the generated merged image).
- Capture serial log from reset (at least 60 s to cover boot + delayed gate).
- Pass: ESPHome boots; logs WiFi/OTA/API/logger + `sanotts` config lines
  (`Voice: cantonese_e12, 299,472 params`, flash weight sizes, arena reserve,
  I2S pins 15/16/7); PSRAM initialized; no boot loop/panic.

### T2 — G2P self-check

- Pass: log line `DEVICE: g2p workspace=..., self-check produced ... ids`.

### T3 — Correctness gate (delayed ~15 s after boot)

- Expected log lines:
  - `HOST-REF: gates are corr > 0.98 and 0.80 < rms_ratio < 1.25`
  - `DEVICE: gate samples_compared=71424 corr=<x> rms_ratio=<y> ==> PASS|FAIL`
  - `DEVICE: gate ...` synthesis report with tokens=42, frames=280, samples=71424,
    audio_s≈2.976, us, rtf, arena_bytes, arena_peak, heap before/at-peak/after.
- Pass: `==> PASS`, corr > 0.98, 0.80 < rms_ratio < 1.25; record exact numbers;
  also record `macs_simd`/`macs_scalar` (arena staged check) and `psram_free`.
- Fail: record full log and check wiring/power/PSRAM first (per brief, do not hide
  a Stage 1 failure).

### T4 — Audible golden phrase

- On gate pass the patched component plays the golden PCM through I2S.
- Pass: listener hears Cantonese phrase `港交所想學人哋倫交所` without obvious gaps.
- Record: audible yes/no, artifacts/clipping/reboots; note that no bench microphone
  capture path exists, so this is listener observation unless audio is recorded.

### T5 — Dashboard preset buttons

Trigger via ESPHome native API (aioesphomeapi client using `api_key` from secrets):
1. `Play Cantonese test`
2. `Play short Cantonese test`
3. `Run correctness gate` (optional repeat)

- Pass: each press logs `DEVICE: say "<ids:...>" -> N phoneme ids` and a complete
  `DEVICE: say ...` report; hear two Cantonese phrases. Note per component source that
  `say` durations include I2S back-pressure (RTF ≈1 not pure compute).

### T6 — Arbitrary host tokenised input via API `say` action

- Host: `python3 scripts/tokenize_for_esp32.py --ids-only "多謝咁多位"` or
  `"你今日想去邊度？"`.
- Send returned `ids:...` string to API action `say`.
- Pass: log shows `DEVICE: say "ids:..." -> N phoneme ids` and synthesis report +
  audible playback; compare token IDs with host tool output.

### T7 — Measurements capture

For each `say`/gate report collect:
- `tokens`, `frames`, `samples`, `audio_s`, `us`, `rtf`, `arena_bytes`, `arena_peak`,
  `heap_before_free/largest`, `heap_at_peak_free/largest`, `heap_after_free/largest`,
  `macs_simd`, `macs_scalar`, `rms`, `psram_free`; plus `DEVICE: heap[...]` lines
  (setup, esphome-up) and `spiram_free/largest`.

Note: the memory ladder (`ladder_on_boot`) is `false` in YAML, so pure compute timing
without I2S back-pressure is not part of this Stage 1 run unless separately triggered.

## Evidence to store

- Raw serial/API log: `docs/evidence/esp32-s3-friend-test-2026-12-30.log` (secrets
  stripped: no Wi-Fi password / OTA password / API key).
- Board probe output: `esptool chip_id` + `flash_id` results.
- Build summary: firmware size, ccache stats, toolchain versions.

## Non-automatable / needs human

- Audible artifact / gap / clipping judgement.
- Audio recording (no ADC/mic path configured).
- Exact board silkscreen/model.
- Field conditions: PSU/USB cable, ambient noise, speaker.

## Gate to Stage 2

- Gate PASS + audio plays => Stage 2 ESP-IDF rewrite may start.
- Gate FAIL => diagnose wiring/power/PSRAM/model data/I2S before any ESP-IDF work.
