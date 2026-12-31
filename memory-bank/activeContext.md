# Active Context

## Latest: 2026-12-31 Mac TTS restore (verified)

- Repo `/Users/wed/Documents/project/GitHub/cantonese-e12-tts`, branch
  `stage3-stt-handoff` (HEAD `6502d02` + working changes); board same MAC
  `10:20:ba:6f:12:80` on `/dev/cu.usbmodem1101`.
- Board now runs full **IDF v6.1 TTS+STT app with real `firmware/vendor/sanotts`**
  (998,800 B app, flashed app-only at `0x20000`); `model`/`dict`/`stt`/`stt_lm`
  partitions untouched and hash-verified. Boot: `arena_pool bytes=88000 internal=1`,
  `meta match=1`, all `sha256_ok=1`, `boot complete heap_free=16472`.
- TTS real vendor works: `say 多謝咁多位` and `say 你好` synthesized (SIMD, `scalar=0`),
  I2S `underruns=0`; **Wed confirmed audible 2026-12-31**. G2P `你好` parity OK.
- STT: `POST /api/stt/pcm` 3 s CV clip → 8 tokens, `rtf=0.8066`, `conf=0.8271`;
  `POST /api/stt/reload` → `{"ok":true,"reloaded":true}`. RTF 0.8066 marginally >0.8 M5 target.
- Open: live Listen user-speech (open-fix 2), failed-synth cleanup not hardware-triggered
  (real vendor succeeds), model quality/English CS, M0 production gates/live cloud.
- Report `docs/stage3-v61-tts-restore-report.md`; evidence
  `docs/evidence/stage3-v61-tts-restore-*`.

## Workspace (Windows desktop history)

- Repo: `D:/Github/cantonese-e12-tts` (Windows desktop, RTX 4060 8 GiB), branch `main` (COM6 AP 192.168.4.1 page live; latest debug commit adds warmup/VAD fix, `/api/stt/reload`, `/api/stt/pcm`).
- Recent local commits (not pushed): `0d79f85a78` code/docs/evidence, `4997b6ea8f` model bin,
  `0933651ae5` session notes, `5e36db3b3c` hardware fixes, `19815ba107` speed/AP, plus this
  debug commit (warmup, reload, PCM test).
- Initialized project `RULES.md` and `memory-bank/SESSION-INDEX.md` on 2026-12-30
  (previously absent).
- Stage 2 TTS remains historical PASS on Mac/ESP32-S3 (not re-verified here).
- Stage 3 STT: **self-use scope approved 2026-12-31**; COM6 hardware smoke done
  (STT init/mic/listen, no TTS sound; TTS vendor stub), R1/R2/R3 refinements done,
  R3 selected. Hardware RTF ~0.80; Listen warmup/VAD fixed; dynamic reload and PCM/VAD
  test endpoint verified. Production M0 gold set/live cloud still deferred; English CS
  still fails.
  Current model: `release/stt-v0/model_stt.bin` R3 1,813,496 B; FLEURS test Han CER
  0.7162, CV300 0.5792; English CS still 0 recall.

## Current Stage 3 STT state (2026-12-31)

- Shipped experimental int8 model: `release/stt-v0/model_stt.bin` (1,813,496 B; 1,775,360
  params; vocab sha `9e8d143f…`; input mean -8.8721 / std 3.9382; sha256 `2f2aeba3…`),
  selected from v5 epoch2/step 8778 (external FLEURS dev unit CER **0.4201**).
- Data mix (outside git under `D:/stt-data`, 86.48h unique): FLEURS yue_hant_hk CC-BY-4.0
  teacher labels 7.24h + FLEURS en_us CC-BY-4.0 3.95h + Common Voice yue (CC0 original;
  mirror packaging mitnc) 75.29h human transcripts. MCE quarantined (no licence);
  wordshk_cantonese_speech rejected (synthetic hiujin TTS provenance).
- Teacher used: `koelony/Qwen3-ASR-0.6B-Cantonese-HK` (Apache-2.0; FLEURS card CER 5.70%;
  measured 4.29% Han CER on 200 FLEURS val+test; 5.58% CV 100; 7.06% on 48 Latin rows).
  Frame-level soft targets from `ctl/wav2vec2-large-xlsr-cantonese` (Apache-2.0) only in
  v1/v4. Advisor loop: Poe Gemini-4-Neon + Muse AI, 3 rounds (`docs/stage3-model-improvement-advisors.md`).
