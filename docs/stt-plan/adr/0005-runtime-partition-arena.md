# ADR 0005 — Runtime, partition, arena

Date: 2026-12-30
Status: Proposed

## Decision
Preserve TTS model and G2P dictionary. Decide OTA shrink vs single OTA before integration. Recover heap before adding STT; current heap min about 11 KB is unsafe. Weights/buffers prefer PSRAM, SRAM arena capped/measured, ESP-DL/PIE kernels preferred over generic runtime.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.
