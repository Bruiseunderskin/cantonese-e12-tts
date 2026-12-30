# Stage 2 Discovery — plan audit + Round 1 frontier

Date: 2026-12-30
Stage: 2 (ESP-IDF architecture + local TTS) — **Discover**
Artifact: this file (plan audit + frontier questions)
Gate to pass: frontier empty; research facts answered or parked; Wed confirms shared
understanding and approves the updated `STAGE2-ESPIDF-PLAN.md` before M0 starts.
Task size: multi-session (M0–M5, stop at each milestone gate).

## Inputs read

- `STAGE2-ESPIDF-PLAN.md`, `GLOSSARY.md`, ADR 0001–0005 from
  `/Users/wed/Downloads/cantonese-tts-s3-docs (1).zip` (GLOSSARY + ADRs byte-identical to
  the first zip by sha256; Stage 2 plan is new).
- `memory-bank/activeContext.md`, `memory-bank/SESSION.md`,
  `docs/esp32-s3-friend-test-report.md`, Stage 1 evidence.
- Staged upstream component `esp32-s3/components/sanotts/` (gitignored),
  `distillation/cantonese_frontend.py`, `scripts/bootstrap.py`,
  `THIRD_PARTY_NOTICES.md`.
- Note: repo has no tracked `AGENTS.md` or `PIPELINE.md`; pipeline followed from the
  prompt / `memory-bank` conventions.

## Audit verdict

The plan's **direction and order are sound** (M0 compute RTF first, kill gate,
G2P before website, website before clause streaming, benchmark last). It matches ADR
0002's stated order and Stage 1's baseline numbers. But it is **not ready to approve as
written**: there are 4 blocking decisions and 8 concrete omissions against the brief /
ADRs that must be fixed before M0 starts.

## A. Blocking findings (need Wed decision — see frontier)

### A1. Host tokeniser contradicts ADR 0001 (affects M2 acceptance)

ADR 0001 and the Stage 2 brief say v1 supports Traditional Chinese + Cantonese
colloquial characters + punctuation only; English, numbers, Simplified Chinese are
**unknown → log + skip, never guess**. The current host reference
`distillation/cantonese_frontend.py` does the opposite:

- converts numbers to Chinese words (`_number_words`, `normalize()`, line ~175);
- pronounces English via `cmudict` (`_english_tokens()`);
- reads Simplified characters via ToJyutping.

M2 acceptance says "fixed sentences match host tokenisation". With the current host
frontend that is impossible for sentences containing English/numbers/Simplified without
violating ADR 0001. A v1-strict reference (or a `--v1-strict` mode) is needed. ADRs are
accepted; this must be decided, not silently changed.

### A2. Upstream licensing boundary is not as clean as the plan's risk line implies

- Repo `THIRD_PARTY_NOTICES.md` says the upstream runtime/component stays GPL-3.0 and
  "are not copied into this MIT repository".
- Upstream `LICENSE.MIT` (at pinned `fda16d2`) lists `snt_nano.c/.h`, `snt_port.h`,
  `snt_kernels_ref.c`, `nano_q8_meta.h` as MIT.
- But **`snt_kernels_esp32s3.c` has no SPDX header and is NOT in the MIT file list**;
  by the upstream repo default it is GPL-3.0-or-later. That file is the S3 PIE SIMD
  kernel: its own header says portable C kernels run the model at **1.58 xRT** and the
  SIMD kernels at **0.185 xRT (8.5x)**. M0 needs this file to pass the kill gate.
- `snt_matvec_esp32s3_asm.c` (SPDX MIT) and `snt_port_esphome.c` (SPDX MIT) are also
  not in the exhaustive LICENSE.MIT list. Conservative reading: treat the whole staged
  upstream component as GPL-3.0 unless clarified with Ampixa.

Consequence: Stage 2 firmware using the S3 kernels is likely a GPL-3.0 binary. Giving
the board/firmware to a friend is distribution → GPL source obligation. Need a decision
on project licence/distribution before M0, not "risk" only.

