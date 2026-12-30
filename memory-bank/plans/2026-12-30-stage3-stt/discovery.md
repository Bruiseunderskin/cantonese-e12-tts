# Stage 3 STT Implementation — Discovery / State (2026-12-30)

## Current stage / artifact / gate

- **Stage**: Stage 3 STT — **M0 gate remains FAIL/BLOCKED** (not flipped). This session is
  Build of the Stage 3 implementation on top of fast-forwarded `origin/stage3-stt-handoff`
  (`main` = `fc87fb6`).
- **Artifact**: code/scripts/artifacts listed in `docs/stage3-implementation-report.md`;
  plan artifacts in this folder.
- **Gate to pass next**: M0 five kill tests — gold set 200 daily + 50 commands + 50
  code-switch (0/300), partition arithmetic, internal heap reserve, kernel block
  benchmark, licence ledger. Only after all five PASS may M1 start.

## Decision frontier (facts vs Wed decisions)

Decided in this session by existing handoff/ADR scope + Wed "implement the stt and do it all":
- D-01 English code-switch units: main CTC head adds 38 lowercase ASCII graphemes;
  see `docs/stt-plan/adr/0008-english-code-switch.md`. [Decision by implementation need;
  supersedes ambiguity in ADR 0002; Wed can override.]
- D-02 Reverse lexicon/LM: deterministic local build from `dict_v1.bin` + small built-in
  command list; see `docs/stt-plan/adr/0009-reverse-lexicon-lm.md`. Not a corpus LM.
- D-03 Runtime/partition/arena: `stt` 2 MiB + `stt_lm` 1 MiB carved from old spare, dual OTA
  preserved; PSRAM buffers; see `docs/stt-plan/adr/0010-runtime-partition-arena-accepted.md`.

## Measured environment facts (this desktop, 2026-12-30)

- OS Windows; Python 3.13.3; torch 2.7.1+cu118 with CUDA available, RTX 4060 (8 GiB).
- MSYS2 gcc 15.2.0 present at C:\msys64\ucrt64 (host parity test); ESP-IDF v5.5.3
  installed at C:\Espressif (v6.1 NOT installed); no serial board ports (only COM1).
- `torchaudio` has no working backend; `ffmpeg`/`soundfile` absent; Python stdlib WAV
  path + optional ffmpeg fallback implemented in `scripts/stt_train.py`.
- No Common Voice extract / manifest / gold set on this desktop; no cloud LLM URL/key.

## Parked live questions (owner)

- Gold set 300 recordings + consent (Wed / recorder) — BLOCKED.
- Teacher/data licences (Common Voice teacher output rights, MCE/Wenet/MDCC) — review/blocked.
- Real ESP32-S3 hardware: IDF v6.1 build, flash app+stt partitions, RTF/heap/latency,
  half-duplex with TTS/G2P — blocked on Mac/hardware.
- Cloud LLM provider, endpoint, key and privacy terms for M6 live test — blocked on Wed.
- Real crowd/CV training data location transfer to RTX 4060 — blocked on Wed.
- Whether English auxiliary head or grapheme main-head policy is final (D-01) — Wed confirm.

## What changed vs earlier audit

- M0 label vocabulary is now frozen (`release/stt-labels-v1/vocab.json`).
- M0 partition arithmetic updated for split `stt`/`stt_lm`/`spare` (exact 16 MiB).
- M0 heap/kernel/gold set/licence blockers unchanged.
- M1/M2/M3/M4 implementation exists and is host-tested with a synthetic fixture; no real
  training has run and no gate is claimed.
