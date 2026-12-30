# ADR 0001 — S3-only, half-duplex

Date: 2026-12-30
Status: Accepted for planning

## Decision
STT runs only on ESP32-S3. No LAN, phone, cloud ASR, or other chip in V1. Listen and speak alternate; shared arena. Full-duplex and echo cancellation deferred. Barge-in keyword may be added later.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.

Update 2026-12-30: Wed confirmed parallel with Wu TTS refinement; no barge-in stop keyword in V1.
