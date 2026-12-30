# Stage 3 STT Implementation Report (2026-12-30)

## 0. Current stage / artifact / gate

- **Branch/base**: `origin/stage3-stt-handoff` fast-forward merged into `main`
  (`fc87fb6`, fast-forward merge of the handoff branch). This session's changes are
  uncommitted at report-writing time; see §8 for commit.
- **Stage**: Stage 3 **M0 gate remains FAIL / BLOCKED** (unchanged). This report records
  implementation code + host/compile evidence only; it does **not** claim M0–M6 PASS.
- **Artifacts**:
  - frozen vocab: `release/stt-labels-v1/vocab.json`, `firmware/main/stt/stt_vocab_v1.h`
  - reverse lexicon + LM: `release/stt-lm-v0/stt_lm.bin` + `manifest.json`
  - model/export formats: `firmware/main/stt_format.h`, `scripts/stt_model.py`,
    `scripts/stt_export.py`, `scripts/build_stt_partition.py`
  - training/eval/decode: `scripts/stt_features.py`, `scripts/stt_vocab.py`,
    `scripts/build_stt_reverse_lexicon.py`, `scripts/stt_decode.py`, `scripts/stt_train.py`,
    `scripts/stt_eval.py`, `scripts/stt_selftest.py`, `scripts/stt_host_selftest.c`
  - firmware: `firmware/main/stt/*`, `stt_partition.*`, `audio_in/*`, `vad/*`, `dialogue/*`,
    integration edits in `app_main.c`, `control.*`, `web.c`, `web_assets.h`, `config.h`,
    `CMakeLists.txt`, `partitions.csv`, `sdkconfig.defaults`
  - ADRs: `docs/stt-plan/adr/0008-english-code-switch.md`, `0009-reverse-lexicon-lm.md`,
    `0010-runtime-partition-arena-accepted.md`
  - raw evidence: `docs/evidence/stage3-m1-stt-vocab-v1.json`,
    `stage3-m0-stt-lm-v0.json`, `stage3-m0-partition-arithmetic-2026-12-30.json`,
    `stage3-m3-host-selftest.json`, `stage3-m1-synthetic-smoke-2026-12-30.json`,
    `stage3-m4-int8-export-2026-12-30.json`, `stage3-m3-synthetic-eval-2026-12-30.json`,
    `stage3-m4-c-host-parity-2026-12-30.json`,
    `stage3-m5-idf55-compile-check-2026-12-30.txt`
- **Next gate**: M0 five kill tests must all PASS before M1:
  1. gold set 200 daily + 50 commands + 50 code-switch (0/300 recorded) — FAIL/BLOCKED
  2. partition arithmetic — PASS for new `stt` (2 MiB) + `stt_lm` (1 MiB) split; actual
     trained STT blob still TBD (synthetic export measured 1,813,496 B)
  3. internal heap reserve — prior real-device probe FAIL (16 KB/64 KB internal alloc
     failed); new design moves all STT buffers/tasks to PSRAM, real-device re-measure needed
  4. kernel/encoder block benchmark — prior proxy only; new scalar-C int8 runtime needs
     real-device RTF/profile (no claim)
  5. licence ledger — PARTIAL/BLOCKED (CV self-use obtained; teacher/Wenet/MDCC etc. open)

## 1. Design decisions (see ADRs)

- **ADR 0008 English code-switch**: main CTC head = blank 0, 644 toneless Cantonese
  syllables, 38 lowercase ASCII graphemes (`a-z0-9'-`). Tone/onset/final aux heads read
  at the same frame for Cantonese; English frames ignore aux. Resolves audit A1.
- **ADR 0009 reverse lexicon/LM**: deterministic reverse lexicon + char bigram LM from
  checked-in `dict_v1.bin` (8,000 chars / 7,000 phrase exceptions) plus a small built-in
  Cantonese daily/command list; beam width 8 (Python/C tie-break parity). Explicitly not
  a corpus-trained LM.
