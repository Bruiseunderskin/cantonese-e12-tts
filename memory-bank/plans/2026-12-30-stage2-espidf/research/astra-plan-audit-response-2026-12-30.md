1) Verdict: APPROVE WITH FIXES

The architecture is sound, the milestone sequence is sensible, and the plan broadly respects ADRs 0001–0005. Measuring the existing model before investing in G2P or model enlargement is the correct engineering decision.

However, I would not authorize M0 execution until the M0-specific blockers below are resolved. The current measurement design could produce a misleading pass or fail, and the runtime licensing boundary remains unresolved.

Stage 1 establishes functional feasibility, not real-time feasibility. Neither the playback-inclusive RTF nor the upstream SIMD performance claim establishes the project's pure compute RTF.

2) Blocking findings
B1 — SIMD kernel provenance and licensing unresolved (before M0)

The performance-critical implementation is precisely the file whose MIT coverage is unconfirmed.

Fix:

Pin upstream repository, commit, file hashes, applicable licenses and modifications.
Do not infer MIT coverage from snt_nano.c or adjacent files.
Establish whether the kernel is covered by the upstream GPL-3.0 grant or obtain explicit clarification.
Separate permission for internal evaluation from firmware/source redistribution obligations.
If permission cannot be established, stop and ask Wed. Do not silently substitute portable C and treat its result as the intended architecture's performance.

The upstream 8.5× figure is motivation, not benchmark evidence.

B2 — M0 measurement protocol cannot support its kill gate

“Wi-Fi on/off once” contradicts reporting meaningful median/min/max. The timing boundaries and PROF configuration are unspecified.

Fix: Define before implementation:

text
audio_duration = generated_PCM_frames / model_sample_rate

compute_RTF = synthesis_wall_time / audio_duration

Start immediately before model inference; finish when corresponding PCM is produced.
Exclude G2P, logging, allocation/setup measured separately, playback waits and ring-buffer backpressure.
Include scheduling interruptions and memory contention during synthesis.
Use a nonblocking PCM sink for compute-only measurement.
Non-PROF release build for absolute RTF; separate PROF build for all nine stage timers.
At least five measured repetitions per fixture per Wi-Fi condition, following separately documented warm-up.
Pin CPU frequency, compiler optimization, ESP-IDF version, SIMD selection, memory placement and model hashes.
Preserve serial snt_par_run initially.

Use Wi-Fi-on median as the provisional M0 decision metric; report Wi-Fi-off separately.

Median compute RTF	Decision
<0.8	Provisional pass
0.8–1.0	Borderline; stop for Wed's decision
>1.0	Kill gate; optimize and repeat M0

M0 cannot certify ADR 0002 real-time compliance without the website workload.

B3 — M0 correctness gate has no acceptance threshold

“Compare against Stage 1” is not a pass criterion.

Fix: Freeze reference IDs, PCM, sample rate, sample count, correlation calculation, RMS-ratio tolerance and alignment policy. Recover the original Stage 1 acceptance thresholds or ask Wed. Compare before fades, volume scaling and I2S conversion.

A fast but numerically incorrect SIMD port must fail M0.

B4 — Missing mandatory milestone approval stops

Only M0 explicitly stops for approval.

Fix: Every M0–M5 gate must produce evidence, deviations, unresolved risks and a proposed next action. Stop until Wed explicitly approves progression. Missing hardware details, model artifacts or dictionary provenance require escalation, not assumptions.

B5 — Dictionary provenance and reference oracle (before M2)

ToJyutping's package license alone does not establish redistribution rights for every underlying reading dataset or generated dictionary.

Fix: Record source-level provenance, redistribution terms, extraction method and attribution. Require reproducible generation of 8,000 characters and 5,000 phrase exceptions, with the complete serialized artifact <256 KB, including indices and metadata.

The existing host tokenizer is not a valid unrestricted oracle: it supports functionality ADR 0001 explicitly excludes. Create a Stage-2-compatible reference mode and reviewed golden fixtures. Never invent missing readings.

3) Major findings
M1 — Real-time scheduling and memory contracts are incomplete

Specify task affinities, priorities, stack budgets, queue capacities and buffer ownership. TTS must outrank website work without starving Wi-Fi. Keep hot buffers in internal SRAM; explicitly budget DMA-capable memory.

