# Stage 1 audit — Wu's ESP32-S3 friend test

Date: 2026-12-30
Repo: `Bruiseunderskin/cantonese-e12-tts` @ `dce4bd4` (main) + Stage 1 fixes
Scope: `docs/esp32-s3-friend-test.md` and the ESPHome build it describes.

## 1. Package contents verified

| Item | State |
| --- | --- |
| `scripts/bootstrap.py --no-vocos --esp32` | Ran OK; staged `esp32-s3/components/sanotts/` from `Ampixa/sanoTTS@fda16d2` with repository patch (`ids:` say parser, Cantonese banner, golden play). |
| Model blobs | `front_q8.bin` 194,784 B sha256 `e612a5cb…4ef84`; `model_q8.bin` 164,224 B sha256 `5d7fef54…3c97`; match `stage-manifest.json`. |
| Golden rows | `cv22-0393421b43` (42 tokens, 280 frames, 71,424 samples = 2.976 s @ 24 kHz) and `cv22-1611a6b9f9` (26 tokens, 179 frames). |
| YAML pins (original) | `bclk_pin: GPIO5`, `lrclk_pin: GPIO6`, `dout_pin: GPIO7` (repository default). |
| Secrets | `esp32-s3/secrets.yaml` created from example (gitignored). Wed filled real Wi-Fi credentials; OTA password still placeholder (OTA not tested). |

## 2. Hardware identified

- Port: `/dev/cu.usbmodem1101` (Espressif USB JTAG/serial debug unit, VID 303a PID 1001).
- Chip: ESP32-S3 (QFN56), revision v0.2, 40 MHz crystal.
- Flash: 16 MB (manufacturer 0x1c, device 0x7118, quad mode).
- PSRAM: 8 MB embedded octal PSRAM (AP_3v3).
- MAC: `10:20:ba:6f:12:80`.
- Exact dev-board silkscreen/model not captured (no photo).

## 3. Wiring decision (Wed confirmed via ask)

Stage 1 used **XiaoZhi wiring**, not repository default:

| Signal | GPIO |
| --- | ---: |
| MAX98357A BCLK | GPIO15 |
| MAX98357A LRC/WS | GPIO16 |
| MAX98357A DIN | GPIO7 |

YAML `i2s:` block changed explicitly to these pins; repository 5/6/7 not used.

## 4. Toolchain

- Homebrew `ccache` 4.14.4 at `/opt/homebrew/bin/ccache`.
- Official ESP-IDF **v5.5.4** at `~/esp/esp-idf` (symlink to `~/esp/esp-idf-v5.5.4`).
  `source ~/esp/esp-idf/export.sh` (with Python 3.12 first on PATH) reports
  `ESP-IDF v5.5.4-dirty`; `esp32s3` toolchain `xtensa-esp-elf 14.2.0_20260121`.
  The "dirty" suffix is from two pre-existing unrelated modified files
  (`components/esp_lcd/parl/esp_lcd_panel_io_parl.c`,
  `components/usb/include/usb/usb_types_ch9.h`).
- ESPHome 2026.12.3 installed via `uv tool install esphome`.
- Build ran under the v5.5.4 export environment with `IDF_CCACHE_ENABLE=1`;
  `CMakeCache.txt` records `CCACHE_ENABLE:UNINITIALIZED=1`.

## 5. Blockers found and dispositions

1. **Broken generated header (repo bug, fixed).**
   `esp32-s3/stage/sanotts_golden.h` had `#ifdef __cplusplus` / `extern "C" {`
   with no matching `#endif`, so `sanotts_golden.c` failed to compile
   (`error: unterminated #ifdef`). Root cause in
   `scripts/generate_esp32_stage.py`: the insert at line 164 omitted `#endif`.
   Fixed generator and patched both `esp32-s3/stage/sanotts_golden.h` and the
   staged copy in `esp32-s3/components/sanotts/`.
2. **ESPHome default framework vs forced IDF_PATH (build config, fixed).**
   ESPHome 2026.12.3 defaults to ESP-IDF 6.1.1 and enables Log V2
   (`-Wl,--wrap=esp_log_format`) based on the YAML framework version. Forcing
   `IDF_PATH=~/esp/esp-idf` (v5.5.4) without pinning the YAML version caused
   `undefined reference to __wrap_esp_log_format` at link. Added
   `version: 5.5.4` under `esp32.framework` so ESPHome generates the build for
   the actual official checkout. ESPHome warns that 5.5.4 is not its
   recommended version; accepted for Stage 1.
3. **Bootstrap SSL failure on system Python 3.14 (environment, worked around).**
   `python3 scripts/bootstrap.py` failed with
   `CERTIFICATE_VERIFY_FAILED`; re-ran with `SSL_CERT_FILE=/etc/ssl/cert.pem`.
4. **Logger routing on native USB (config changed).**
   With `hardware_uart: UART0`, app logs never appeared on `/dev/cu.usbmodem1101`
   (only bootloader logs). Switched YAML logger to `hardware_uart: USB_SERIAL_JTAG`
   and dropped `baud_rate: 921600`, so the full boot + gate log is capturable on
   the connected port. Documented in the report.

## 6. Boot label discrepancy (found, not fixed)

Boot log prints `sanoTTS on-device TTS -- voice en_us_e12nano (294,642 params,
24 kHz)` from the upstream line, because the bootstrap patch only replaced the
`Voice: en_us_e12nano, 294,642 params` string. Loaded blobs are Cantonese E12
(sha256 matched) and gate PASS proves behavior. Cosmetic follow-up.

## 7. Resolution

- [x] YAML I2S pins updated to XiaoZhi wiring (15/16/7).
- [x] Wi-Fi credentials filled by Wed in `esp32-s3/secrets.yaml`.
- [x] Rebuilt with ccache; final firmware 2,981,664 B app / 3,047,200 B factory.
- [x] Flashed over `/dev/cu.usbmodem1101`.
- [x] Captured boot + gate log: `DEVICE: gate ... ==> PASS`.
- [x] Exercised both presets + API `say` via aioesphomeapi.
- [x] Report written: `docs/esp32-s3-friend-test-report.md`.
- [x] Verified artifacts: `memory-bank/plans/2026-12-30-stage1-friend-test/verification.md`.
- [ ] Human audio recording (not possible on this bench).
- [ ] Exact board silkscreen/model (not captured).
- [ ] Pure compute RTF (no ladder run; all timings include I2S back-pressure).
- [ ] OTA test with a real OTA password.