- **ADR 0010 runtime/partition/arena**: preserves TTS `model`/`dict`/`meta` and dual OTA.
  Old `spare` 0x390000 → `stt` 0x200000 @0xC70000 + `stt_lm` 0x100000 @0xE70000 +
  `spare` 0x90000 @0xF70000 (exact 16 MiB; partition audit PASS). All STT buffers/task
  stacks in PSRAM (no internal SRAM arena added); Core1 STT task staggered by half-duplex
  with TTS; mic off unless explicit trigger; raw audio never logged/uploaded.

## 2. Model and artifacts (measured on this desktop)

| Item | Value | Evidence |
| --- | --- | --- |
| Vocab | 683 main (blank + 644 toneless + 38 English), onset 21, final 55, tone 7, 1,891 full syllables; sha256 `9e8d143f…` | `release/stt-labels-v1/vocab.json`; `stage3-m1-stt-vocab-v1.json` |
| LM blob | 492,036 B; 1,891 syllables, 7,919 chars, 7,000 phrases, 8,329 bigrams; sha256 `bafc1cb4…` | `release/stt-lm-v0/stt_lm.bin`; `stage3-m0-stt-lm-v0.json` |
| Model | 1,775,360 params; d_model 256, n_blocks 5, kernel 5, expansion 2; causal conv 100→50→25 fps | `scripts/stt_model.py --selftest`; `stage3-m3-host-selftest.json` |
| int8 export (synthetic checkpoint) | **1,813,496 B** = 1,771,264 weights + 25,592 scales (6,398 f32) + 16,384 LN (4,096 f32); 256 B header; fits 2 MiB with 283,656 B margin; sha256 `199a2852…` | `stage3-m4-int8-export-2026-12-30.json` |
| Partition layout | total 16,777,216 B exact; stt 2,097,152; stt_lm 1,048,576; spare 589,824 | `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` |

## 3. Synthetic smoke training (RTX 4060; NOT speech / NOT M1 gate)

Command: `python scripts/stt_train.py --fixture synthetic --device cuda --epochs 20 --steps 160 --batch 8 --out-dir $TEMP/stt-smoke2`
Environment: torch 2.7.1+cu118, CUDA true, NVIDIA GeForce RTX 4060 (8 GiB), seed 123.

Results (measured): params 1,775,360; 160 steps in 5.82 s; train loss first 10.9908 →
last 0.0092; holdout unit CER 0.94 → 0.42 on the trainer fixture (earlier 16-step run);
export + reload + int8 parity verified (main cosine 0.999998 vs fp32 model).
Fixture is deterministic prototype patterns, **not speech**; status is explicitly
`"synthetic smoke only; NOT speech/M1 gate"`. No real-data training ran because Common
Voice/manifests are not present on this desktop and M0 gate is not PASS.

## 4. Host verification

| Check | Command | Result |
| --- | --- | --- |
| Host selftest suite | `python scripts/stt_selftest.py` | PASS (10/10 bool checks; evidence `stage3-m3-host-selftest.json`) |
| C host parity (compiled with MSYS2 gcc 15.2.0) | `stt_host_selftest` vs Python on synthetic int8 model; beam width 8 both | PASS: mel max_abs 9.63e-5; logits cosine ≈1.0 / max_abs 1e-5; 17/17 greedy tokens match; decoded text match; fixed `nei5 hou2` → `你好`; ambiguous 13-syllable run matches (`你好今日天氣好好我地去飲茶`); 80-syllable run rc=0 text_len=240; `停` → stop (`stage3-m4-c-host-parity-2026-12-30.json`) |
| Features streaming parity | `python scripts/stt_features.py` | PASS max_abs 4.8e-7 |
| Decoder fixed + English + commands | selftest | `你好`, `ok`, stop/volume/replay/none PASS |
| Export parity | `stt_export.py` + `stt_eval.py --fixture synthetic --checkpoint --model-bin` | export 1,813,496 B; main cosine min 0.999998; unit CER 0.0 both ckpt & int8 ref |
| Partition audit | `python scripts/stt_partition_audit.py` | exact 16 MiB; stt 2 MiB; stt_lm 1 MiB; LM fits (margin 556,540 B); dual OTA preserved |
| Dialogue parser host test | `scripts/dialogue_parse_selftest.c` (MSYS2 gcc) | PASS: 12 checks — JSON escape/roundtrip, SSE UTF-8/\uXXXX/surrogate `[DONE]`/role-only/keepalive, 。！/. sentence split, overflow flush without drop (`stage3-m6-dialogue-parse-selftest-2026-12-30.json`) |
| VAD/endpointing host test | `scripts/vad_selftest.c` (MSYS2 gcc) | PASS: silence 10 frames no event; start at speech frame 1; endpoint after 600 ms (29th silence frame); max 12 s endpoint at frame 600; low-noise false starts 0 (`stage3-m5-vad-selftest-2026-12-30.json`) |

