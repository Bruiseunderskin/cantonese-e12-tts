# ADR 0007 — Privacy and dialogue boundary

Date: 2026-12-30
Status: Accepted for planning

## Decision
Raw audio stays on device, no default audio logging/upload. Later dialogue sends recognised text to cloud LLM and receives reply text; on-device G2P/TTS speaks. Voice cloning/synthetic data requires consent.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.