- Decoder: Python `decode_logits_soft`/`decode_tokens_soft` (soft-tone candidate beam
  alpha=0.25; optional tone-CTC pairing); C `stt_decode.c` soft-tone beam + tone-CTC finalize
  (`STT_TONE_WEIGHT 0.25`), `stt.c` calls `stt_ctc_finalize`. C vs Python parity on final
  model passes (mel max 5.519e-5, logits cos 1.0, tokens/text identical).
- Firmware compile-only check (IDF v5.5.3 + temp gitignored vendor stubs + placeholder
  secrets): exit 0, app `cantonese-e12-s3.bin` 0xe1160 = 922,976 B; stubs/build removed.
  NOT v6.1, NOT hardware.

## Measured quality (honest; NOT production-ready)

- FLEURS validation_units n=308: Han CER 0.7400, MER 0.7448, toneless SER 0.4106,
  toned SER 0.6600, tone acc 0.5964, length ratio 0.968.
- FLEURS test_units n=667: Han CER 0.7425, MER 0.7485, toneless SER 0.3899, toned 0.6465,
  tone acc 0.6018, length ratio 0.975.
- Common Voice test300 n=296: Han CER 0.5995, MER 0.5993, toneless SER 0.3023, toned
  0.5200, tone acc 0.7027, length ratio 0.986.
- Hard-tone decoder (first 100 FLEURS val): Han CER 0.7917 vs soft 0.740-ish (soft helps).
- English code-switch **not solved**: FLEURS CS smoke slices (val 18 / test 48) English
  recall 0.0; pure FLEURS en validation English output mangled (WER 1.0). Teacher itself
  only 30.7% English recall on CS 48.
- Int8 model bin val30: Han CER 0.7427 / toneless SER 0.3831 (consistent with checkpoint).

## Open blockers / next actions

1. M0 gate: gold set 0/300 (200 daily + 50 command + 50 code-switch, consent); licence
   ledger (CV mirror packaging, FLEURS/teacher/derived weights); real-device internal heap
   re-measure with PSRAM STT buffers; kernel/encoder block benchmark + RTF.
2. Quality: need daily-HK usability (target ~20-30% CER). Highest-ROI next: onset+toned-final
   single CTC head or dilation/lookahead + pitch features; real HK casual mixed-language
   recordings (200-300 utterance eval); stronger English supervision / MCE only if licensed;
   consider Qwen3-ASR-1.7B labels; more CV shards available (~86h train used; CV validated
   mirror has ~32 shards).
3. Hardware: **DONE 2026-12-31 (Mac)** — IDF v6.1 + real vendor `sanotts` app flashed
   app-only; TTS regression verified audible by Wed, boot/heap/arena/STT PCM+reload
   verified (`docs/stage3-v61-tts-restore-report.md`). Remaining: live mic Listen
   user-speech verify; STT RTF 0.8066 vs <0.8 target.
4. M6 live cloud LLM: needs gitignored `firmware/main/secrets_stt.h` endpoint/key; only
   text is sent; untested live here.
5. Commit/push: local commits only; no push without Wed's confirmation.

## Local environment / data paths (not committed)

- Python 3.13, torch 2.7.1+cu118 CUDA RTX 4060 8 GiB; installed `soundfile 0.14`,
  `ToJyutping 3.3.0`, `transformers 5.27.1`, `qwen-asr`, `huggingface_hub`; `brotli 1.2.1`.
- Data/runs outside repo: `D:/stt-data/fleurs-yue`, `fleurs-en`, `cv-yue`, `runs/`.
- ESP-IDF v5.5.3 at `C:\Espressif\frameworks\esp-idf-v5.5.3` (v6.1 absent); MSYS2 gcc 15.2.0
  at `C:/msys64/ucrt64/bin/gcc.exe`; no serial board (COM1 only).
- Reports/evidence: `docs/stage3-real-data-distillation.md`,
  `docs/stage3-implementation-report.md`, `docs/stage3-model-improvement-advisors.md`,
  `docs/stage3-teacher-selection.md`, `docs/stage3-open-dataset-fleurs.md`,
  `docs/evidence/stage3-real-data-distillation-2026-12-30.json`,
  `docs/evidence/stage3-open-data-and-teacher-2026-12-30.json`,
  `docs/evidence/stage3-m4-c-host-parity-soft-v5-2026-12-30.json`,
  `memory-bank/plans/2026-12-30-stage3-stt/verification.md`.