### Reviewer follow-ups fixed after fresh-context review

- `stt.c`: no-speech listen timeout now checked on every loop iteration (was unreachable
  while the mic returned silent frames; mic stayed hot and blocked TTS); `stt_start_listen`
  rejects any non-idle/error dialogue state (prevents transcribing own TTS in inter-sentence
  gaps / echo loop).
- `stt_train.py`: `--resume` restores checkpoint `input_mean`/`input_std` before feature
  extraction (verified by 8-step + resume 8-step synthetic run); dropped rows are counted
  and printed/recorded in summary JSON; checkpoints loaded with `weights_only=True` in
  train/eval/export.
- `stt_decode.c/.h`: beam width 8 for Python/C parity; `STT_MAX_SYLLABLES = STT_MAX_TOKENS`
  (96) so an 80-syllable run is not silently truncated; ambiguous + long-run host parity
  added to evidence. Workspace grows to 207,968 B PSRAM (documented in ADR 0010).
- Added pure-C `dialogue_parse.{h,c}` + host test; `dialogue.c` now uses it, accumulates the
  whole response body for multi-line non-stream JSON fallback, and ignores >2047-byte SSE
  lines with a warning instead of silent truncation.
- Added VAD/endpointing host test (`scripts/vad_selftest.c`): 600 ms silence endpoint,
  12 s max utterance, low-noise false starts 0.
- Remaining reviewer gaps recorded in `verification.md` (device timeout/half-duplex tests
  are hardware-blocked; SSE line >2047 cap documented).

## 5. Firmware compile/link check (compile-only, caveated)

- `idf.py -B build_check build` under **ESP-IDF v5.5.3** + xtensa-esp-elf GCC 14.2.0 on
  Windows: **exit 0**, `cantonese-e12-s3.bin` = **0xe0ce0 B (920,800 B)** after reviewer fixes + dialogue parser refactor (earlier 0xe0cc0 / 0xe0c80), app0 0x500000
  (82% free). All new/changed modules compile and link; no warnings in new STT/dialogue
  files after fixes.
- **Caveats (do not skip)**: v6.1 is not installed on this desktop; `firmware/vendor/sanotts/`
  was a temporary gitignored compile stub (`SANOTTS_S3_SIMD=1`, `snt_nano_synthesize`
  returns -1), and `secrets_wifi.h` was a placeholder copy. This is NOT a TTS runtime
  binary, NOT flashable for real TTS, and NOT M5 hardware evidence.
- Compile fixes made during this check: `stt_model.c` LN size formula; removed `stdio`
  from C decoder; misleading-indentation warnings in `web.c`/`dialogue.c`.

## 6. Known limitations / unverified

- No real trained STT model; only synthetic-smoke weights (not committed). CER on real
  speech is unknown; code-switch data is absent; LM is heuristic, not trained.
- No hardware tests: mic capture on real INMP441, half-duplex timing with TTS/G2P,
  RTF/latency, heap/PSRAM during playback/bench, brownout, VAD thresholds, speaker/cone
  feedback. Runtime uses int8 weights × fp32 activations scalar C loops; RTF<0.8 not claimed.
- No live cloud LLM test: `secrets_stt.h` URL/key not configured; SSE parser implemented
  with `esp_http_client` + cert bundle but untested against a live endpoint; non-stream
  JSON fallback handles compact single-line JSON only; stream read timeout is per-config.
- English code-switch accuracy is untested; grapheme CTC is a design decision pending
  Wed confirmation (ADR 0008).
- TTS firmware regression on real hardware after adding STT code not run; compile-only
  check used stubs. Boot path retains TTS if `stt`/`stt_lm` partitions are missing
  (STT init logs unavailable and continues).
- M0 gate blockers remain exactly as listed in §0.

