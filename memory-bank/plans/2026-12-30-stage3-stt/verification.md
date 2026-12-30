# Stage 3 STT Implementation — Verification / Acceptance Audit (2026-12-30)

Status legend: PASS (check + recorded evidence), BLOCKED (needs hardware/data/approval),
FAIL (gate did not pass). Host checks are scripted; hardware rows are manual/blocked and
never presented as automated proof.

| Requirement | Check (command) | Evidence | Status |
| --- | --- | --- | --- |
| Frozen STT vocab (Cantonese + English + aux) | `python scripts/stt_vocab.py`; selftest rebuild hash equals checked-in | `release/stt-labels-v1/vocab.json`; `firmware/main/stt/stt_vocab_v1.h`; `docs/evidence/stage3-m1-stt-vocab-v1.json`; `docs/evidence/stage3-m3-host-selftest.json` | PASS (host) |
| Reverse lexicon + LM deterministic, fits 1 MiB | `python scripts/build_stt_reverse_lexicon.py`; selftest byte-compare | `release/stt-lm-v0/stt_lm.bin` 492,036 B; `manifest.json`; selftest | PASS (host) |
| ADR resolving English code-switch + reverse LM + partition/arena | written ADRs | `docs/stt-plan/adr/0008..0010-*.md` | PASS (documented; Wed can override 0008/0010) |
| Partition arithmetic exact 16 MiB, dual OTA preserved, STT/LM fit | `python scripts/stt_partition_audit.py` | `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` | PASS (arithmetic only; trained blob TBD) |
| 80-mel frontend streaming parity (Python) | `python scripts/stt_features.py` | selftest; host-selftest evidence | PASS (host) |
| Factorized model ~2M params + causal streaming + export/import | `python scripts/stt_model.py --selftest`; selftest | 1,775,360 params; export 1,813,496 B; selftest | PASS (host, random-init) |
| int8 quantization parity vs fp32 | `stt_eval.py --fixture synthetic --checkpoint --model-bin` | `stage3-m3-synthetic-eval-2026-12-30.json` (main cos min 0.999998) | PASS (synthetic) |
| Factorized CTC training loop + checkpoints + budget | `stt_train.py --fixture synthetic --device cuda --epochs 20 --steps 160` | `stage3-m1-synthetic-smoke-2026-12-30.json` (loss 10.99→0.009, 5.82 s) | PASS (synthetic smoke only; NOT M1 gate) |
| Real-data M1/M2 training (10 h CV / full) | requires CV data + manifests on RTX 4060 | not present on this desktop | BLOCKED (no data) |
| Host eval CLI (CER/syllable/tone/commands/English slices) | `stt_eval.py --fixture synthetic`; `stt_decode.py` selftest; `stt_metrics.py` selftest | selftest + eval JSON | PASS (harness only; no real data) |
| C feature/model/decode parity with Python | host C test (`scripts/stt_host_selftest.c` compiled with MSYS2 gcc); beam 8 both; ambiguous + 80-syllable run | `docs/evidence/stage3-m4-c-host-parity-2026-12-30.json` (mel max 9.63e-5; cos ≈1.0; tokens/text match; 你好; ambiguous 13-syl text/score match; 80-syl rc=0 len=240; 停→stop) | PASS (host) |
| Dialogue parser/SSE/sentence split host test | MSYS2 gcc `dialogue_parse_selftest` | `docs/evidence/stage3-m6-dialogue-parse-selftest-2026-12-30.json` (12 checks pass) | PASS (host) |
| VAD/endpointing host test | MSYS2 gcc `vad_selftest` | `docs/evidence/stage3-m5-vad-selftest-2026-12-30.json` (600 ms / 12 s / 0 false starts) | PASS (host synthetic) |
| Firmware modules compile/link + integration | `idf.py -B build_check build` (IDF v5.5.3 + vendor compile stubs) | `stage3-m5-idf55-compile-check-2026-12-30.txt` (exit 0; app 0xe0ce0 B after parser refactor) | PASS (compile-only; NOT v6.1 / NOT hardware) |
| TTS/G2P regression on real hardware | required before flashing STT build | not run here (no board, stubs) | BLOCKED |
| M0 gold set 300 utterances + consent | recording + manifest | 0/300 | FAIL/BLOCKED |
| M0 heap reserve | real-device alloc probe + overlap heap min | prior probe FAIL (internal 16 KB/64 KB fail); new PSRAM design needs device re-measure | BLOCKED (redesigned, unmeasured) |
| M0 kernel block benchmark / M5 RTF <0.8 | real-device encoder block + full model timing | prior proxy only; scalar C runtime unmeasured | BLOCKED |
| M0 licence ledger | ledger review | `docs/stage3-licence-ledger.md` still open rows | BLOCKED/PARTIAL |
| M6 live text-only cloud LLM → on-device TTS | needs endpoint/key/hardware | SSE/sentence-queue code + offline commands implemented; untested live | BLOCKED (unverified) |
| Fresh-context review vs exact SHA | omp reviewer subagent | findings recorded below | PENDING |

