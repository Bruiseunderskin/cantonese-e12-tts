# Stage 2 ESP-IDF firmware (`firmware/`)

Official **ESP-IDF v6.1** (`~/.espressif/v6.1/esp-idf`, tag v6.1, commit
`fff9895c82d744c7237be8847347bdd1b07c6643`) project for ESP32-S3-N16R8.
This tree now contains the **M1–M5** TTS application (on-device G2P, Core0/Core1
TTS/audio, serial console, HTTP API, mobile website, clause streaming, hardening,
benchmark) plus the **Stage 3 STT source implementation** (mic I2S RX, energy VAD,
factorized int8 STT runtime, reverse-lexicon decoder, text-only streaming dialogue,
serial/API/web surfaces). Stage 3 is host-tested/compile-checked only; see
`docs/stage3-implementation-report.md` for its blocked M0/hardware gates. Stage 1
ESPHome v5.5.4 is the historical baseline only.

See **`docs/stage2-m1-m5-report.md`** for gates, evidence, benchmark tables and
known limitations.

## Layout

| Path | Purpose |
| --- | --- |
| `main/app_main.c` | boot, OTA validity, model/dict load, meta, WiFi STA/AP fallback, tasks, serial console |
| `main/config.h` | pins, ring/task sizes, timeouts, volume default (30%) |
| `main/log_ring.{c,h}` | non-blocking structured log ring drained on Core0 |
| `main/normalize.{c,h}` | strict UTF-8 validation + bounded clause splitting (≤24 clauses, ≤40 cps hard split) |
| `main/dict.{c,h}` | `dict` partition mmap + bounds/version/SHA-256 validation + lookups |
| `main/g2p.{c,h}` | on-device Cantonese G2P (longest phrase then char; punctuation; unknown log+skip) |
| `main/pcm_ring.{c,h}` | internal-SRAM SPSC PCM ring (10,240 samples / 427 ms, 20,480 B) |
| `main/audio_out.{c,h}` | Core1 I2S player (6×240 DMA, volume 30%, 480-sample fade, underrun counters, stop) |
| `main/tts.{c,h}` | Core1 TTS task; clause queue; persistent arena pool (88,000 B cap) |
| `main/control.{c,h}` | Core0 request/queue/busy state, say/g2p/ids/stop/volume/bench, stats |
| `main/bench.{c,h}` | M5 on-device benchmark: 5 sentences × 5 runs, null sink + on-device G2P |
| `main/web.{c,h}`, `web_assets.h` | embedded mobile page (5.6 KB, no external assets) + JSON API |
| `main/wifi_ctrl.{c,h}` | STA connect with 15 s fallback to WPA2 AP (`cantonese-e12-s3`, 192.168.4.1); never logs credentials |
| `main/model_partition.{c,h}`, `model_format.h` | `model` data-partition loader + version/SHA-256 validation |
| `main/g2p_format.h`, `g2p_inventory_v1.h` | generated dictionary format + token inventory (from `scripts/build_g2p_dict.py`) |
| `main/audio_in/audio_in.{c,h}` | Stage 3 INMP441 I2S RX (16 kHz, 32-bit → int16 PSRAM ring, off unless `listen`) |
| `main/vad/vad.{c,h}` | Stage 3 energy VAD + endpointing (silence 600 ms, max 12 s; pure C, host-testable) |
| `main/stt/` | Stage 3 STT: `stt_features` (80-mel streaming), `stt_model` (int8 causal conv 1.775M params), `stt_decode` (CTC + aux + lexicon beam), `stt.c` service, generated `stt_vocab_v1.h` |
| `main/dialogue/dialogue.{c,h}` | Stage 3 dialogue state machine: local commands + text-only streaming cloud LLM SSE → sentence-by-sentence TTS |
| `main/stt_partition.{c,h}`, `stt_format.h` | `stt`/`stt_lm` partition mmap + SHA-256/version validation; model/LM binary formats |
| `main/secrets_stt.example.h` | template for gitignored `secrets_stt.h` (LLM URL/key/model/system prompt); leave URL empty to disable cloud |
| `main/m0_bench.c`, `speed_bench.c`, `bench_fixtures.c`, `api_status.c`, `wifi_m0.c` | historical M0/speed harness sources (not linked in final app) |
| `main/third_party/ToJyutping-3.3.0-LICENSE.txt` | BSD-2-Clause licence for dictionary source data |
| `partitions.csv` | app0 0x20000 5 MB, app1 0x520000 5 MB, model 0xA20000 2 MB, dict 0xC20000 256 KB, meta 0xC60000 64 KB, stt 0xC70000 2 MiB, stt_lm 0xE70000 1 MiB, spare 0xF70000 0x90000 (dual OTA preserved) |
| `vendor/sanotts/` | gitignored, staged by `bootstrap.py --vendor`; GPL-3.0 runtime |

