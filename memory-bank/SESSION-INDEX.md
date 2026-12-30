# Session Index

Append-only index of `memory-bank/SESSION.md` entries. Read `activeContext.md` plus the
latest entry on open; use this index to find earlier context.

| Date | Session | Stage / topic | Outcome | Entry |
| --- | --- | --- | --- | --- |
| 2026-12-30 | Stage 1 ESPHome friend test | Stage 1 friend test | Historical (Mac/hardware) | `SESSION.md` §"Stage 1 ESPHome friend test" |
| 2026-12-30 | Stage 2 Discover | plan audit, grill, Astra + Jev audits | Historical (Mac) | `SESSION.md` §"Stage 2 Discover" |
| 2026-12-30 | Stage 2 M0 + speed follow-up | M0 + response-speed | Historical (Mac/hardware) | `SESSION.md` §"Stage 2 M0 + Stage 1 response-speed follow-up" |
| 2026-12-30 | Stage 2 M1–M5 complete | on-device G2P + full firmware | PASS on hardware (Mac) | `SESSION.md` §"Stage 2 M1–M5 complete" |
| 2026-12-30 | Dinner sentence 400 + dict fix | dict universal glyph | Fixed (Mac) | `SESSION.md` §"Fix dinner sentence 400 + final dict universal glyph fix" |
| 2026-12-30 | Stage 3 STT Audit + M0 | audit, kernel proxy, INMP441, dataset research, CV yue audit, labels, Kaggle probes/preflight | M0 FAIL/BLOCKED; data/licence/heap/kernel open | `SESSION.md` §"Stage 3 STT Audit + M0" |
| 2026-12-30 | Stage 3 STT implementation (Windows desktop) | branch merge, vocab/LM/model/trainer/eval/firmware, host + compile checks, reviewer fixes, VAD/dialogue parser tests | Implementation landed; M0 gate still FAIL/BLOCKED; no real training/hardware | `SESSION.md` §"Stage 3 STT implementation" + follow-up |
| 2026-12-31 | Stage 3 real-data distillation overnight | FLEURS/CV yue 86.5h, Qwen0.6B teacher, v1→v5, soft-tone C/Python decoder, final experimental model | M0 FAIL/BLOCKED; v5 FLEURS test Han CER 0.7425 / CV 0.5995; English CS unsolved; commits 0d79f85a78 + 4997b6ea8f | `SESSION.md` latest |

Note: this file was absent before 2026-12-30; earlier sessions live only in `SESSION.md`.
| 2026-12-31 | Stage 3 COM6 hardware + R1/R2/R3 refinements | self-use gate approval, COM6 STT smoke, refinements | R3 selected (val308 Han 0.7220, CV300 0.5792); hardware STT init/listen pass, RTF 3.53; English CS fails | `SESSION.md` latest |
| 2026-12-31 | Listen early-idle debug + dynamic reload + PCM/VAD proof | warmup/VAD fix, `/api/stt/reload`, `/api/stt/pcm` | Hardware Listen stays active, reload ok, real clip decoded 8/27 tokens; RTF 0.81; English quality still low | `SESSION.md` latest |
