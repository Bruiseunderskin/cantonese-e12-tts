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
| T9 | Real hardware M0/M5 tests | COM6 hardware STT boot/micprobe/sttprobe/listen + version/g2p/stop verified; TTS stub (no sound); gold set/kernel vendor deferred by Wed self-use approval | DONE (self-use COM6 hardware smoke; limitations in docs/evidence/stage3-m5-com6-hardware-2026-12-31.txt) |
| T10 | Live cloud LLM M6 | offline local commands verified on hardware; live endpoint/key deferred by Wed self-use approval | DEFERRED (Wed self-use approval 2026-12-31; no live cloud test) |
| T11 | Docs/memory/review/commit | report, verification.md, reviewer findings fixed (c4a54c697d), commits local | DONE (local; not pushed) |

| T12 | Refinements R1/R2/R3 | R1 English repeat fix; R2 English-heavy rejected; R3 clean polish selected (val120 unit CER 0.4167; val308 Han CER 0.7220; test667 Han CER 0.7162; CV300 Han CER 0.5792; EN CS still fails) | DONE (host + COM6 STT init/listen) |