## Prerequisites

```bash
# Host side (root of repo)
SSL_CERT_FILE=/etc/ssl/cert.pem python3 scripts/bootstrap.py --no-vocos --vendor
python3 scripts/build_model_partition.py          # model partition image
python3 scripts/sync_wifi_secrets.py              # gitignored secrets_wifi.h (SSID/pass/AP password; values never printed)
python3 scripts/stt_vocab.py                      # Stage 3 vocab JSON + firmware/main/stt/stt_vocab_v1.h
python3 scripts/build_stt_reverse_lexicon.py      # release/stt-lm-v0/stt_lm.bin (492,036 B)
# After M1/M2 training + scripts/stt_export.py:
python3 scripts/stt_export.py --checkpoint runs/stt/checkpoint.pt --out release/stt-v0/model_stt.bin
python3 scripts/build_stt_partition.py            # padded stt/stt_lm images + flash_commands.txt
python3 -m venv /tmp/g2p-venv && /tmp/g2p-venv/bin/pip install -r requirements-g2p.txt
/tmp/g2p-venv/bin/python scripts/build_g2p_dict.py  # dict_v1.bin (245,180 B) + manifest + generated headers
```

IDF v6.1 environment (the local `~/.espressif/idf-env.json` was patched to add
`esp32s3`; backup `.bak-stage2-idf61`):

```bash
export IDF_PATH="$HOME/.espressif/v6.1/esp-idf"
export IDF_TOOLS_PATH="$HOME/.espressif"
export IDF_PYTHON_ENV_PATH="$HOME/.espressif/python_env/idf6.1_py3.14_env"
source "$IDF_PATH/export.sh"
```

## Build & flash

```bash
cd firmware
idf.py -B build_full build
idf.py -B build_full -p /dev/cu.usbmodem1101 flash          # bootloader + partition table + app0
python3 -m esptool --chip esp32s3 -p /dev/cu.usbmodem1101 -b 460800 \
  write-flash --flash-mode dio --flash-size 16MB --flash-freq 80m \
  0xC20000 ../release/g2p-dict-v1/dict_v1.bin               # dict (separate partition)
# Stage 3 (optional; TTS works if these partitions are blank): flash partition images
# built by scripts/build_stt_partition.py at 0xC70000 (stt) and 0xE70000 (stt_lm).
python3 -m esptool --chip esp32s3 -p /dev/cu.usbmodem1101 -b 460800 \
  write-flash 0xC70000 ../release/stt-v0/partitions/stt_partition.bin \
              0xE70000 ../release/stt-v0/partitions/stt_lm_partition.bin
```

Model at `0xA20000` is unchanged from M0 (`firmware/build/partition_bin/model_partition.bin` or
`python3 scripts/build_model_partition.py` output). The dict can be updated without
reflashing the app; boot validates magic/version/offset bounds/SHA-256 for both and
halts on mismatch.

`sdkconfig.defaults`: 16 MB DIO flash @80 MHz, octal PSRAM @80 MHz, `-O2` PERF,
`CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192`, `CONFIG_ESP_TASK_WDT_TIMEOUT_S=30`,
`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`, USB-Serial/JTAG console, custom
partition table.

## Run

After reset, serial prompt `>` on `/dev/cu.usbmodem1101` (115200):

| Command | Action |
| --- | --- |
| `help` | command list |
| `status` | state, WiFi mode/IP, heap/PSRAM, queue |
| `mem` | heap/min/largest, PSRAM, arena bytes/peak, main stack high-water |
| `version` / `model` | firmware/IDF/model/dict versions and sizes |
| `say <text>` | raw UTF-8 text → G2P → clause queue → Core1 TTS → I2S |
| `g2p <text>` | print chars/tokens/syllables/unknown + Jyutping + token IDs (wrapped) |
| `ids <id,id,...>` | retained ids debug path (0..130, max 176) |
| `stop` | cancel synthesis, clear queue/ring, stop I2S (also cancels bench) |
| `volume [0-100]` | show/set volume (default 30; not persisted) |
| `bench` | start M5 5×5 benchmark asynchronously (Core1, null sink) |
| `reset` | reset stats counters |
| `log level <error\|warn\|info\|debug\|none>` | structured log verbosity |
| `wifi status` / `wifi off` | IP/mode; stop radio (serial control remains; reset recovers) |
| `listen` / `listen stop` | explicit mic listen (half-duplex; refused if TTS busy/unavailable); `stop` also cancels |
| `stt` / `stt status` | print STT status JSON (state, mic, partial/text, confidence, RTF, latencies, dialogue state) |
| `chat <text>` / `dialogue <text>` | M6 text-only LLM test path (bypasses STT; requires `secrets_stt.h`; offline commands still work) |

