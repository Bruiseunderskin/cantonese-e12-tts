# Verification — Stage 1 friend test

Date: 2026-12-30
Verdict: **Passed** (ESPHome friend-test gate)

| # | Requirement | Check / evidence | Result |
| --- | --- | --- | --- |
| 1 | Build ESPHome firmware with ESP-IDF official path + ccache | `esphome compile` with `IDF_PATH=~/esp/esp-idf` (v5.5.4), `IDF_CCACHE_ENABLE=1`; exit 0; `CMakeCache.txt` `CCACHE_ENABLE:UNINITIALIZED=1`; ccache 2,530 cacheable / 1,300 hits | PASS |
| 2 | Fix build blocker in generated header | `sanotts_golden.h` missing `#endif`; fixed `scripts/generate_esp32_stage.py` + staged header; compile succeeds | PASS |
| 3 | Board identification | esptool: ESP32-S3 QFN56 rev v0.2, 16 MB flash, 8 MB octal PSRAM, MAC `10:20:ba:6f:12:80` (`docs/evidence/board-probe-2026-12-30.txt`) | PASS |
| 4 | Wiring recorded, not mixed | XiaoZhi wiring BCLK=15, LRC=16, DIN=7 set explicitly in YAML; repository 5/6/7 not used | PASS |
| 5 | Flash | `esphome upload ... --device /dev/cu.usbmodem1101`: hash verified, hard reset | PASS |
| 6 | Boot: ESPHome + WiFi + logger + component | Serial log: setup ok, WiFi `Connected`, `sanotts` heap lines, `g2p workspace=18648 B, self-check produced 7 ids` (`docs/evidence/serial-boot-gate-2026-12-30.log`) | PASS |
| 7 | Golden gate PASS | Boot gate: `samples_compared=71424 corr=0.985955 rms_ratio=1.013893 ==> PASS`. On-demand gate same corr/rms | PASS |
| 8 | Audio plays (golden + presets + API say) | User confirmed heard clearly, timbre 電音 as expected; all rc=0 | PASS |
| 9 | Preset buttons | API button keys 1775013795 / 784857805 pressed: both `DEVICE: say rc=0`, reports captured (`docs/evidence/api-session-2026-12-30.log`) | PASS |
| 10 | Host tokenisation + API `say` | `tokenize_for_esp32.py --ids-only "多謝咁多位"` output sent to `say` service; `DEVICE: say ... -> 22 phoneme ids`, rc=0 | PASS |
| 11 | Measurements captured | Tokens/frames/samples/audio_s/us/rtf/arena/heap/macs/rms/psram recorded in report §3 | PASS |
| 12 | WiFi/API effect on arena | Boot gate (WiFi, no API): arena_bytes 110,992 / peak 84,208; API-connected gate: 94,608 / peak 84,208 | PASS |
| 13 | Report written | `docs/esp32-s3-friend-test-report.md` | PASS |

## Not measured / limits

- Audible artifact recording (no mic capture path; listener observation only).
- Exact board silkscreen/model.
- Pure compute RTF without I2S back-pressure (`ladder_on_boot: false`; gate also plays
  via I2S in the patched build). Reported RTF ≈1.12–1.14 includes playback.
- OTA transfer/rollback (not exercised; local OTA password still placeholder).

## Commands run after last edit

Build/flash/tests were run after the last code/config edits (`sanotts_golden.h`,
`generate_esp32_stage.py`, YAML pins/version/logger). Report/evidence docs were
written after the hardware run; no code changed after the verified build.
