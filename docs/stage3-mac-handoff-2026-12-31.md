# Stage 3 STT — Mac Handoff (2026-12-31, current)

Read this first when resuming on the Mac. Earlier Windows/handover notes are historical:
`docs/stage3-handover-2026-12-31.md` and `docs/stage3-stt-desktop-4060-handoff.md`.
Open issues: `docs/stage3-open-fixes.md`. Reports/evidence: `docs/stage3-v61-tts-restore-report.md`,
`docs/evidence/stage3-v61-tts-restore-*`, `docs/evidence/stage3-runtime-mic-fix-2026-12-31.log`,
and advisor history `docs/stage3-model-improvement-advisors.md` (round 4 has the latest advice).

## Snapshot

- Branch: `stage3-stt-handoff`, remote
  `https://github.com/Bruiseunderskin/cantonese-e12-tts.git` (branch pushed; `main` is NOT
  pushed). Local HEAD before this handoff commit: `8d669ac6d9` (`2262a0f` TTS restore,
  `8d669ac` runtime mic fixes). Check `git log --oneline -6`.
- Board: ESP32-S3 N16R8, MAC `10:20:ba:6f:12:80`, serial `/dev/cu.usbmodem1101` (USB-Serial-JTAG).
  Current IP on Wed's WiFi: `http://192.168.128.120/` (STA). Fallback AP SSID is
  `cantonese-e12-s3`; credentials are in gitignored `firmware/main/secrets_wifi.h`
  (template `secrets_wifi.example.h`; never commit/print values).
- Board runs the full **IDF v6.1 TTS+STT app with real `firmware/vendor/sanotts`**, flashed
  app-only at `0x20000`; `model`/`dict`/`stt`/`stt_lm` partitions are untouched.
  Build: `firmware/build_stage3_v61/cantonese-e12-s3.bin`, `0xf3f90` (999,312 B), 81% free.
- Last flash verified: `Wrote 999312 bytes` at `0x20000`, `Hash of data verified`.
- Partition table (unchanged, board == build, sha256 `f67d365474ea...`):
  app0 `0x20000` 5 MiB, model `0xA20000` 2 MiB, dict `0xC20000` 256 KiB, meta `0xC60000`
  64 KiB, stt `0xC70000` 2 MiB, stt_lm `0xE70000` 1 MiB, spare `0xF70000` 576 KiB.
  Model/dict/meta/stt/stt_lm contents matched release blobs pre-flash.
- Backups (outside git):
  - Full pre-Stage-3 board backup on Windows desktop:
    `D:/stt-data/board/board-com6-backup-2026-12-31.bin` (16 MiB).
  - Pre-tts app0 on Mac: `~/data/cantonese-stt/board/pre-tts-app0-2026-12-31.bin`
    (sha256 `70f1607b...`).

## Verified current capability

| Item | State / evidence |
|---|---|
| TTS real vendor | Restored in IDF v6.1 app. `say 你好` → 10 tokens, `synth_us=417234`, `simd=15877920 scalar=0`, `underruns=0`; Wed confirmed audible on 2026-12-31. |
| TTS failed-synthesis cleanup | Code fixed (`audio_out.c/.h`, `control.c`); real vendor succeeds so failure branch not triggered on hardware. |
| Boot | `idf=v6.1`, `dict_bytes=245180`, `stt_available=1`, `arena_pool bytes=88000 internal=1`, `meta match=1`, model/dict/stt/lm `sha256_ok=1`. |
| G2P | `g2p 你好` → `nei5 hou2`, 10 tokens, unknown=0. |
| STT PCM path | 3 s CV clip via `POST /api/stt/pcm` → 8 tokens, `rtf=0.8066`, `conf=0.8271` (wrong text; model quality issue). |
| STT reload | `POST /api/stt/reload` → `{"ok":true,"reloaded":true}` (reloads current flash `stt`/`stt_lm` partitions only). |
| Mic capture | Stereo `micprobe`: **Left active** `mean=20 rms=1215 peak=29899`; **Right flat** `mean=0 rms=0 peak=0`; mono-left config is correct. |
| Runtime fixes | Ring 1.02s → 8.2s (`AUDIO_IN_RING_SAMPLES=131072`, 256 KiB PSRAM); ~60 Hz one-pole DC blocker; partial soft-tone decode throttled to ~3/s. Ambient 4.5s Listen: `mic_overruns=0`, `noise_db=-39.9`. |
| Live user speech after fixes | **NOT YET VERIFIED** (last known live user test before fixes: tokens=0 / 2-char gibberish, `mic_overruns=104`). |
| Model quality | R3 experimental: FLEURS test Han CER 0.7162, CV test300 Han CER 0.5792, toneless SER ~0.37, tone acc ~0.72, English code-switch recall 0.0. Not daily-HK usable. |