I2S DMA does not automatically make playback nonblocking: i2s_channel_write() can block. Define a bounded-time writer or separate playback task. (docs.espressif.com)

Freeze sample rate, PCM width, channel layout and frame accounting. Measure internal/PSRAM minimum free heap, largest free block, stack high-water marks and arena peak independently.

M1/M3 — Required control contract is incomplete

Missing serial commands:

help, wifi status, log level, reset stats.

Require all exact log tags:

[BOOT][MEM][G2P][TTS][I2S][WEB][BENCH][ERROR]

Freeze exact HTTP methods and paths:

GET /, GET /api/status
POST /api/say, /api/g2p, /api/bench, /api/stop, /api/volume

Specify asynchronous acceptance, request IDs, bounded payloads, malformed UTF-8 rejection, busy 409, and stop availability even when queues are full. Retain ids permanently with inventory and length validation.

M3 — Local-only is insufficient security specification

Define AP/STA exposure, authorization, browser-origin protections, request limits and credential provisioning. Never expose secrets through logs, API responses, committed configuration or benchmark artifacts. Avoid logging complete submitted text by default. Log unknown code points without unnecessarily retaining utterances.

M4 — Streaming and hardening lack measurable gates

Define a clause scheduler state machine covering synthesis, playback, prefetch, cancellation and error recovery.

Require:

Bounded handling of punctuation-free input and oversized clauses.
Stop cancellation of active synthesis, pending clauses, PCM ring and queued DMA audio.
Numeric first-audio, stop-response and control-responsiveness budgets approved before testing.
Defined soak duration, zero unexpected underruns, watchdog resets and stale playback.
Explicit underrun detection, watermark reporting and dropped-log counters.

Measure request-to-first-PCM separately from request-to-first-I2S-output and audible onset. M0 without playback can measure only the former.

M1/M4 — Independent OTA rollback is underspecified

Design the 16 MB partition budget before M1 closes, including dual app slots, approximately 2 MB model growth, dictionary, recovery data and metadata.

ESP-IDF application rollback does not establish transactional recovery for independently updated model/dictionary partitions. (docs.espressif.com)

Define versioned token inventory, model and dictionary compatibility; integrity checks; atomic activation; fallback; and interrupted-update tests.

M5 — Benchmark suite is incomplete

Freeze all five sentences before M0 where usable as ID fixtures. Sentence #5 must contain at least 80 Chinese characters, excluding punctuation.

Require five measured repetitions per sentence, per-sentence median/min/max, Wi-Fi and actively exercised website, documented polling workload, supply conditions, volume, board identity, recordings and raw timing logs.

Report compute RTF separately from playback-inclusive RTF. Never compare unlike metrics as speedup evidence.

4) Minor findings
Model size is 359,008 bytes; distinguish decimal KB from KiB consistently.
Reconcile the stated board configuration with “board model unknown”; verify actual board identity before M0.
Decoder enlargement improving electronic artifacts is a hypothesis, not an established requirement.
Define whether network disconnection should cancel independently initiated local serial playback.
Reserved interfaces need contracts, not just names: ownership, sample-rate agreement, half-duplex exclusion and future arena sharing. Do not implement STT now.
5) ADR conflicts
ADR	Finding
0001	Unrestricted host-tokenizer equivalence conflicts with the accepted unsupported-character policy. Restrict the oracle.
0002	Website-free M0 is acceptable only as a preliminary kill gate, not final real-time qualification. Restore explicit RTF thresholds.
0003	Missing DMA, SRAM, sample-rate, versioning, scheduler and rollback acceptance criteria are compliance gaps.
0004	No direct conflict. Preserve future streaming STT and half-duplex boundaries without implementing them.
0005	Scope is compliant. Keep all four reserved interfaces and both control surfaces.

No ADR replacement is currently necessary if these fixes are adopted. Explicit re-decision is required before relaxing dictionary coverage/budget, changing core allocation, accepting borderline performance as real-time, expanding language support, abandoning independent rollback, or enlarging the model despite insufficient RTF headroom.

Authorization recommendation: revise the plan, resolve B1–B4, then authorize M0 only.

