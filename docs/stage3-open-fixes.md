# Stage 3 current state and fixes still needed — 2026-12-31

Branch: `stage3-stt-handoff`; board: COM6 (ESP32-S3 rev v0.2, 16 MB flash / 8 MB PSRAM).
Full original flash backup (Stage 2 TTS): `D:/stt-data/board/board-com6-backup-2026-12-31.bin`
(sha256 `60b1a13f...`).

## Working / verified now

- STT firmware path compiled (IDF v5.5.3 compile-only with temporary vendor stubs, exit 0;
  app `cantonese-e12-s3.bin` 0xe4200) and flashed to COM6 at 0x20000; `stt` model partition
  @0xC70000 (R3 int8 1,813,496 B) and `stt_lm` @0xE70000 preserved.
- Model is **not compiled into firmware**: boot maps `stt` flash partition, validates SHA-256,
  copies blob to PSRAM (`model_blob=1813496 model_src=psram sha256_ok=1`).
- Hot reload endpoint `POST /api/stt/reload` + webpage button「重新載入模型」 works:
  `{"ok":true,"reloaded":true}`, log `model reload ok bytes=1813496`.
- Webpage `http://192.168.4.1/` (AP SSID `cantonese-e12-s3`, password `example-ap-password`)
  shows TTS and STT on the same page and polls `/api/status` and `/api/stt` every 1s.
- Listen startup transient fix: 600 ms warm-up discards I2S full-scale spike, median noise
  floor calibration (`noise_db=-32.0`), listen timeout 12000 ms; ambient Listen stays
  `listening` at 4.5 s with `mic_overruns=0`, stop works.
- Hardware decode proof without sound: `POST /api/stt/pcm` feeds 16 kHz mono s16le PCM
  through VAD; real FLEURS clip 3 s -> `dur_ms=2680 tokens=8 rtf=0.811 text="詞布個開頭線青球"`;
  8 s -> `tokens=27 conf=0.7304 rtf=0.8108`. Pipeline works; model accuracy is still low.
- Speed: hardware RTF ~0.81 (was 3.53); model copied flash->PSRAM, batch-4 weight reuse,
  ESP32-S3 PIE int8 dot kernel; C/Python parity passes.
- **2026-12-31 Mac restore**: full TTS+STT app built with ESP-IDF v6.1 + real
  `firmware/vendor/sanotts` and flashed app-only at `0x20000` (998,800 B). Boot:
  `arena_pool bytes=88000 internal=1`, dict/meta/model/stt/lm integrity OK;
  `say 多謝咁多位` / `say 你好` synthesized via SIMD (`scalar=0`) and played with
  `underruns=0`; STT `POST /api/stt/pcm` 3 s → 8 tokens `rtf=0.8066` and
  `POST /api/stt/reload` OK. Report:
  `docs/stage3-v61-tts-restore-report.md`; evidence
  `docs/evidence/stage3-v61-tts-restore-*`.

## Still needs fixing (known open issues)

1. **Speaker silent (TTS)** — **FIXED 2026-12-31 (Mac)**: replaced the Windows stub build
   with the IDF v6.1 + real vendor app; boot + synthesis + I2S playback verified
   (`underruns=0`); Wed confirmed audible 2026-12-31. (Historical: the
   v5.5.3 Windows test app linked stub `snt_nano_synthesize` returning -1; not TTS-capable.)
2. **Live voice Listen empty/gibberish result** — historical user test: `tokens=0 conf=0`
   /2-char gibberish with `mic_overruns=104` (ring 1.02 s). Advisors round 4: ~85% runtime
   for tokens=0, offline CER 58-72% model/LM. Measured 2026-12-31: stereo micprobe shows
   **Left active (`rms=1215 peak=29899`), Right flat zero** — L/R slot was NOT the issue.
   Fixes applied 2026-12-31: ring 1.02 s -> 8.2 s (`AUDIO_IN_RING_SAMPLES=131072`), ~60 Hz
   DC-blocking high-pass in `audio_in.c`, partial soft-tone decode throttled to ~3/s in
   `stt.c`; ambient 4.5 s Listen now `mic_overruns=0`, `noise_db=-39.9`. **Live user-speech
   Listen still needs re-test** (tokens/text + overruns + noise_db/speech_start); if tokens
   remain empty, capture raw mic WAV (`VAD off`) and compare offline replay/advisors' checklist
   (`docs/stage3-model-improvement-advisors.md` round 4). Advisors ranking: fix mic/runtime
   before retraining; Mac M2 + 10h CV retrain is pointless; stay RTX 4060 + more data.
3. **TTS failure state cleanup** — **FIXED in code 2026-12-31**: `audio_out_fail()` marks
   `s_failed`; `audio_out_request_done()` excludes failed; `control_tick()` clears the
   active request as an error on failure (and if a request goes idle without audio).
   Real vendor succeeds so the failure branch was not triggered on hardware.
4. **Recognition quality** — R3 experimental model: FLEURS test Han CER 0.7162 / CV300
   0.5792 / English CS recall 0.0 (pure English WER 1.0). Daily HK Cantonese-English
   code-switch target is **not met**. Needs architecture/data work (e.g. 50 fps or word
   vocab, English CS data, real HK recordings) and a larger model/budget if 2 MiB fixed.
5. **Hot-swap semantics** — `/api/stt/reload` reloads the current flash partition only; it
   does not accept an uploaded model file. If "dynamic model loading" means web upload/select
   model at runtime, that endpoint/UI is not implemented yet.
6. **Hardware/production gates** — IDF v6.1 full TTS+STT app is now on the board; still
  deferred: gold set 0/300, real vendor kernel benchmark, live Listen user-speech verify,
  browser/AP production validation, live cloud LLM T10; STT RTF 0.8066 marginally above
  the <0.8 M5 target on the 3 s CV clip.

## Restore TTS-only firmware quickly

```bash
esptool --chip esp32s3 --port COM6 --baud 921600 write_flash 0x0 \
  D:/stt-data/board/board-com6-backup-2026-12-31.bin
```

(This restores the pre-Stage-3 partition table and Stage 2 TTS app; STT page goes away.)