Default volume **0.30** (Wed: 0.75 too loud).

### HTTP API + website (`http://<ip>/`, port 80)

- `GET /` — embedded mobile page. Raw text only; browser never tokenises.
- `GET /api/status` — JSON state/busy/queue/ring/volume/model/dict/heap/PSRAM/WiFi/stats/bench.
- `POST /api/say` — raw UTF-8 `text/plain`, ≤512 B; 200 `{request_id,clauses,tokens,unknown}`, `409` busy, `400` invalid/empty/oversize.
- `POST /api/g2p` — raw UTF-8 text → `{chars,tokens,jyutping,ids,unknown}`; `400` invalid.
- `POST /api/bench` — start 5×5 benchmark; `409` busy/already running.
- `POST /api/stop` — stop active speech/bench.
- `POST /api/volume` — body `30` or `{"volume":30}`; 0–100.
- `GET /api/stt` — `{"ok":true,"stt":{...},"dialogue":{...}}` (state, mic flag, partial/text, confidence, latency, RTF, errors).
- `POST /api/listen` — explicit listen trigger; `409` busy/half-duplex, `503` STT unavailable.
- `POST /api/dialogue` — raw UTF-8 text-only cloud LLM test path (sentences stream to TTS); `503` if `STT_LLM_URL` is empty.
- `POST /api/stop` also cancels STT listening and in-flight dialogue. Mic is off unless `POST /api/listen` or serial `listen`.

POST requires exact same-host `Origin` if an Origin header is present; cross-site
Origins get `403`. No authentication and plain HTTP: LAN/phone use only, do not
expose to untrusted networks. Logs/API/site never contain WiFi/AP/API secrets.

## Host oracle & tests

- `scripts/g2p_reference.py <text...>` (stdlib only) reads `release/g2p-dict-v1/dict_v1.bin`
  and mirrors `g2p.c`; used to verify device serial/API G2P parity
  (`docs/evidence/stage2-m2-g2p-parity-*`).
- `docs/evidence/stage2-m3-api-tests-2026-12-30.log` — HTTP status codes, UTF-8 rejection,
  busy 409, cross-origin 403, volume edge cases.
- `docs/evidence/stage2-m3-user-sentence-fix-2026-12-30.log` / `.json` — 12-clause,
  100-char sentence: 200, unknown 0, 24.064 s audio, 0 underruns (fixes old 8-clause limit
  and missing 為/吃 glyphs).
- `docs/evidence/stage2-m4-*` — long clause streaming, stop mid-play, WiFi off/reboot
  recovery, meta erase/rewrite/read, boot/serial logs.
- `docs/evidence/stage2-m5-bench-serial-2026-12-30.log` + `stage2-m5-summary-2026-12-30.json`
  — raw 25 runs + summaries (RTF ≈0.274–0.289, arena_peak 84,208, `scalar=0`).

## Memory and known limits

- Persistent internal arena capped at **88,000 B** (runtime peak 84,208 B, SIMD resident);
  PCM ring 20,480 B; log ring 12×~272 B. Idle heap ≈19–20 KB internal, PSRAM ≈8.31 MB.
- Bench starts only when idle and requires ~8 KB internal stack; if internal heap
  is exhausted `/api/bench` returns 409 and logs `task create failed`.
- AP fallback, OTA rollback, data A/B update and fade acoustics have specific test
  limits listed in `docs/stage2-m1-m5-report.md` §7.
- Stage 3 STT/dialogue are implemented in source + host checks only. No trained STT
  weights are committed (`release/stt-v0` appears only after real training); M0 gate
  remains FAIL/BLOCKED (gold set 0/300, licence ledger, heap/kernel real-device tests).
  Hardware RTF/heap/half-duplex and live cloud LLM remain unverified; see
  `docs/stage3-implementation-report.md` for exact unblock steps.
- STT runtime uses int8 weights × float32 activations (scalar C loops), not yet the
  vendor PIE SIMD path; projected RTF is NOT claimed <0.8 until measured on device.
- VAD is energy-based (20 ms frames, adaptive noise floor, 600 ms endpoint, 12 s max);
  ESP-SR VADNet/AFE can replace it behind the same interface after licence/runtime audit.
- Reverse lexicon + bigram LM is built from `dict_v1.bin` + a small built-in command
  list, not a trained corpus LM; homophone quality is limited accordingly.
- Cloud LLM sends recognised UTF-8 text only over HTTPS (cert bundle), never audio.
  `secrets_stt.h` is gitignored; empty URL disables cloud (offline local commands still
  work: 停/停止/大聲/細聲/再講/重播/狀態).