## Build / flash (Mac)

```bash
env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
  PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
  IDF_TOOLS_PATH="$HOME/.espressif" \
  IDF_PYTHON_ENV_PATH="$HOME/.espressif/python_env/idf6.1_py3.14_env" \
  bash -lc 'cd ~/.espressif/v6.1/esp-idf && source ./export.sh >/dev/null 2>&1; \
    cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts/firmware && \
    idf.py -B build_stage3_v61 build'

# app only at 0x20000 (preserves model/dict/meta/stt/stt_lm)
~/.espressif/python_env/idf6.1_py3.14_env/bin/esptool --chip esp32s3 \
  --port /dev/cu.usbmodem1101 --baud 921600 \
  write-flash 0x20000 firmware/build_stage3_v61/cantonese-e12-s3.bin
```

## Test STT now (next person)

1. In Brave/phone browser open `http://192.168.128.120/`, click Listen, say a full Cantonese
   sentence (e.g. 「我想問下今日天氣點呀」), stay quiet ~0.6s.
2. Poll `curl -sS http://192.168.128.120/api/stt` and inspect `partial`, `text`, `tokens`,
   `duration_ms`, `rtf`, `mic_overruns`, `confidence`; also serial `[STT] mic warmup...`,
   `speech_start db=...`, `result ...`.
3. If still `tokens=0` / gibberish: next debugging step per advisors (GPT-6.3-Astra +
   Gemini-4-Neon, `docs/stage3-model-improvement-advisors.md` round 4) is **VAD-off raw mic WAV
   capture to host + identical R3 offline replay**, compare features/logits. Not implemented yet.
4. Do NOT retrain on this Mac with only 10h CV; both advisors call that pointless/regressive.
   Mac has only CV 10h subset + jyutping manifests, no FLEURS/86h labels/checkpoints/torch.
   Production retrain path stays on Windows RTX 4060 with added conversational HK Cantonese
   and English code-switch data; next candidates: R3.1 data fine-tune / dilation+lookahead+SE
   ablation (see advisors doc).

## Open issues / gates

- **Live Listen user speech**: pending after runtime fixes; `mic_overruns` must be 0 and text
  should be non-empty. Previous status `utterances=0` since flash (no user test since reboot).
- **M5 RTF**: measured 0.8066 (3s CV clip) vs `< 0.8` target — marginally above; don't mark M5 PASS.
- **Model quality**: R3 weak (see table); English code-switch recall 0; need real HK CS data,
  better architecture/vocab/LM; no new model trained in this session.
- **Dynamic model upload/select**: `/api/stt/reload` only reloads current flash partition;
  no upload/select-model endpoint/UI yet.
- **M0 production gates**: gold set 0/300, licences, real vendor kernel benchmark,
  browser/AP production validation, live cloud LLM T10 still deferred; M0 is NOT PASS.
- **TTS failure cleanup**: code fixed but runtime failure branch not hardware-exercised.

## Rules

- Do not push `main` unless user asks; push `stage3-stt-handoff` only.
- No secrets (WiFi/AP keys, API keys) in logs/docs/git. `firmware/main/secrets_wifi.h` is
  gitignored; never print values. No raw audio/transcripts in git.
- App-only flash at `0x20000` preserves model/dict/stt/stt_lm; verify partition/contents
  before flashing anything else and keep backups.
- Never claim M0/M1–M6 PASS or daily-HK-ready without raw evidence; keep measured / estimated /
  unknown separate.
- No downloads, installs, purchases, publishing without explicit approval.
