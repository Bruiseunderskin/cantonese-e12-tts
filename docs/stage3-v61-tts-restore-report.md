# Stage 3 — Restore TTS sound on the STT firmware (IDF v6.1, 2026-12-31)

## Scope and result

Board: ESP32-S3 N16R8, MAC `10:20:ba:6f:12:80`, `/dev/cu.usbmodem1101`.
Branch `stage3-stt-handoff`, base HEAD `6502d02` plus the working-tree changes below.

The Windows-built Stage 3 test app used temporary TTS vendor stubs (speaker silent).
On the Mac the real `firmware/vendor/sanotts` sources and ESP-IDF v6.1 were available,
so the Stage 3 app was rebuilt with real vendor + STT + G2P and flashed **app-only** at
`0x20000` (model/dict/stt/stt_lm partitions untouched).

- App: `firmware/build_stage3_v61/cantonese-e12-s3.bin`, 998,800 B (`0xf3d90`),
  81% free in the 5 MiB app slot.
- Wed confirmed the speaker is **audible** after replaying `say 多謝咁多位` and
  `say 你好` on 2026-12-31 (post-rewire); both runs logged `underruns=0`, `scalar=0`.
- Flash: `write-flash 0x20000` → `Wrote 998800 bytes ... Verifying written data...
  Hash of data verified.`
- Partition table on board and in build identical: sha256
  `f67d365474ea93326cfcb90808b985a6c79f986e6af71b91215876bdf05c469f`.
- Pre-flash partition contents matched release blobs: dict (245,180 B),
  stt model (1,813,496 B), stt_lm (492,036 B).
- Pre-flash app0 backup: `~/data/cantonese-stt/board/pre-tts-app0-2026-12-31.bin`
  (5 MiB, sha256 `70f1607bcf0171101d68d178b7873820cec171d143a1e41d7d8d143976b6477c`).
- Full pre-Stage-3 board backup remains on the Windows desktop at
  `D:/stt-data/board/board-com6-backup-2026-12-31.bin`.

## Code changes

1. **TTS failed-synthesis cleanup (open-fix 3)**
   - `audio_out.c/.h`: added `s_failed` flag / `audio_out_request_failed()`;
     `audio_out_fail()` marks the request failed; `audio_out_request_done()` returns
     false when failed.
   - `control.c`: `control_tick()` clears `s_active_id` as an error on failed synth
     (and on a request that ended idle without any playback), so `control_is_busy()`
     no longer sticks at `state=synth busy=true` until `/api/stop`.
2. **ESP-IDF v6.1 build compatibility**
   - `dict.c`, `stt_partition.c`: mbedtls 4 no longer exposes `mbedtls/sha256.h`;
     switched SHA-256 to PSA (`psa_crypto_init` + `psa_hash_compute(PSA_ALG_SHA_256, …)`).
   - `dialogue.c`: replaced truncation-prone `strncpy` patterns with `snprintf`
     (GCC 15 in IDF v6.1 treats `-Wstringop-truncation` as an error).
3. **Internal DRAM reclaim so the TTS arena fits after WiFi**
   - First IDF v6.1 flash booted through WiFi then halted:
     `[ERROR] arena too small largest=98304` (arena needs > 100,224 B).
   - Cause: Stage 3 static DRAM was +12,589 B vs Stage 2 (`s_ctc` 7,036 B,
     `s_sent` 3,072 B, `s_last_reply` 1,024 B, etc.) plus log task stack +4 KiB.
   - Moved `s_ctc`, `s_sent`, `s_last_reply` to PSRAM (heap_caps_calloc).
     Static DRAM now 121,395 B vs Stage 2 119,681 B (+1,714 B).

## Proof of Evidence

| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| App boots to ready with real vendor + STT | `docs/evidence/stage3-v61-tts-restore-boot-2026-12-31.log` | device run 2026-12-31 | PASS |
| TTS arena allocated internal, SIMD path | boot log: `arena_pool bytes=88000 internal=1`, `free_after=61436`; serial `mem`: arena=88000 peak=76528, heap_free=13872 | device run 2026-12-31 | PASS |
| Model/dict/meta/STT/LM integrity | boot log: model `sha256_ok=1`, dict `sha256_ok=1`, `meta match=1`, stt `sha256_ok=1`, lm `sha256_ok=1` | device run 2026-12-31 | PASS |
| G2P unaffected | serial `g2p 你好` → `nei5 hou2`, 10 tokens, unknown=0 | serial log | PASS |
| TTS real-vendor synthesis + I2S playback | `say 多謝咁多位` 22 tokens, frames=142, samples=36096, synth_us=1225258, first_pcm_ms=196.4, `simd=35310528 scalar=0`, I2S `underruns=0`, status `req=1 done=1`; `say 你好` 10 tokens, frames=73, samples=18432, `simd=15877920 scalar=0`, `underruns=0`; replay id=3/id=4 also `underruns=0` | serial log + Wed listening | PASS (Wed confirmed audible 2026-12-31) |
| STT hardware decode after changes | `POST /api/stt/pcm` 3 s clip → `tokens=8 rtf=0.8066 conf=0.8271 text="過都好好奇件解你"`, `mic_overruns=0`; final JSON in `stage3-v61-tts-restore-stt-final-2026-12-31.json` | device run 2026-12-31 | PASS (quality unchanged) |
| STT model hot reload | `POST /api/stt/reload` → `{"ok":true,"reloaded":true}` | `stage3-v61-tts-restore-stt-reload-2026-12-31.json` | PASS |
| Failed-synth cleanup | Code path reviewed + compiled; not triggered on hardware because real vendor succeeds | n/a | IMPLEMENTED, runtime path not exercised |
| M5 RTF < 0.8 gate | Measured STT RTF 0.8066 (3 s CV clip), marginal miss vs < 0.8 | stt final JSON | NOT PASS (0.8066) |
| M0 production gates / gold set / licence | unchanged from handoff | `docs/stage3-m0-m6-status.md` | still FAIL / deferred |

## Limitations / open items

- Live **Listen** with actual user speech (open-fix 2) was not retested here; only
  PCM/VAD decode path and ambient/status paths were exercised.
- Silent speaker → real synthesis output (logged samples/underruns=0); Wed confirmed
  audible after replaying on 2026-12-31.
- STT RTF is 0.8066 on this clip vs the < 0.8 M5 target (marginally above).
- Model quality unchanged: R3 experimental (English code-switch still fails).
- `/api/stt/reload` only reloads the current flash partition, not upload/select.

## Reproduction

```bash
# build (Mac, IDF v6.1, real firmware/vendor/sanotts)
env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
  PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
  IDF_TOOLS_PATH="$HOME/.espressif" \
  IDF_PYTHON_ENV_PATH="$HOME/.espressif/python_env/idf6.1_py3.14_env" \
  bash -lc 'cd ~/.espressif/v6.1/esp-idf && source ./export.sh >/dev/null 2>&1; \
    cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts/firmware && \
    idf.py -B build_stage3_v61 build'

# flash app only (preserves model/dict/meta/stt/stt_lm)
~/.espressif/python_env/idf6.1_py3.14_env/bin/esptool --chip esp32s3 \
  --port /dev/cu.usbmodem1101 --baud 921600 write-flash 0x20000 \
  firmware/build_stage3_v61/cantonese-e12-s3.bin
```