### A3. Dictionary licence source unnamed

Plan says "確認字典授權來源" inside M2 but names no source, and ADR 0001/0002 say if no
clear licence source, stop and report. Facts found:

- Host uses `ToJyutping` 3.3.0 (CanCLID). Package/repo licence is **BSD-2-Clause**
  (`LICENSE`), data is bundled as `ToJyutping/trie.txt` (371 KB). README credits
  "canto.hk Visual Fonts for providing Cantonese pronunciation data"; no separate data
  licence is stated in the package.
- Alternative with explicit data licence: `rime/rime-cantonese` (CC-BY-4.0) — but host
  reference would need rebuilding from that source.
- 8,000 chars + 5,000 phrases + `<256 KB` is a hard brief requirement; plan softened it
  to "目標低過 256KB".

### A4. M0 measurement protocol is under-specified (blocks M0 results being accepted)

- **Stage breakdown:** `snt_nano.c` already has `SNT_NANO_PROF` with stages
  `duration, acoustic, embed+stemLN, trunk dw+LN, trunk pw int8, head LN+quant,
  head int8+spec par, ifft, ola+emit+dc` (`snt_nano.c:1322-1395`, report at
  `snt_nano.c:1366`). `elapsed_us` is the whole-call timer (`snt_nano.c:1450,2144`).
  The source explicitly warns PROF adds a few percent overhead and absolute RTF must
  come from a **non-PROF build** — so M0 needs two builds/modes, not one run.
- **Fixture & parity:** Stage 1 gate used golden row 0 `cv22-0393421b43` (42 ids,
  280 frames, 71,424 samples, frozen `SANOTTS_R00_DURS`, row seed). Plan does not say
  whether M0 uses this row/frozen durations/seed for corr/RMS parity, nor a numeric
  tolerance for "compare against Stage 1" (Stage 1 gate: corr 0.985955, rms_ratio
  1.013893; thresholds corr>0.98, 0.8<rms<1.25; host-ref 0.987887/0.995239).
- **Runs:** brief requires median/min/max over **at least 5 runs**; plan says "有
  median／min／max" but not N or run conditions.
- **Wi-Fi on/off:** undefined (STA connected? just `esp_wifi_init`? traffic? which AP
  credentials?), and M0 has no website yet.
- **First-audio latency:** undefined (start event? first non-empty PCM callback? first
  I2S DMA write? end of first clause?). M0 says "via ids path" but does not say whether
  I2S playback is in M0 at all.
- **Arena:** allocation rule for the standalone port not specified (Stage 1 used
  largest free internal block − 16,000 B + 16; boot gate 110,992 B, API 94,608 B;
  fixed `SANOTTS_ARENA_FIXED 84208`). `snt_weights_resident()` requires internal SRAM.

## B. Plan omissions/gaps against brief/ADRs (will patch into plan)

1. **M1 serial commands incomplete:** brief requires `help, status, mem, say, g2p, ids,
   stop, bench, volume, wifi status, log level, reset stats`; plan lists only
   `ids/say/g2p/status/mem/bench/stop/volume`. Missing `help`, `wifi status`,
   `log level`, `reset stats`.
2. **M1 `say`/`g2p` before M2:** M1 includes these commands but G2P only exists in M2.
   Need explicit M1 behaviour (return clear "G2P not available until M2" error; `ids`
   is the M1 playback path).
3. **Log tags & fields missing:** brief requires tags `[BOOT] [MEM] [G2P] [TTS] [I2S]
   [WEB] [BENCH] [ERROR]` and specific fields (boot, flash/PSRAM, heap/PSRAM free+min,
   model/dict size+load time, WiFi IP, input text, Jyutping, token IDs, unknown chars,
   stage timings, audio duration, RTF, first-audio latency, ring level, I2S underruns).
   Plan only says "Structured serial log＋command parser".
4. **M1 Wi-Fi responsiveness acceptance has no metric:** plan says "Serial／Wi-Fi 唔
   block" but defines no check (e.g., ping RTT / HTTP / API latency during playback)
   and no website exists until M3.
