# Stage 3 STT — Tickets (tracer slices)

| # | Slice | Acceptance (observable) | Status |
|---|---|---|---|
| T1 | Freeze vocab + ADR 0008 | vocab JSON/header hashes stable; selftest passes | DONE (host) |
| T2 | Reverse lexicon/LM + ADR 0009 | LM blob deterministic 492,036 B; `nei5 hou2` -> 你好 | DONE (host) |
| T3 | Features + model + streaming parity | param count 1,775,360; C vs Python mel/logits/tokens/text match | DONE (host) |
| T4 | Training CLI + smoke + export | synthetic CUDA 160 steps loss 10.99 -> 0.009; export 1,813,496 B | DONE (host; synthetic only) |
| T5 | Host eval + decoder/commands | eval JSON parity cos 0.999998; commands pass | DONE (host) |
| T6 | Firmware C modules + integration | compile/link IDF v5.5.3 + stubs exit 0; routes/serial added | DONE (compile-only) |
| T7 | Partition images + audit | exact 16 MiB; model 1.81 MB < 2 MiB; LM 492 KB < 1 MiB | DONE (host) |
| T8 | Real data training (CV 10h) | teacher+CV data prepared on 4060, v5 int8 model exported and evaluated | DONE (host; experimental, not production quality) |
| T9 | Real hardware M0/M5 tests | requires board, IDF v6.1, INMP441, TTS regressions | BLOCKED |
| T10 | Live cloud LLM M6 | requires endpoint/key/terms + hardware | BLOCKED |
| T11 | Docs/memory/review/commit | report, verification.md, reviewer findings fixed (c4a54c697d), commits local | DONE (local; not pushed) |