## 7. Exact unblock steps

1. **Data/runtime**: transfer `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue` and
   `train10h-v1.jyutping.jsonl` to the RTX 4060 desktop (outside git), install/approve
   torch runtime (already available here), then run:
   `python scripts/stt_train.py --manifest <jsonl> --clips <yue/clips> --device cuda --epochs 10 ...`
   (currently decode requires ffmpeg or soundfile for MP3; not installed here).
2. **Gold set**: record 300 utterances (200 daily + 50 commands + 50 code-switch) with
   consent; add transcript/jyutping manifest; run `scripts/stt_eval.py --manifest`.
3. **Licence ledger**: clear/exclude teacher/Wenet/MDCC rows; confirm English policy
   (ADR 0008) with Wed.
4. **Hardware**: on the Mac with IDF v6.1 + real vendor `sanotts`: build/flash app +
   `stt`/`stt_lm` images (after real export); re-run M0 heap probe and kernel block
   benchmark with measured RTF; run TTS regression (`/api/say 你好`, dict sha, G2P parity)
   plus `listen`/VAD/mic/INMP441 tests and half-duplex; measure RTF/latency/heap/PSRAM.
5. **M6 live**: put provider URL/key in gitignored `firmware/main/secrets_stt.h`, flash,
   test `chat <text>` and `/api/dialogue`; confirm raw audio privacy boundary.

## 8. Commits

On `stage3-stt-handoff` (not pushed; `main` fast-forwarded to include them):
- `5bdea28878` — Stage 3 STT implementation (vocab, scripts, firmware, ADRs, evidence, report)
- `732e991b91` — STT reverse lexicon/LM binary blob
- `c4a54c697d` — reviewer fixes (timeout, half-duplex dialogue gate, resume normalization,
  beam parity, 96-syllable cap, dropped-row counts, weights_only load)
- docs follow-up commit (SESSION/activeContext/report finalization)


---

## Real-data distillation follow-up (2026-12-30 overnight → 2026-12-31)

- Added open-data pipeline (FLEURS yue CC-BY-4.0 + FLEURS en_us CC-BY-4.0 + Common Voice
  yue CC0, 86.48h unique v5 mix), Qwen3-ASR-0.6B sequence-level teacher + ctl frame-KD v1,
  external advisor loop (Poe Gemini-4-Neon + Muse AI, 3 rounds), and v2→v5 anti-overfitting
  training experiments. See `docs/stage3-real-data-distillation.md`,
  `docs/stage3-model-improvement-advisors.md`, `docs/stage3-teacher-selection.md`,
  `docs/stage3-open-dataset-fleurs.md`.
- Final experimental weights: `release/stt-v0/model_stt.bin` (1,813,496 B, int8, vocab sha
  `9e8d143f…`, input mean -8.8721/std 3.9382) trained/selected on v5 epoch2 (step 8778,
  external FLEURS dev unit CER 0.4201).
- Final metrics (soft-tone decoder): FLEURS test_units n=667 Han CER 0.7425 / MER 0.7485 /
  toneless SER 0.3899 / tone acc 0.6018; CV test300 n=296 Han CER 0.5995 / toneless SER
  0.3023 / tone acc 0.7027; FLEURS CS smoke slices English recall 0.0; FLEURS en validation
  English output mangled. **Not production-ready; English code-switch unsolved.**
- Decoder/runtime: Python soft-tone/tone-CTC decoder (`stt_decode.py`), `stt_eval_v2.py`,
  C soft-tone candidate beam + tone-CTC finalize (`stt_decode.c/.h`, `stt.c`,
  `stt_host_selftest.c`); C vs Python parity on final model passes (mel max 5.5e-5,
  logits cosine 1.0, tokens/text match); IDF v5.5.3 compile-only check exit 0 (app 0xe1160
  = 922,976 B; temp stubs removed). Evidence:
  `docs/evidence/stage3-real-data-distillation-2026-12-30.json`,
  `docs/evidence/stage3-open-data-and-teacher-2026-12-30.json`,
  `docs/evidence/stage3-m4-c-host-parity-soft-v5-2026-12-30.json`.
- M0 gate remains **FAIL/BLOCKED**; hardware/IDF v6.1/live cloud not run.
