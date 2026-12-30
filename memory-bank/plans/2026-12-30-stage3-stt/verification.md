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
| C feature/model/decode parity with Python | host C test (`scripts/stt_host_selftest.c` compiled with MSYS2 gcc) | `docs/evidence/stage3-m4-c-host-parity-2026-12-30.json` (mel max 9.63e-5; cos ≈1.0; tokens/text match; 你好; 停→stop) | PASS (host) |
| Firmware modules compile/link + integration | `idf.py -B build_check build` (IDF v5.5.3 + vendor compile stubs) | `stage3-m5-idf55-compile-check-2026-12-30.txt` (exit 0; app 0xe0c80 B) | PASS (compile-only; NOT v6.1 / NOT hardware) |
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

## Fresh-context reviewer findings
(pending; filled after reviewer run)