## Acceptance notes
- Any row marked BLOCKED/FAIL stops that path; M0–M6 gates are not claimed PASS.
- Host checks were run after the last code edits to the scripts/modules they cover.
- Hardware/manual checks must be re-run on the Mac with IDF v6.1, real vendor
  `sanotts`, real INMP441 and board; compile stub results are not hardware evidence.

## Fresh-context reviewer findings (Stage3Review, reviewer agent, against 732e991b91)

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| 1 | P1 | No-speech listen timeout only in `n<=0` branch -> mic stays hot / blocks TTS | FIXED `stt.c` timeout checked every loop; `timed_out` exits loop |
| 2 | P2 | `stt_start_listen` ignored dialogue WAITING_LLM/SPEAKING -> self-transcription echo / half-duplex gap | FIXED rejects any dialogue state except IDLE/ERROR |
| 3 | P2 | `--resume` did not restore checkpoint input_mean/std -> normalization mismatch | FIXED restores before feature extraction; synthetic 8+8 step resume verified (step 8->16, input 0/1 restored) |
| 4 | P2 | ADR/report claimed beam 8 parity but C used beam 4 | FIXED C `STT_LM_BEAM 8`; ambiguous & long-run parity evidence added; workspace 207,968 B documented |
| 5 | P3 | Syllable runs >64 silently dropped without overflow flag | FIXED `STT_MAX_SYLLABLES=STT_MAX_TOKENS(96)`; 80-syllable C/Python test passes len=240 |
| 6 | P3 | Invalid manifest rows silently dropped in training | FIXED counts/logged/summary `dropped_rows` |
| 7 | P3 | `torch.load` without `weights_only=True` | FIXED in train/eval/export; resume/export/eval tested |
| G1 | gap | No device test for timeout / half-duplex dialogue rejection | Recorded as hardware-blocked manual checks in §0/§7; device test steps in report |
| G2 | gap | SSE line truncation >2047 / multi-line non-stream JSON fallback | FIXED: non-stream body accumulated (4096 B) and parsed across lines; SSE line >2047 ignored with warning (documented cap); `dialogue_parse` host test 12 checks |

Reviewer verdict before fixes: overall correctness incorrect (P1/P2 findings). After fixes:
host selftest + C parity + resume smoke + IDF compile-check re-run (see below).

## Post-fix re-verification (run after reviewer fixes)

- `python scripts/stt_selftest.py` -> `stt_selftest_ok` (10/10 checks).
- C host parity (recompiled after beam=8 / MAX_SYLLABLES=96) -> status pass
  (`stage3-m4-c-host-parity-2026-12-30.json`, includes ambiguous + 80-syllable rows).
- Resume smoke: 8-step checkpoint + resume -> step 16, input_mean/std 0/1 restored,
  `dropped_rows` present (`$TEMP/stt-resume`, host-only not committed).
- IDF v5.5.3 + compile stubs build -> exit 0 after C edits (see compile evidence note).
- Added VAD + dialogue_parse host tests (see rows above); IDF v5.5.3 compile-check after
  dialogue_parse refactor -> exit 0, app 0xe0ce0.
- Hardware timeout/half-duplex and live cloud rows remain BLOCKED (not claimed).

## Real-data distillation follow-up (2026-12-31)