5. **M2 spec gaps:** hard `<256KB`; invalid UTF-8 must not crash (brief); definition
   of unknown chars incl. English/numbers/Simplified; token/dictionary version error
   behaviour.
6. **M3 API detail:** brief lists `GET /`, `GET /api/status`, `POST /api/say`,
   `/api/g2p`, `/api/bench`, `/api/stop`, `/api/volume`; plan abbreviates. Missing:
   website must not display Wi-Fi password; AP password/STA provisioning mode; `409`
   busy contract details. M1 also needs WiFi init for M0/M1 tests.
7. **M4 ADR 0003 items missing from plan:** fixed sample-rate contract (model output =
   I2S = buffer sizes, no resampling), hot-path buffers in internal SRAM, central
   config header including reserved mic pins (WS=GPIO4, SCK=GPIO5, SD=GPIO6 comments),
   text-normalization layer separated from G2P, token/dictionary/model format version
   checks at load, clause scheduler state machine, power/brownout conditions in
   benchmark, reserved interface stubs for `audio_in`/`vad`/`stt`/`dialogue`.
8. **M5 report gaps:** exact 5 benchmark sentences not listed (#5 "long paragraph ≥80
   Chinese chars" needs actual text); missing unknown-character count, char/token
   count, G2P time, synthesis time, audio duration, power conditions; benchmark state
   must be "with Wi-Fi/website running" (currently only in risk list, not M5).
   Also plan doesn't say benchmark trigger path (serial `bench` vs website) or whether
   network latency is included in first-audio latency.
9. **Partition table / OTA:** M1 says "partition table" but gives no A/B OTA slots,
   data partition layout for model/dict, or model/dict version/update path; Stage 1
   layout has two 7.9 MB app slots and no data partition.
10. **Runtime reality check:** `snt_port_esphome.c` makes `snt_par_run` serial (upstream
    measured second core as marginally slower: 0.3863 vs 0.3828 xRT) and pins scratch
    id 0. Plan should not assume Core 1 split alone improves pure compute RTF; Stage 2
    port needs its own `snt_par_run`/`snt_now_us`/`snt_scratch_id` implementation.
11. **M0 deliverables:** plan does not state required output format (raw serial log,
    measurement table, pass/fail, build/flash/run instructions) that the brief demands
    per milestone.
12. **IDs debug path** is kept (M0/M1), good. Reserved interfaces are named in
    Architecture but not in any milestone acceptance.

## C. Verified facts useful for the decisions

- Board still attached at `/dev/cu.usbmodem1101`; Stage 1 firmware flashed.
- Official ESP-IDF v5.5.4 at `~/esp/esp-idf` (python 3.12 env) and ESPHome 2026.12.3
  available. Stage 2 IDF version is not stated in plan; recommendation: pin v5.5.4.
- `snt_nano.c` runtime is platform-free C99; needs `snt_port.h` symbols
  (`snt_dot_s8`, `snt_matvec_s8`, `snt_weights_resident`, `snt_dot_s16s8`,
  `snt_matvec_s16s8`, `snt_par_run`, `snt_now_us`, `snt_scratch_id`) plus
  `snt_kernels_ref.c` and the ESP32-S3 SIMD files.
- Stage 1 numbers to compare against: gate PASS corr 0.985955 / rms_ratio 1.013893;
  arena_peak 84,208 B; playback-inclusive RTF 1.121–1.141; pure compute RTF unknown.
- ToJyutping 3.3.0 package BSD-2-Clause; host frontend uses `ToJyutping` + `cmudict`.
- Upstream runtime MIT scope + S3 kernel licence caveat as in A2.

## D. Round 1 frontier — questions for Wed

Answer each with yes/no or choice; recommended answer is what "yes" accepts.

### Q1 — Where does Stage 2 code and docs live?

- (a) In `cantonese-e12-tts` under a new subdirectory (e.g. `firmware/`), copying
  `GLOSSARY.md`, `docs/adr/0001..0005`, `STAGE2-ESPIDF-PLAN.md` into the repo docs.
- (b) New sibling repo/folder `cantonese-tts-s3/` containing firmware + those docs.
- (c) Other.

**Recommend:** (a) `firmware/` inside this repo — model blobs, golden data, host
tokeniser and Stage 1 evidence stay together; no new repo needed. Docs copied into
`docs/adr/` + `GLOSSARY.md`.

### Q2 — Upstream licence boundary / SIMD kernel decision

Facts: `snt_nano.c` etc. are MIT per upstream LICENSE.MIT; `snt_kernels_esp32s3.c`
(no SPDX, absent from MIT list) gives 8.5x speedup (0.185 xRT vs 1.58 xRT scalar);
`THIRD_PARTY_NOTICES.md` currently says upstream runtime is GPL-3.0 fetched separately.

- (a) Treat the staged upstream component as GPL-3.0, fetch it into a gitignored
  `vendor/` dir via pinned bootstrap (same as Stage 1), keep this repo MIT, and
  provide Stage 2 firmware source under GPL-3.0 when sharing binaries. **Recommend.**
- (b) Ask Ampixa to clarify whether `snt_kernels_esp32s3.c`/asm/port are MIT; block
  M0 until clarified.
- (c) Replace S3 SIMD kernels with own MIT implementation (new scope, risk to RTF).
- (d) Make the Stage 2 firmware project GPL-3.0 and vendor the files in its tree.

### Q3 — Dictionary source & licence for M2

- (a) Use ToJyutping 3.3.0 (BSD-2-Clause package; matches existing host tokeniser),
  include BSD notice + attribution, and note canto.hk data credit. **Recommend** if
  Wed accepts the package licence as covering `trie.txt`; fallback to (b) if Wed
  wants an explicit data licence.
- (b) Use `rime-cantonese` (CC-BY-4.0) and regenerate the host reference from it
  (may differ from ToJyutping on phrase readings).
- (c) Wed provides another licensed source (name/path needed) — dictionary work
  stops until then.

### Q4 — M0 measurement protocol

Confirm:
- Fixture = golden row 0 `cv22-0393421b43` (42 ids / 280 frames / 71,424 samples),
  frozen `SANOTTS_R00_DURS`, same seed; corr/RMS compared to Stage 1 gate
  (`corr>0.98`, `0.8<rms_ratio<1.25`, expected ≈ 0.985955 / 1.013893).
- Absolute compute RTF from a **non-PROF** build; separate **`SNT_NANO_PROF=1`** build
  for the 9-stage breakdown (duration / acoustic / decoder stages), stage shares only.
- `N ≥ 5` runs per condition; report median/min/max for RTF, stage us, first-audio
  latency, heap/PSRAM/arena.
- Wi-Fi on/off = same minimal app, STA connected to the Stage 1 AP vs radio stopped
  (no website in M0).
**Recommend:** yes to all, with IDF v5.5.4 pinned.

### Q5 — M0 I2S playback and first-audio latency definition

- (a) M0 includes I2S output: one null-sink run measures pure compute RTF; one I2S run
  measures first-audio latency from `ids` command → first non-empty PCM callback /
  first I2S DMA write, plus audible check. **Recommend.**
- (b) M0 compute-only (null sink), first-audio latency deferred to M1; M0 "first-audio
  latency" means time to first PCM callback only.
- (c) other.

### Q6 — M0 kill gate at 0.8–1.0 (borderline)

- (a) median compute RTF >1.0 → stop and optimize; 0.8–1.0 → go to M1 but mark
  borderline, do not invent/grow model size, optimize before M4/M5. **Recommend.**
- (b) >0.8 → stop immediately (stricter than brief's `>1.0` kill gate).
- (c) 0.8–1.0 also stops until <0.8.

### Q7 — v1 G2P policy vs existing host frontend

- (a) On-device v1 follows ADR 0001 strictly: Traditional/Cantonese + punctuation;
  English/numbers/Simplified = unknown → log + skip. Add a v1-strict reference path
  for M2 parity tests; keep the existing bilingual host frontend for Stage 1 demos.
  **Recommend.**
- (b) Change ADR 0001 / v1 scope to support numbers+English+Simplified as the current
  host frontend does (larger scope, needs ADR update first).
- (c) other.

### Q8 — Wi-Fi / AP mode & credentials storage for M0–M3

- (a) STA from a gitignored build-time config (same pattern as Stage 1 secrets) +
  fallback AP with password; Wi-Fi password never logged/returned by the website or
  API; credentials not in git. **Recommend.**
- (b) AP-only with password (no STA) — simpler, phone connects directly.
- (c) STA-only (no AP), credentials in NVS via provisioning command later.
- (d) other.

### Q9 — Benchmark corpus #5 and trigger path (M5)

- (a) Use the 4 given sentences verbatim + this 80+ char Traditional Chinese
  paragraph (no English/digits/Simplified), measured via serial `bench` (on-device
  compute timing, no network) while Wi-Fi + website are running; report website
  first-audio latency separately. **Recommend.**
  Candidate #5 (85 Chinese characters, no English/digits/Simplified):
  `今日係十二月三十號，我想試下喺呢部機上面跑廣東話語音合成，睇下速度夠唔夠快，可唔可以順暢咁講完一段長啲嘅說話，等我知道實際表現同埋仲有咩地方要改善，然後再決定下一步應該點樣做會好啲。`
  (Please approve or supply your own text.)
- (b) Wed supplies exact #5 text; benchmark triggered from website instead.

---

## Round 1 status — RESOLVED (2026-12-30)

Wed answered **"全部照建議"** → Q1–Q9 recommendations accepted and recorded as D1–D9 in
the revised plan (plus D10 IDF v5.5.4 pin).

External audits run at Wed's request:

- **Poe GPT-6.3-Astra** via Brave Browser (existing session; chat
  `https://poe.com/chat/blqoi9anfa0me3623b`): verdict **APPROVE WITH FIXES**.
  Blockers: B1 SIMD kernel licensing; B2 M0 protocol/kill-gate measurement; B3 M0
  correctness threshold; B4 mandatory stop at every milestone gate; B5 dictionary
  provenance + host oracle. Major: M1 scheduling/memory contracts, M1/M3 command/log/API
  gaps, M3 security, M4 measurable streaming/hardening gates, OTA partition + data
  transactional rollback, M5 complete corpus/metrics. Artifacts:
  `research/astra-plan-audit-2026-12-30.md`, `astra-plan-audit-response-2026-12-30.md`,
  `astra-plan-audit-prompt-2026-12-30.txt`.
- **Jev** (`@jkudish/jev-mcp@0.5.0`, `jev-latest`): `jev_verify` returned 2 verified
  (Stage 1 baseline; G2P policy at low confidence 0.42 review) and 4 contradicted claims
  (M0 protocol completeness, serial command completeness, SIMD licence resolution, M5
  corpus/metrics). `jev_decide` → `revise_then_m0` **0.99** (start as-is 0.00;
  all three requirements supported for revise; start as-is contradicted). Artifacts:
  `research/jev-plan-audit-2026-12-30.md`, `jev-plan-audit-2026-12-30.json`.

Disposition:
- Docs copied into repo per D1: `GLOSSARY.md`, `docs/adr/0001`–`0005`.
- Revised plan written: `docs/STAGE2-ESPIDF-PLAN.md` (D1–D10, M0 exact definitions,
  every-milestone approval stops, Astra/Jev fixes incorporated).
- Conflict kept visible: Astra recommends 0.8–1.0 M0 median stop for Wed's decision;
  Wed's D6 says proceed to M1 but borderline/no model growth. Plan keeps Wed's D6.
- No Stage 2 code written yet.

**Current gate:** revised plan awaits Wed's explicit approval → then start **M0 only**.
