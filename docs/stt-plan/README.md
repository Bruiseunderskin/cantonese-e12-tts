# Cantonese STT on ESP32-S3

Status: planning only. No training, download, account, or firmware change approved yet.
Date: 2026-12-30

Goal: half-duplex Cantonese speech-to-text running only on ESP32-S3 N16R8, coexisting with existing Cantonese TTS/G2P firmware. Raw audio stays on device; cloud receives text only in later dialogue stage.

First version scope: clear near-microphone daily short sentences and commands. Not full dictation, not noisy far-field, not guaranteed code-switching.

## Documents
- Full plan: docs/plan/full-plan.md
- Glossary: GLOSSARY.md
- ADR 0001 S3-only half-duplex
- ADR 0002 Factorized Jyutping CTC 2M
- ADR 0003 Data and teacher licensing
- ADR 0004 Training compute budget
- ADR 0005 Runtime, partition, arena
- ADR 0006 Evaluation and kill gates
- ADR 0007 Privacy and dialogue boundary
- ADR 0008 English code-switch output units (implementation decision, 2026-12-30)
- ADR 0009 Reverse lexicon + bigram LM (implementation decision, 2026-12-30)
- ADR 0010 Runtime, partition, arena accepted/updated (implementation decision, 2026-12-30)
- Prior art: docs/plan/prior-art.md
- Things needed: docs/plan/things-needed.md
- Pre-mortem: docs/plan/pre-mortem.md
