# ADR 0010 — STT runtime, partition and arena (accepts/updates ADR 0005)

Date: 2026-12-30
Status: Accepted for implementation (supersedes Proposed ADR 0005 on layout; hardware timing still unverified)

## Decision
- Flash layout preserves TTS `model` @0xA20000, `dict` @0xC20000, `meta` @0xC60000.
  Split old `spare` 0x390000 into: `stt` 0x200000 @0xC70000 (2 MiB), `stt_lm` 0x100000
  @0xE70000 (1 MiB), `spare` 0x90000 @0xF70000. Dual OTA (`app0`/`app1`) is preserved.
- Model: 1,775,360-param causal conv factorized CTC (d=256, 5 blocks, k=5, expansion 2).
  int8 per-output-channel weights, float32 LayerNorm/activations. Synthetic-smoke export
  measured 1,813,496 B (< 2,097,152 B with 283,656 B margin; real trained blob TBD).
- Memory: weights/scales/LN and LM are memory-mapped from flash partitions; all STT
  working buffers (model state 31,104 B, decode beam 207,968 B (97 layers x 8 beam x 268 B), features ~9.8 KB,
  mic ring 32 KB, pre-roll 6.4 KB, task stacks 6 KB each) come from PSRAM heaps. No
  internal SRAM arena is added; TTS 88,000 B arena and heap reserve remain untouched.
- Core assignment: STT task Core1 priority 5 (staggered with half-duplex TTS; TTS/I2S
  remain Core1 priorities 6/7), dialogue HTTP task Core0 priority 4, mic driver task
  Core0 priority 5. TTS rejects new work while STT is active and STT refuses when TTS
  is busy/audio_out not idle.
- Privacy: mic is off unless explicitly triggered (`POST /api/listen` or serial
  `listen`); ring is cleared on stop; raw audio never logged/uploaded; cloud LLM gets
  recognised text only over HTTPS with cert bundle.

## Rejected
- Sacrificing `app1` OTA slot now (not needed: 2 MiB + 1 MiB fit old spare).
- Internal SRAM STT arena (M0 heap probe showed 16 KB/64 KB internal alloc fails).
- Claiming RTF <0.8: **not measured on hardware**; the gate remains open until M5.

## Consequences
- Partition audit must be re-run; `scripts/build_stt_partition.py` builds images.
- Heap/PSRAM budget must be measured on real hardware before M5 gate.