| Requirement / claim | Check (command) | Evidence | Status |
| --- | --- | --- | --- |
| Open datasets downloaded/prepared outside git | `scripts/fleurs_prepare.py`, `cv_prepare.py`, `fleurs_en_prepare.py`, `teacher_pseudolabel.py`; summaries | `docs/evidence/stage3-open-data-and-teacher-2026-12-30.json`; `docs/stage3-open-dataset-fleurs.md` (86.48h v5 unique mix) | PASS (host data prep; licences documented: FLEURS CC-BY-4.0, CV yue CC0 original/mirror mitnc packaging) |
| Teacher selection + independent review | model card/API inspection + measured tests; Poe Gemini-4-Neon + Muse AI 3 rounds | `docs/stage3-teacher-selection.md`, `docs/stage3-model-improvement-advisors.md` | PASS (documented; round-3 consensus) |
| Teacher reference metrics | `python scripts/teacher_eval.py ...` | FLEURS val+test 200 Han CER 0.0429 / MER 0.0448; CV 100 Han CER 0.0558; FLEURS CS 48 Han CER 0.0706 / EN recall 0.307 (`stage3-real-data-distillation-2026-12-30.json`) | PASS (teacher reference only) |
| v1..v5 training runs | `scripts/stt_train_v2.py` / `stt_distill_train.py`; logs/summaries under `D:/stt-data/runs` | v5 best epoch2/step 8778 external FLEURS dev unit CER 0.4201 (v1 0.853 at ep20 / best 0.760; v3 0.485; v4 0.490) | PASS (research runs; NOT M1/M3 gate) |
| v5 eval (student) | `python scripts/stt_eval_v2.py ...` | FLEURS val308 Han CER 0.740 / toneless SER 0.411; FLEURS test667 Han CER 0.7425 / toneless 0.3899 / tone acc 0.6018; CV test300 Han CER 0.5995 / toneless 0.3023 / tone acc 0.7027; CS smoke EN recall 0.0; pure EN output mangled | MEASURED — **not usable for daily mixed HK yet**; M3 gate not passed |
| int8 model export + reload eval | `scripts/stt_export.py`; `stt_eval_v2 --model-bin`; `stt_eval.py` quant; C parity | `release/stt-v0/model_stt.bin` 1,813,496 B (fits 2 MiB, margin 283,656); int8 val30 Han CER 0.7427 / toneless 0.3831; C parity final model: mel max 5.519e-5, logits cos 1.0, tokens/text match (`stage3-m4-c-host-parity-soft-v5-2026-12-30.json`) | PASS (host parity; no hardware) |
| Soft-tone C/Python decoder parity | `scripts/stt_host_parity.py` (host gcc, real FLEURS clip, final model, alpha 0.25) | `docs/evidence/stage3-m4-c-host-parity-soft-v5-2026-12-30.json`; v4 tone-CTC parity also passed | PASS (host) |
| Firmware compile/link after decoder changes | `idf.py -B build_check build` (IDF v5.5.3 + temp gitignored stubs) | `docs/evidence/stage3-m5-idf55-compile-check-2026-12-30.txt` late check: exit 0, app 0xe1160 = 922,976 B; stubs/build removed | PASS (compile-only; NOT v6.1/hardware) |
| Host selftests after all edits | `python scripts/stt_selftest.py`; `python scripts/stt_decode.py` | `stt_selftest_ok` 11/11; `stt_decode_selftest_ok` | PASS |
| M0 gate / hardware / live cloud | required gold set 300, licence ledger, device heap/kernel, IDF v6.1 hardware, cloud LLM key | not present | FAIL/BLOCKED (unchanged) |

## 2026-12-31 COM6 hardware + refinements (self-use scope)

- Hardware COM6: ESP32-S3 rev v0.2, 8MB PSRAM, 16MB flash; backup full 16MiB flash
  `D:/stt-data/board/board-com6-backup-2026-12-31.bin` sha256 60b1a13f...
- Fixed hardware bugs: log stack 2048->6144; dict/stt SHA to mbedtls streaming;
  stt_partition mapped size -> hdr->total_size; STT task stack 6144->24576.
- Verified boot STT model/LM sha256_ok=1, `stt init ok` stack=24576, `stt` status
  available=1; `version`/`g2p 你好`/`stop` text paths; micprobe rms=257 peak=3590
  read_fail=0; sttprobe psram 2M+512K alloc ok, sram 64K fail / 16K ok; listen VAD
  speech_start + encode + mic off (tokens=0 ambient, no sound output; RTF ~3.53).
- Refinements evidence `docs/evidence/stage3-real-data-refinements-2026-12-31.json`:
  R3 selected; FLEURS val308 Han CER 0.7220 / toneless 0.3914 / tone 0.6428;
  test667 0.7162 / 0.3696 / 0.642; CV300 0.5792 / 0.2713 / 0.725; CS test48
  Han 0.7865 / EN recall 0.0; pure EN still fails. C/Python parity R3 pass.
- Self-use gate closure: T9 done smoke, T10 live cloud deferred, T8/T12 done; Phase 2
  gate closed under self-use scope; Phase 3 findings fixed/evidence recorded, criteria
  narrowed to self-use (production M0 gold set/kernel/live still deferred).
