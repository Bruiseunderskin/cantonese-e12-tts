# ESP32-S3 friend test report — Stage 1

Date: 2026-12-30
Repo: `Bruiseunderskin/cantonese-e12-tts` @ `dce4bd4` + local build fixes below
Test owner: Wed (hardware + listening), agent (build, flash, API test, log capture)
Source doc: `docs/esp32-s3-friend-test.md`

## Verdict

**PASS** on the tested ESP32-S3-N16R8 board with XiaoZhi wiring.

- Boot-time correctness gate: `==> PASS` (`corr=0.985955`, `rms_ratio=1.013893`).
- Both preset buttons and the API `say` action return `rc=0` and synthesize audio.
- Listener (Wed) confirms the Cantonese phrases were **heard clearly**; timbre has the
  already-known **電音 (electronic/robotic)** residual from the 143,682-parameter
  TinyVocos decoder (README limitation: the acoustic student itself is cleaner; full
  Vocos decodes cleanly). No silence, no reboot, no clipping/gaps reported.
- Stage 2 (ESP-IDF architecture rewrite) may start; it has **not** been started here.

Caveats that keep this from being a full production sign-off are listed in
[§7 Findings and caveats](#7-findings-and-caveats).

## 1. Hardware and wiring

| Item | Observed |
| --- | --- |
| Board | ESP32-S3 dev board, USB-Serial/JTAG port `/dev/cu.usbmodem1101`; exact board silkscreen/model not recorded |
| SoC | ESP32-S3 (QFN56), revision **v0.2**, 2 cores, 40 MHz crystal |
| Flash | **16 MB**, manufacturer `0x1c`, device `0x7118`, quad (4 data lines), 3.3 V eFuse |
| PSRAM | **8 MB** embedded octal PSRAM (AP_3v3); detected and initialized as octal @ 80 MHz |
| MAC | `10:20:ba:6f:12:80` |
| Speaker path | MAX98357A I2S amplifier + 8 Ω speaker (as documented) |

Wiring used for this run — **XiaoZhi wiring**, not the repository default:

| Signal | GPIO |
| --- | ---: |
| MAX98357A BCLK | **GPIO15** |
| MAX98357A LRC / WS | **GPIO16** |
| MAX98357A DIN (ESP DOUT) | **GPIO7** |

The YAML `sanotts.i2s` block was changed explicitly from `5/6/7` to `15/16/7`
and annotated with this decision. Repository default pins were never used.

## 2. Build

| Item | Value |
| --- | --- |
| ESPHome | 2026.12.3 |
| ESP-IDF | **v5.5.4** at `~/esp/esp-idf` (official path), pinned in YAML (`framework.version: 5.5.4`) |
| Toolchain | `xtensa-esp-elf` 14.2.0_20260121 (IDF v5.5.4 tools) |
| ccache | Homebrew ccache 4.14.4; `CCACHE_ENABLE:UNINITIALIZED=1`; 2,530 cacheable calls / 1,300 hits after all builds |
| Firmware | `cantonese-e12-s3.bin` / `firmware.ota.bin` 2,981,664 B; `firmware.factory.bin` 3,047,200 B |
| Size report | RAM 215,771 / 341,760 B (63.1 %); Flash 2,981,543 / 8,126,464 B (36.7 %); app partition 63 % free |
| Build config hash | `0x538f3495`, compiled 2026-12-30 13:52:03 +0800 |

Build-time repo fixes required before the first successful build:

1. `esp32-s3/stage/sanotts_golden.h` (and its staged copy in
   `esp32-s3/components/sanotts/`) was missing `#endif` after `extern "C" {`,
   causing `error: unterminated #ifdef` while compiling `sanotts_golden.c`.
   Fixed `scripts/generate_esp32_stage.py` and the generated header.
2. `esp32-s3/sanotts-cantonese-s3.yaml`:
   - `framework.version: 5.5.4` added so ESPHome generates for the official
     v5.5.4 checkout (the default 6.1.1 + forced `IDF_PATH` 5.5.4 mismatched Log V2
     and failed linking with `undefined reference to __wrap_esp_log_format`).
   - `logger.hardware_uart` changed `UART0` → `USB_SERIAL_JTAG` because this board
     exposes only native USB-Serial/JTAG; with `UART0` the app never logged to the
     connected port.

## 3. Results

### 3.1 Boot log summary

Full log: `docs/evidence/serial-boot-gate-2026-12-30.log`.

- `DEVICE: heap[setup] internal_free=170412 internal_largest=126976 psram_free=8376336 psram_largest=8257536`
- `DEVICE: g2p workspace=18648 B, self-check produced 7 ids`
- Wi-Fi connected to `<redacted-ssid>` on first attempt.
- `DEVICE: heap[esphome-up] internal_free=170064 internal_largest=126976 psram_free=8375432 psram_largest=8257536`
- Gate started right after Wi-Fi came up (not a 15 s delay on this board).
- `DEVICE: gate samples_compared=71424 corr=0.985955 rms_ratio=1.013893 ==> PASS`

### 3.2 Correctness gate (boot and on-demand via API)

Thresholds: `corr > 0.98`, `0.80 < rms_ratio < 1.25`. Host reference:
`corr 0.987887`, `rms_ratio 0.995239`, `arena_peak 84208`.

| Metric | Boot gate | API `run_gate` button |
| --- | ---: | ---: |
| rc / tokens / frames / samples | 0 / 42 / 280 / 71,424 | 0 / 42 / 280 / 71,424 |
| audio_s | 2.9760 | 2.9760 |
| us | 3,395,136 | 3,370,969 |
| rtf (includes I2S playback) | 1.1408 | 1.1327 |
| arena_bytes / arena_peak | 110,992 / 84,208 | 94,608 / 84,208 |
| arena_internal | 1 | 1 |
| heap before (free/largest) | 170,064 / 126,976 | 165,748 / 110,592 |
| heap at peak (free/largest) | 59,068 / 31,744 | 71,136 / 31,744 |
| heap after (free/largest) | 166,840 / 110,592 | 166,108 / 110,592 |
| macs_simd / macs_scalar | 71,135,936 / 0 | 71,135,936 / 0 |
| rms | 0.035653 | 0.035653 |
| psram_free | 8,375,432 | 8,371,116 |
| corr / rms_ratio | 0.985955 / 1.013893 | 0.985955 / 1.013893 |
| Verdict | **PASS** | **PASS** |

`macs_scalar=0` with `arena_internal=1` means the SIMD weight-staging path ran
without an `ARENA-STARVED` warning.

### 3.3 Preset buttons and API `say`

API client session log: `docs/evidence/api-session-2026-12-30.log`.
All runs used the final firmware with Wi-Fi and API connected.

| Run | tokens | frames | samples | audio_s | us | rtf* | arena_bytes | arena_peak | macs_simd / scalar | rms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Preset "Play Cantonese test" | 42 | 265 | 67,584 | 2.8160 | 3,176,739 | 1.1281 | 94,608 | 84,208 | 67,117,536 / 0 | 0.035302 |
| Preset "Play short Cantonese test" | 22 | 142 | 36,096 | 1.5040 | 1,688,390 | 1.1226 | 94,608 | 76,528 | 35,310,528 / 0 | 0.038528 |
| API `say` (`ids:` "多謝咁多位") | 22 | 142 | 36,096 | 1.5040 | 1,686,059 | 1.1210 | 94,608 | 76,528 | 35,310,528 / 0 | 0.038528 |

Heap (free/largest) for the same runs:

| Run | before | at peak | after | psram_free |
| --- | --- | --- | --- | ---: |
| Preset Cantonese | 165,948 / 110,592 | 71,336 / 31,744 | 165,948 / 110,592 | 8,374,252 |
| Preset short | 165,648 / 110,592 | 71,036 / 31,744 | 166,040 / 110,592 | 8,372,680 |
| API `say` | 165,572 / 110,592 | 70,960 / 31,744 | 165,964 / 110,592 | 8,372,616 |

\* Component source explicitly warns: `DEVICE: say us/rtf above INCLUDE I2S
back-pressure -- not a compute figure`. In this patched friend-test build the gate
also writes to I2S, so all `us`/`rtf` values above are playback-inclusive, not pure
compute RTF. With `ladder_on_boot: false` no pure-compute ladder figure was measured
in Stage 1.

### 3.4 Wi-Fi / API effect on memory

- Wi-Fi association only: internal free 170,412 → 170,064 B; largest free block
  stayed 126,976 B; PSRAM free 8,376,336 → 8,375,432 B.
- Adding an API client connection: largest internal free block dropped
  126,976 → 110,592 B; gate `arena_bytes` dropped 110,992 → 94,608 B
  (`largest - 16,000 + 16`; ESPHome parses `16kB` as 16,000 B).
- `arena_peak` stayed **84,208 B** (identical to the host reference) in both cases —
  Wi-Fi/API reduced headroom, not the model's peak requirement.

### 3.5 Audio

- Wed heard the golden phrase and preset phrases **clearly** through the speaker.
- Timbre: 電音 (electronic/robotic). Known limitation already documented in the
  README: the 143,682-parameter TinyVocos decoder is the weak link; the acoustic
  student is much cleaner with full Vocos. Not a new finding or Stage 1 regression.
- No gaps, clipping or reboots reported. No audio recording was captured (no
  microphone/ADC capture path configured on the bench).
- Audio playback and `run_gate`/`say` block the ESPHome main loop for ~3.2–3.4 s;
  the API logs `api took a long time for an operation (... ms), max is 50 ms`.
  Expected for Stage 1 single-loop component; Stage 2 moves TTS/I2S to Core 1.

## 4. Host tokenisation used

```text
$ uv run --with cmudict --with ToJyutping python scripts/tokenize_for_esp32.py --ids-only "多謝咁多位"
ids:1,15,60,84,4,26,48,89,4,19,42,86,4,15,60,84,4,25,40,89,4,2
```

Matches the README example; sent to the ESPHome API action `say`.

## 5. Exact reproduction steps

```bash
cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts

# 1) Stage component from upstream (network)
SSL_CERT_FILE=/etc/ssl/cert.pem python3 scripts/bootstrap.py --no-vocos --esp32

# 2) secrets.yaml: wifi_ssid/wifi_password/api_key/ota_password (gitignored)

# 3) YAML for this board: framework.version 5.5.4, I2S 15/16/7,
#    logger.hardware_uart USB_SERIAL_JTAG

# 4) Build with official ESP-IDF v5.5.4 + ccache
env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
  PATH="/tmp/idfpy:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
  bash -c '
    cd ~/esp/esp-idf && source ./export.sh
    export IDF_CCACHE_ENABLE=1 ESPHOME_CCACHE_ENABLE=1
    cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts
    esphome compile esp32-s3/sanotts-cantonese-s3.yaml
  '

# 5) Flash
#    (same activated env)
esphome upload esp32-s3/sanotts-cantonese-s3.yaml --device /dev/cu.usbmodem1101

# 6) Serial boot + gate log (115200 on native USB)
#    open /dev/cu.usbmodem1101 with pyserial, reset the chip, capture 45 s

# 7) API buttons / say: aioesphomeapi from esphome's venv at <device-ip>:6053
#    with noise_psk = secrets.api_key; press button keys:
#    1775013795 Play Cantonese test
#    784857805  Play short Cantonese test
#    31599696   Run correctness gate
#    service say(message="ids:...")
```

## 6. Evidence files

- `docs/evidence/serial-boot-gate-2026-12-30.log` — raw bootloader + app serial
  log from reset through gate (SSID/BSSID redacted).
- `docs/evidence/api-session-2026-12-30.log` — timestamped API log for
  `run_gate`, both presets and `say` with measurements.
- `docs/evidence/board-probe-2026-12-30.txt` — esptool `read_mac`/`flash_id` output.

## 7. Findings and caveats

1. **Fixed:** `sanotts_golden.h` missing `#endif` (generator bug) blocked all builds.
2. **Cosmetic upstream/boot label:** the boot banner still prints
   `sanoTTS on-device TTS -- voice en_us_e12nano (294,642 params, 24 kHz)` because the
   bootstrap patch only replaced the `Voice: en_us_e12nano, ...` string elsewhere.
   The loaded blobs are the Cantonese E12 blobs (199,784 B front + 164,224 B decoder,
   sha256 matched `stage-manifest.json`) and the golden Cantonese gate PASSes.
   Fix the patch string in a follow-up so logs do not misreport the voice.
3. **Logger routing:** with `hardware_uart: UART0`, app logs never appeared on the
   native USB port; switched to `USB_SERIAL_JTAG` for this bench. If someone uses the
   board's separate UART0 USB port, revert or set per bench.
4. **RTF is playback-inclusive:** all `rtf` values above include I2S back-pressure
   (`~1.12–1.14`). Pure synthesis compute RTF was not measured because
   `ladder_on_boot` is `false` and this patch plays gate audio through I2S.
   Stage 2 must measure compute RTF separately (component comment says the ladder is
   the compute figure).
5. **Gate timing:** gate ran immediately after Wi-Fi came up, not after ~15 s as the
   friend-test doc suggests.
6. **Blocking synthesis:** ~3.4 s main-loop stall during gate/say triggers ESPHome
   `api took a long time` warnings. Expected until the Stage 2 Core 0/Core 1 split.
7. **`say` has no frozen durations:** preset/API `say` uses the learned duration
   student (frames 265 for 42 tokens vs 280 in the golden override).
8. **OTA password** in local `secrets.yaml` is still the placeholder from this
   bring-up; OTA was not exercised. Set a real OTA password before relying on OTA.
9. **Audio recording / exact board model:** no audio recording was made and the
   board silkscreen/model was not captured; these are the only requested measurement
   items not recorded.
10. **Framework pin:** ESPHome 2026.12.3 warns that ESP-IDF 5.5.4 is not its
    recommended version (6.1.1); it was pinned to match the official
    `~/esp/esp-idf` checkout requested for this test. Keep or revisit in Stage 2.

## 8. Stage gate

- Gate PASS + audio plays: **yes** → Stage 2 ESP-IDF architecture + local TTS may
  begin.
- Blockers carried forward: none for Stage 1; items in §7 are Stage 2 inputs
  (compute RTF benchmark, non-blocking Core 1 TTS/I2S, log label fix, OTA password).
