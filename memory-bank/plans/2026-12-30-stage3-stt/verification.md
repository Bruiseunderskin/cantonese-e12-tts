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
