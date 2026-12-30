# Astra audit — STAGE2-ESPIDF-PLAN.md

Date: 2026-12-30 14:18 (+0800)
Surface: Brave Browser (existing logged-in profile) → https://poe.com/chat/blqoi9anfa0me3623b
Model: **GPT-6.3-Astra** (Poe)
Prompt: `astra-plan-audit-prompt-2026-12-30.txt` (plan + GLOSSARY + ADRs 0001–0005 + Stage 1
context + runtime/licence facts + Stage 2 brief constraints)
Raw response: `astra-plan-audit-response-2026-12-30.md`

## Verdict

**APPROVE WITH FIXES** — architecture sound, milestone order sensible, plan broadly
respects ADRs 0001–0005; do not authorize M0 until blockers are fixed.

## Blocking findings (Astra)

- **B1 — SIMD kernel licensing unresolved before M0.** `snt_kernels_esp32s3.c` is the
  performance-critical file whose MIT coverage is unconfirmed. Pin upstream repo/commit,
  file hashes, licences and modifications; do not infer MIT from adjacent files; separate
  internal evaluation from redistribution obligations; stop and ask if permission cannot
  be established; don't silently swap in portable C and call it the architecture's result.
  The upstream 8.5× figure is motivation, not benchmark evidence.
- **B2 — M0 protocol cannot support its kill gate.** "Wi-Fi on/off once" conflicts with
  median/min/max; timing boundaries and PROF configuration unspecified. Requires exact
  `compute_RTF` formula, nonblocking PCM sink, non-PROF absolute RTF, separate PROF build
  for 9 stages, ≥5 measured runs per fixture per Wi-Fi state after warm-up, pinned CPU
  freq/compiler/IDF/SIMD/memory placement/model hashes, serial `snt_par_run` initially,
  Wi-Fi-on median as decision metric, and a bounded 0.8–1.0 handling table.
- **B3 — M0 correctness gate has no acceptance threshold.** Freeze reference IDs/PCM,
  sample rate/count, correlation calculation, RMS-ratio tolerance, alignment; compare
  before fades/volume/I2S conversion. Fast-but-wrong SIMD must fail.
- **B4 — Missing mandatory milestone approval stops.** Every M0–M5 gate must produce
  evidence, deviations, unresolved risks and proposed next action; stop until Wed
  explicitly approves progression.
- **B5 — Dictionary provenance and oracle.** Package licence alone may not establish
  redistribution rights for underlying readings; record source-level provenance,
  extraction, attribution; reproducible 8,000 chars + 5,000 phrase exceptions, complete
  serialized artifact <256 KB; existing host tokenizer is not a valid unrestricted oracle
  (it supports what ADR 0001 excludes); create Stage-2-compatible reference mode and
  reviewed golden fixtures; never invent readings.

## Major findings (Astra)

- M1 real-time scheduling/memory contracts incomplete: task affinities/priorities/stacks,
  queue capacities/buffer ownership, TTS outranks website without starving Wi-Fi, hot
  buffers internal SRAM, DMA-capable budget; `i2s_channel_write()` can block (define
  bounded-time writer / separate playback task); freeze sample rate/PCM width/channel/
  frame accounting; measure internal/PSRAM min free heap, largest free block, stack
  high-water, arena peak independently.
- M1/M3 control contract incomplete: missing serial commands `help`, `wifi status`,
  `log level`, `reset stats`; exact log tags `[BOOT][MEM][G2P][TTS][I2S][WEB][BENCH][ERROR]`;
  exact HTTP methods/paths; async acceptance + request IDs + bounded payloads + malformed
  UTF-8 rejection + busy 409 + stop available when queues full; retain `ids` with inventory
  and length validation.
- M3 security underspecified: AP/STA exposure, authorization, browser-origin protections,
  request limits, credential provisioning; never expose secrets via logs/API/committed
  config/bench artifacts; avoid logging complete submitted text by default; log unknown
  code points without retaining utterances.
- M4 hardening lacks measurable gates: clause scheduler state machine; bounded handling of
  punctuation-free/oversized input; stop cancels active synthesis/pending clauses/PCM ring/
  queued DMA; numeric first-audio/stop-response/control budgets approved before testing;
  soak duration, zero unexpected underruns/watchdog resets/stale playback; underrun
  detection/watermark/dropped counters; measure request-to-first-PCM separately from
  request-to-first-I2S-output/audible onset.
- M1/M4 OTA: design 16 MB partition budget before M1 closes (dual app slots, ~2 MB model
  growth, dictionary, recovery data/metadata); ESP-IDF app rollback does not establish
  transactional recovery for independently updated model/dictionary partitions; define
  versioned compatibility, integrity checks, atomic activation, fallback, interrupted-
  update tests.
- M5 incomplete: freeze all five sentences before M0; #5 ≥80 Chinese chars excluding
  punctuation; ≥5 runs per sentence, per-sentence median/min/max, Wi-Fi + actively
  exercised website, documented polling workload, supply conditions, volume, board
  identity, recordings, raw timing logs; report compute RTF separately from
  playback-inclusive RTF; never compare unlike metrics.

## Minor findings (Astra)

- Model size 359,008 bytes; distinguish decimal KB vs KiB.
- Reconcile stated board config with "board model unknown"; verify board identity before M0.
- Decoder enlargement improving electronic artifacts is a hypothesis, not a requirement.
- Define whether network disconnection cancels independently initiated serial playback.
- Reserved interfaces need contracts (ownership, sample-rate agreement, half-duplex
  exclusion, future arena sharing), not just names; do not implement STT.

## ADR conflicts table (Astra)

| ADR | Finding |
| --- | --- |
| 0001 | Unrestricted host-tokenizer equivalence conflicts with accepted unsupported-character policy. Restrict oracle. |
| 0002 | Website-free M0 is acceptable only as a preliminary kill gate, not final real-time qualification. Restore explicit RTF thresholds. |
| 0003 | Missing DMA, SRAM, sample-rate, versioning, scheduler and rollback acceptance criteria are compliance gaps. |
| 0004 | No direct conflict; preserve future streaming STT and half-duplex boundaries without implementing them. |
| 0005 | Scope compliant; keep all four reserved interfaces and both control surfaces. |

No ADR replacement currently needed if fixes are adopted. Authorization recommendation:
revise plan, resolve B1–B4, then authorize M0 only.

## Disposition vs revised plan

- B1 → plan D2 + M0 scope (GPL-3.0 default, pinned hashes, stop if unclear).
- B2/B3 → plan M0 measurement definitions + correctness gate thresholds.
- B4 → plan gate rule: every M0–M5 stops for Wed approval.
- B5 → plan D3 + M2 licence gate + v1-strict oracle.
- Major/minor fixes → plan M1/M3/M4/M5 sections.
- **Conflict noted:** Astra suggests 0.8–1.0 M0 median stops for Wed's decision; Wed already
  accepted D6 (0.8–1.0 may proceed to M1, borderline, no model growth). Plan keeps Wed's
  decision and records the difference.
