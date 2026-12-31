# Session Log

## 2026-12-30 — Stage 1 ESPHome friend test

**Objective:** Build, flash and run Wu's ESP32-S3 Stage 1 friend test per
`docs/esp32-s3-friend-test.md`; produce the report and gate decision.

**Actions:**
- Installed ccache 4.14.4 (brew) and verified official ESP-IDF v5.5.4 at
  `~/esp/esp-idf` (installed esp32s3 tools into `~/.espressif` python 3.12 env).
- Installed ESPHome 2026.12.3 via `uv tool`; ran
  `bootstrap.py --no-vocos --esp32` (with `SSL_CERT_FILE=/etc/ssl/cert.pem`).
- Fixed generator/header bug: `sanotts_golden.h` missing `#endif` after
  `extern "C" {`.
- Identified board: ESP32-S3 rev v0.2, 16 MB quad flash, 8 MB octal PSRAM, MAC
  `10:20:ba:6f:12:80`, `/dev/cu.usbmodem1101`.
- Wed confirmed XiaoZhi wiring (BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7); updated YAML
  pins explicitly and pinned `framework.version: 5.5.4` for the official IDF path.
- Switched logger `hardware_uart` to `USB_SERIAL_JTAG` to capture app logs on the
  native USB port; rebuilt with `IDF_CCACHE_ENABLE=1` (ccache verified).
- Wed filled Wi-Fi credentials in gitignored `secrets.yaml`; rebuilt, flashed.
- Captured boot serial log (gate PASS) and ran API session: `Run correctness
  gate`, both presets, and `say` with host-tokenized "多謝咁多位".
- Wed listened: heard phrases clearly; timbre 電音 is the known TinyVocos decoder
  limitation (acoustic student itself is cleaner; full Vocos clean).
- Wrote `docs/esp32-s3-friend-test-report.md`, evidence logs, verification.md.

**Verified:**
- `esphome compile esp32-s3/sanotts-cantonese-s3.yaml` (IDF v5.5.4, ccache) → exit 0;
  `CMakeCache.txt` has `CCACHE_ENABLE:UNINITIALIZED=1`; ccache 2,530 cacheable /
  1,300 hits; firmware `cantonese-e12-s3.bin` 2,981,664 B, RAM 215,771/341,760 B,
  flash 2,981,543/8,126,464 B.
- `esphome upload ... --device /dev/cu.usbmodem1101` → hash verified, success.
- Serial boot gate: `DEVICE: gate samples_compared=71424 corr=0.985955
  rms_ratio=1.013893 ==> PASS`; arena_bytes 110,992, arena_peak 84,208;
  heap setup 170,412/126,976; esphome-up 170,064/126,976; PSRAM free 8,375,432.
- API on-demand gate: PASS, same corr/rms; us 3,370,969, rtf 1.1327,
  arena_bytes 94,608, arena_peak 84,208.
- Preset "Play Cantonese test": 42 tokens, 265 frames, 2.816 s, us 3,176,739,
  rtf 1.1281, arena 94,608/84,208.
- Preset "Play short Cantonese test": 22 tokens, 142 frames, 1.504 s, us 1,688,390,
  rtf 1.1226, arena 94,608/76,528.
- API `say` (多謝咁多位 ids): 22 tokens, 142 frames, 1.504 s, us 1,686,059,
  rtf 1.1210; `tokenize_for_esp32.py` output matched README example.
- All synthesis runs rc=0; `macs_scalar=0` (SIMD path used); all `say` RTF values
  include I2S back-pressure (component warning).

**Decisions:**
- Stage 1 wiring = XiaoZhi (15/16/7), not repo default 5/6/7; recorded explicitly.
- Pin ESP-IDF 5.5.4 in YAML to use the official `~/esp/esp-idf` checkout; accept
  ESPHome "not recommended version" warning.
- Logger moved to USB_SERIAL_JTAG for this USB-only bench.
- Stage 1 gate passed ⇒ Stage 2 may start; do not start Stage 2 in this session.

**Lessons:**
- ESPHome 2026.12.3 uses the YAML framework version for codegen; if forcing a
  custom `IDF_PATH`, pin `framework.version` to match or link flags mismatch
  (Log V2 `__wrap_esp_log_format`).
- On ESP32-S3 native USB-Serial/JTAG, `logger.hardware_uart: UART0` hides app
  logs; use `USB_SERIAL_JTAG` to capture them on the same port as esptool.
- ESPHome `16kB` = 16,000 B (decimal), visible in `arena_bytes = largest - 16000 + 16`.

**Status:** ✅ Complete — Stage 1 report and evidence committed to working tree
(uncommitted); Stage 2 not started.

---

## 2026-12-30 — Stage 2 Discover: plan audit, grill, Astra + Jev audits

**Objective:** Audit `STAGE2-ESPIDF-PLAN.md`, grill the frontier with Wed, run the
requested external audits (Poe GPT-6.3-Astra via Brave; TypeSafe Jev), and revise the plan.

**Actions:**
- Read STAGE2 plan + GLOSSARY + ADR 0001–0005 (new zip; GLOSSARY/ADRs byte-identical to
  prior zip) + Stage 1 report/evidence + staged runtime + host frontend.
- Verified runtime facts: `SNT_NANO_PROF` 9-stage profiling (`snt_nano.c:1322-1395`);
  `snt_nano.c` elapsed timer; serial `snt_par_run` (`snt_port_esphome.c`);
  `snt_kernels_esp32s3.c` has no SPDX and is absent from upstream `LICENSE.MIT`;
  host frontend converts numbers/reads English/Simplified vs ADR 0001 unknown policy;
  ToJyutping 3.3.0 package BSD-2-Clause, data credit canto.hk.
- Wrote discovery audit + Round 1 frontier (Q1–Q9); Wed answered "全部照建議" → D1–D9
  (plus D10 IDF v5.5.4 pin).
- Opened Brave's existing Poe tab with GPT-6.3-Astra (via UI automation) and ran the
  requested audit on the plan + ADRs + glossary + context: **APPROVE WITH FIXES** (B1–B5
  + major/minor findings + ADR conflicts). Saved prompt/response under
  `memory-bank/plans/2026-12-30-stage2-espidf/research/`.
- Ran installed TypeSafe Jev (`@jkudish/jev-mcp@0.5.0`, `jev-latest`) using Keychain key:
  `jev_verify` 2 verified / 4 contradicted (Stage 1 baseline verified; M0 protocol,
  serial commands, SIMD licence resolution, M5 corpus/metrics contradicted; G2P policy
  claim low confidence 0.42 review); `jev_decide` → `revise_then_m0` 0.99.
- Copied docs into repo per D1: `GLOSSARY.md`, `docs/adr/0001`–`0005`; wrote revised
  `docs/STAGE2-ESPIDF-PLAN.md` incorporating D1–D10, Astra B1–B5/major fixes, Jev
  findings, milestone stop gates; kept Wed D6 vs Astra borderline note visible.

**Verified:**
- `docs/STAGE2-ESPIDF-PLAN.md` exists (18 KB), includes M0 exact measurement definitions,
  correctness thresholds `corr>0.98` & `0.80<rms_ratio<1.25`, non-PROF vs PROF builds,
  N≥5, WiFi on/off, arena rule, all 5 benchmark sentences, stop gates each milestone.
- Astra raw response saved (`astra-plan-audit-response-2026-12-30.md`, 9.1 KB), verdict
  APPROVE WITH FIXES; Jev raw JSON saved (`jev-plan-audit-2026-12-30.json`), decision
  0.99 revise_then_m0.
- `docs/adr/0001`–`0005` and `GLOSSARY.md` copied unchanged from zip; no secrets in any
  artifact (grep checked).

**Decisions:** D1–D10 recorded in plan; Wed's D6 (0.8–1.0 proceeds borderline) retained
despite Astra's stricter suggestion; no Stage 2 code started.

**Lessons:**
- Jev verify is evidence-sensitive; low-confidence verdict (0.42) must be treated as
  inconclusive; Jev decide plus Astra audit converged on "revise before M0".
- Brave AppleScript JS-from-Apple-Events disabled; used UI scripting + DevTools console
  `copy()` (Poe) and System Events AX tree for page text.
- AST/plan audits must check actual file licence headers + upstream LICENSE.MIT scope,
  not adjacent-file SPDX assumptions.

**Status:** ✅ Plan revised — **awaiting Wed approval gate** before M0 only.

---

## 2026-12-30 — Stage 2 M0 + Stage 1 response-speed follow-up

**Objective:** After Astra follow-up approval, execute official ESP-IDF v6.1
Stage 2 M0 (pure compute RTF via ids), then Wed's Stage 1 speed follow-up
(4 sentences, 10 runs, stage breakdown, WiFi/API, Core0/1, I2S/whole vs
clause streaming, 2MB projection). No G2P/website/STT feature work.

**Actions:**
- Verified official ESP-IDF v6.1 tag at `~/.espressif/v6.1/esp-idf`
  (commit `fff9895c82d744c7237be8847347bdd1b07c6643`, GCC 15.2.0 via
  `xtensa-esp-elf` esp-15.2.0_20251204, Python 3.14.4); added `esp32s3` to
  `~/.espressif/idf-env.json` v6.1 targets (backup `.bak-stage2-idf61`) so export
  exposes Xtensa GCC.
- Implemented `firmware/` ESP-IDF v6.1 project: model data partition
  (`model` @0xA20000, header versions/hash validated via PSA SHA-256), native
  `snt_port_idf.c`, partition table (dual 5 MB OTA apps, 2 MB model, 256 KB dict,
  64 KB meta, spare), persistent arena pool, M0 golden gate + PROF build.
- Ran M0: gate PASS corr 0.985955/rms 1.013893, arena_peak 84,208, macs_scalar=0;
  M0 golden compute RTF median 0.3339 (callback also stream-compared reference
  PCM). Found WiFi transient heap allocation fragmented block → scalar fallback
  (~0.85); fixed by persistent arena pool allocated after WiFi before tasks.
- Built speed follow-up firmware: `speed_bench.c`, `bench_fixtures.c` (host
  tokenised s1–s4, s4 85 Han chars/91 chars/348 tokens/6 clauses),
  minimal measurement-only HTTP `/status` on port 80 (not M3 website).
- Ran modes (1 warm-up + 10 measured each): mode1 Core1 null WiFi+API,
  mode2 Core0 null WiFi+API, mode3 anchored WiFi/API off, PROF stage build,
  mode4 I2S whole (volume 0.30 rerun), mode5 I2S clause streaming (volume 0.30).
  API poller every 200 ms; raw logs + summaries in `docs/evidence/`.
- Wed asked about PyroArts: web/GitHub search found no public PyroArts TTS/ESP32
  repo/product; existing Cantonese TTS projects are PC/server-class; no drop-in
  on-device replacement found.
- Lowered I2S bench volume to 0.30 during testing after Wed reported loud.

**Verified (real hardware, official ESP-IDF v6.1, -O2, per-TU fast-math):**
- Pure compute (mode1 Core1 WiFi+API on): s1 0.4437 s RTF 0.2949;
  s2 0.8171 s RTF 0.2902; s3 0.8253 s RTF 0.2920; s4 6.0070 s RTF 0.2876.
  First PCM ready 174–256 ms; all 240 measured runs full SIMD (`macs_scalar=0`).
- PROF: decoder 76.5–77.0% (head int8+spec 22.8%, ifft 18.7%, ola 10.6%),
  acoustic 21–22%, duration 1.4–1.5%.
- WiFi/API off (mode3 anchored): RTF 0.2824–0.2871; WiFi+API on costs ~1.8–2.7%,
  +4.7–5.3 ms first PCM.
- Core0 vs Core1: compute within ~0.6%, but API poll loss 87.69% vs 3.44%; keep
  TTS Core1.
- I2S whole vs clause: s4 first I2S 258.2 ms → 184.9 ms (-73.3 ms); playback
  finish 23.13 s → 22.53 s; clause audio 22.336 vs 20.885 s (per-clause bos/eos);
  0 underruns. Playback RTF 1.08–1.10 whole / 1.009–1.122 clause.
- API poll: mode1 3.44% loss median 40.5 ms; mode4 <1% loss median 28.5 ms;
  mode5 0.93% loss median 29.6 ms.
- Memory: mode1 pool 98,704 B, run free 55,400/largest 17,408/min 37,764,
  PSRAM ~8.319 MB; mode5 ring 12,288 B, free 33,932/largest 15,360.
- 2 MB projection: linear ~1.60–1.64 RTF (2 MiB ~1.68–1.72); fixed iFFT/OLA
  ~1.22–1.25; decoder-only to fill 2 MB ~1.65 → all >1.0 fail; budget decoder
  ≤~0.78 MB / total ≤~0.98 MB for <0.8 projection.

**Decisions:**
- Stage 2 IDF pin v6.1 tag (D10), compiler/fast-math fixed (D11); M0 PASS;
  speed follow-up complete; M1–M5 feature work paused until Wed says resume.
- Recommend proceed with ESP-IDF architecture, don't enlarge decoder to 2 MB;
  if enlarging, stay within projected budget or optimize decoder/iFFT first.

**Status:** First push `cf1df7b` (Stage 1 + Stage 2 plan + M0 initial) done;
speed follow-up commit/push pending final mode4 rerun verification.


---

## 2026-12-30 — Stage 2 M1–M5 complete (on-device G2P + full firmware)

**Objective:** Complete all Stage 2 M1–M5 per Wed's "bro do all m1 - m5": on-device G2P
(dictionary, oracle, parity), Core0/Core1 architecture, serial + HTTP API + mobile
website, clause streaming, hardening, benchmark; M2 dictionary expanded per Wed's
later request ("universal ones").

**Actions:**
- Built `scripts/build_g2p_dict.py` from ToJyutping 3.3.0 data + E12 inventory; final
  dict `release/g2p-dict-v1/dict_v1.bin`: **8,000 chars + 7,000 phrase exceptions**,
  1,891 syllables, **245,180 B** (all 7,000 selected phrases are true exceptions);
  manifest + `firmware/main/g2p_format.h`/`g2p_inventory_v1.h`; BSD-2 licence copied.
  Initial version 5,000 phrases/193,768 B; expanded after Wed asked "more universal
  ones" + "what should be considered universal? how big": kept 8,000 common Traditional
  chars (wordfreq + Cantonese + forced), grew phrase exceptions to 7,000 (top frequency
  + forced) within 256 KB; documented full ToJyutping 26,738 chars + 11,096 exceptions
  ≈514,769 B needing ~640 KB partition, not adopted. ADR 0001 amended 2026-12-30.
- Implemented full firmware main modules: `config.h`, `log_ring`, `normalize`, `dict`,
  `g2p`, `pcm_ring`, `audio_out`, `tts`, `control`, `bench`, `web` + `web_assets.h`,
  `wifi_ctrl` (STA + WPA2 AP fallback via `ota_password`→`BENCH_AP_PASSWORD`),
  model getters, reserved `audio_in/vad/stt/dialogue` headers; new `app_main.c` and
  `CMakeLists.txt`; `sdkconfig.defaults` main stack 16384→8192.
- Serial console via USB-Serial/JTAG: help/status/mem/say/g2p/ids/stop/volume/bench/
  reset/version/model/log level/wifi status|off. HTTP server + embedded mobile page
  (no external assets, no browser tokenization) and `/api/say|g2p|bench|stop|volume|status`.
- Flashed app + dict; found/fixed on hardware:
  - I2S player task stack overflow at 2,560 B (arrays 480 samples) → 3,584 B + 240-sample
    blocks.
  - Phrase binary search in `dict.c` had sign reversed (no phrases matched) → fixed;
    all parity MATCH.
  - Long API `say` crashed/rebooted due `g2p_tokenize` ~4 KB stack decode arrays on HTTP
    task 4 KB stack → moved scratch to PSRAM; HTTP stack raised to 5,120.
  - Arena greedy pool 98,704 B left largest heap block 7,680 B so bench task 8,192 B
    failed → capped arena to 88,000 B; bench succeeds with heap_free ~20 KB idle.
  - `/api/volume` plain body skipped first digit; Origin check allowed any http origin
    → fixed parser and exact Host/Origin matching.
  - Website slider/status volume sync fixed.
- Evidence captured: boot + serial commands + M2 parity (`stage2-m1-*`, `stage2-m2-*`),
  API HTTP tests + mobile screenshot (`stage2-m3-*`), clause stream 85-Han, stop,
  wifi off/reboot recovery, meta erase/write/match (`stage2-m4-*`), M5 25-run raw log
  + status poll JSONL + parsed summary (`stage2-m5-*`). Secret scan 0 hits.
- Wrote `docs/stage2-m1-m5-report.md` (gates, universal definition/size table, M5
  table, limitations), updated `firmware/README.md`, root README status, ADR 0001,
  memory bank, `requirements-g2p.txt`.

**Verified (final firmware, real hardware):**
- Boot: IDF v6.1, heap_free 234,128/largest 172,032, PSRAM 8,388,608; model load
  25,009 µs, dict 245,180 B load 16,950 µs SHA OK; meta match=1; arena 88,000;
  PCM ring 20,480 B; boot heap_free 22,968; WiFi STA 192.168.128.120 PS off.
- M2 parity: all 5 cases MATCH ids+Jyutping (22/42/48/75/348 tokens); sentence4
  unknown=8 (E S P 3 2 - S 3) logged+skipped; long 85-Han = 348 tokens, 91 chars.
- M3: API 200/400/409/403 statuses all pass; 513 B oversize 400; mobile page 5,653 B,
  Chromium 390×844 G2P preview works, status model/dict 245180 B shown; secrets 0 hits.
- M3/M4 streaming: long say 6 clauses/358 tokens first PCM 218.1 ms/audio 22.4533 s/
  playback 22.693 s/underruns 0; short 2 clauses/3.104 s first 177 ms/playback 3.299 s/
  underruns 0; ids path 6 tokens/0.5013 s/underruns 0; stop mid-play after 2 s
  (queue=5 ring=10176) cancels clean canceled+1.
- M4 WiFi off: host API URLError, serial+G2P work (heap_free 87,216), reboot restores
  STA + API 200. Meta erase with `--after no_reset` captured `meta write=ok` then
  `meta match=1`; flash meta magic 0x4D455441 v1. OTA enabled boot `state=2`.
- M5 final: s1–s5 tokens 10/48/43/75/348; RTF medians 0.2744/0.2889/0.2885/0.2862/
  0.2869 (min–max in report); G2P medians 344/1133/963/1979/6001 µs; first_ms 102.3/
  182.6/180.6/188.2/254.3; 25 runs `scalar=0`; arena_peak 84,208; heap during bench
  11,844/min 11,268; PSRAM 8,300,240; 25 run lines + 5 summaries + done canceled=0.

**Decisions:** Keep persistent arena capped 88,000 B; PCM ring 10,240 samples (427 ms)
for smooth clauses; dict 8k chars/7k exceptions (ADR 0001 update); LAN-only web no auth;
model/dict stay manual separate partition flashes; AP fallback implemented but not
hardware-tested; data A/B update, bad-OTA rollback test, fade acoustic measurement,
and STT/VAD/audio_in/dialogue remain out of scope/limits.

**Status:** M1–M5 PASS; reports/evidence in working tree. Final commit/push still to do.


## 2026-12-30 — Fix dinner sentence 400 + final dict universal glyph fix

- Earlier M1–M5 commit `0780632` was already pushed; confirmed remote `origin/main` equals HEAD.
- User reported `上星期晚，我第一次為女朋友準備晚餐。…最後，我們點了外賣。` → HTTP 400 `invalid_text`.
- Root causes: 12 clauses > old `CFG_MAX_CLAUSES=8`; dict missed `為`/`吃` due `s2t` variants;
  `説`/`嚐` not guaranteed; `「」` not ignored.
- Fix: `CFG_MAX_CLAUSES 8→24`; generator uses `s2hk`/`s2tw` validity/weights and forces
  `為吃説嚐`; ignore `「」『』`; dict final 8,000 chars/7,000 phrases = **245,180 B**, 1,891
  syllables, sha `9e54371d…`; rebuild/flash app+dict.
- Verified: `/api/g2p` 200 (100 chars, 358 tokens, unknown=[]); `/api/say` 200 clauses=12,
  tokens=380, audio 24.064 s, first audio 182 ms, playback 24.265 s, underruns=0,
  playback_rtf=1.0084. Parity 6/6 MATCH; M5 rerun final dict RTF medians
  0.2762/0.2888/0.2875/0.2863/0.2870; 25/25 scalar=0; 25 runs+5 summaries.
- Evidence refreshed: `stage2-m3-user-sentence-*`, API tests, boot/serial, meta write/match,
  M2 parity, M5 bench; report/README/ADR/memory updated.

---

## 2026-12-30 — Stage 3 STT Audit + M0 (blocked)

- Initialized `AGENTS.md` and `PIPELINE.md` in repo root.
- Extracted/read attached `cantonese-stt-s3-plan-adr.zip` (17 files, SHA `a204d68d…`),
  copied to `docs/stt-plan/`; wrote `docs/stage3-stt-audit.md`,
  `docs/stage3-licence-ledger.md`.
- Audit findings: ADR 0002 Jyutping-only vs V1 English code-switch requirement;
  existing G2P dict has no reverse Han lexicon/LM; CV download terms block data;
  ADR 0005 Proposed; spare flash fits 2 MiB STT leaving 1,638,400 B; no local
  torch/kaggle/ESP-DL; no gold set; mic driver reserve-only.
- M0 artifacts: `scripts/stt_m0_label_inventory.py` (1,891 syllables / 644 bases /
  20 onsets / 54 finals / 6 tones), `scripts/stt_metrics.py` self-test,
  `scripts/stt_partition_audit.py` (exact 16,777,216 B; spare remainder 1,638,400 B).
- Added `m0_stt_probe.c` + serial `sttprobe`, built/flashed; measured on real S3:
  PSRAM 2,000,000 B + 524,288 B alloc ok; internal 64 KB/16 KB alloc fail;
  largest internal 12,288 B; heap restored 20,256 B. M0 gate FAIL.
- Wrote `docs/stage3-m0-report.md`, `docs/stage3-m0-m6-status.md`, evidence
  `docs/evidence/stage3-m0-*`; no downloads/accounts/installs/purchases/publishing.
- TTS regression after diagnostic build: `/api/say 你好` 200, idle, underruns 0.
- Next unblock: ADR decisions (English code-switch, reverse LM, partition/arena),
  approved legal data/runtime, 300-sentence gold set + mic verification, ESP-DL/PIE
  operator audit, then rerun M0 kill tests before M1.

### Stage 3 M0 follow-up: kernel proxy

- Extended `m0_stt_probe` with existing `snt_matvec_s8` 32x256 int8 proxy; rebuilt/flashed.
- Measured: internal SRAM PIE 958.0M MACs/s (`simd_delta` only); PSRAM scalar fallback
  29.6M MACs/s (32.4x slower); internal alloc 16 KB/64 KB still fail.
- Linear-only estimate 2M params x 25 fps: PIE ~0.052 RTF, scalar ~1.69; not an STT
  encoder block / not a gate pass. TTS `/api/say 你好` regression 200, underruns 0.
- M0 gate remains FAIL/BLOCKED; no downloads/accounts/installs used.

### Stage 3 M0 follow-up: INMP441 diagnostic

- Added `m0_mic_probe_run` + `micprobe` serial command (I2S RX ws=4/sck=5/sd=6,
  16 kHz, 32-bit, no raw audio stored); built/flashed.
- Real S3 result: 20,480 samples (1.28 s), mean=-17, RMS=2313, peak=29443,
  read_fail=0; `i2s_platform` warning controller 0 occupied but capture worked.
  Evidence: `docs/evidence/stage3-m0-mic-probe-2026-12-30.log`.
- Production `audio_in` still reserve-only; M0 gate remains FAIL/BLOCKED; no
  downloads/accounts/installs/purchases/publishing.

### Stage 3 dataset research: self-use posture + shortlist

- Wed clarified the effort is **personal self-use only** (non-commercial, no
  product, no rehost/publishing); recorded in `docs/stage3-licence-ledger.md`
  and `docs/stage3-dataset-options.md`.
- Top dataset shortlist:
  1. **Common Voice `yue`** — 203.39 h validated, CC0; only via Mozilla Data
     Collective, no-rehost/email terms still apply.
  2. **AlienKevin/wordshk_cantonese_speech** — 114,988 rows, CC-BY-4.0; public,
     provenance still needs checking.
  3. **CanCLID/zoengjyutgaai** — 188.25 h, CC0; single storyteller / domain mismatch.
  4. **MCE / Whisper_MCE** — 34.8 h Cantonese-English code-switch; research-only
     terms, HF licence unspecified; confirm with author.
  5. **WenetSpeech-Yue** — 21,800 h; HF CC-BY-NC-4.0 vs repo Apache-2.0 conflict;
     non-commercial self-use research candidate only until resolved.
  6. **MDCC** — 73.6 h read speech; signed research licence required, no redistribution.
  7. **FLEURS `yue_hant_hk`** — 3,120 rows, CC-BY-4.0; evaluation only (~10 h train).
- Other: FLEURS eval; CUMIX 16 h code-switch request; ShefCE/MagicData/longmaodata
  are NC-ND and deferred; ASCEND is Mandarin-English; avoid CV mirrors/derivatives.
- Sources: Keenable + Parallel searches 2026-12-30; detailed table in
  `docs/stage3-dataset-options.md`; provenance/licence rows in
  `docs/stage3-licence-ledger.md`.

### Stage 3 data download + CV yue 28.0 audit

- Wed added `MDC_API_KEY` in `~/.zshrc`; obtained presigned URL for
  `cmxnw3k8400dn06mn1qk9ko5p` (CV Scripted Speech 28.0 Cantonese) without printing
  key/URL; downloaded 6,440,284,705 B tarball to `~/Downloads`, verified SHA-256
  `7afbdbb40db467d89f530a666c8cb11e50c492101f352dfa9ace574b56ca191e` against API checksum,
  deleted `/tmp/mdc_response.json`, extracted to `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue`.
  Tarball/extract remain outside repo; no rehost.
- Audit (`docs/evidence/stage3-m0-cv-audit-2026-12-30.json`): validated 184,838 clips /
  196.657 h measured (README 203.39 h), 1,089 speakers, 17,669 sentence IDs; official
  train 7,411 clips/8.266 h/96 spk, dev 5,126/6.177 h/181, test 5,126/6.625 h/801; all
  speaker/sentence/path overlaps 0, one clip per sentence; 0 missing clips.
- Official train only 8.27 h (<M1 10 h). Non-leaky pool (official train sentence_ids,
  speakers not in dev/test): 58,582 rows / 60.168 h / 107 speakers / 7,411 sentence IDs.
  Built deterministic 10 h manifest `~/data/cantonese-stt/manifests/train10h-v1.tsv`:
  9,566 rows / 10.0004 h / 107 speakers / 5,079 sentence IDs; overlap 0; SHA-256
  `8f7c82759b4f7f2f1c7b6cb60f5ca10a900210df1ff0b373ab70775491c008c8`.
- CV has only 211 Latin-token rows (0.11%) and no digits; code-switch needs MCE/CUMIX.
  Clips sampled 32 kHz mono MP3; dict unknown CJK rate 0.76% (surface dictionary only).
- M1 training still blocked: no torch/torchaudio or approved runtime; M0 still FAIL
  (gold set 0/300, internal heap fail, kernel block proxy, teacher/Wenet/MDCC licences).
- `memory-bank/SESSION.md` also records self-use posture + top dataset shortlist.

### Stage 3 M0 follow-up: label audit + on-device CV G2P metric

- Label audit on 10 h CV manifest: 9,566 rows / 94,072 Han chars; ToJyutping
  missing Han 0; 1,307 unique syllables; 645/9,566 rows have 8k-dict unknown;
  dict-vs-ToJyutping mismatch 294/8,921 (3.30%); 16 syllables outside device
  1,891-syllable inventory (`aam1 dan1 hai1 jaa1 kan2 lam3 lan2 leng1 mang1
  mit1 naai6 nan2 ngap1 nung1 paat6 zek1`).
- Redacted source CV sentences from mismatch_examples (MDC no-reshare), keeping
  dict/ToJyutping readings only.
- On-device POST /api/g2p over all 9,566 manifest sentences: 9,566/9,566 ok,
  0 errors; device tokens 396,513; 645 unknown rows / 678 unknown chars; wall
  475.639 s; HTTP round-trip min 19.49 / median 35.78 / p95 126.09 / max 1,181.15
  / mean 49.51 ms (network+HTTP, not pure CPU).
- M0 gate remains FAIL (gold set 0/300, internal heap, kernel block proxy,
  teacher licences); M1 training still blocked by no torch/torchaudio or
  approved Kaggle runtime.

### Stage 3 Kaggle probes (2026-12-30)

- Kaggle CLI authenticated (`wedsamuel1230`); quota GPU 30 h / TPU 20 h.
- Private GPU probe `wedsamuel1230/cantonese-stt-environment-probe` pushed;
  still QUEUED (no GPU consumed at last check).
- Existing private notebook `wedsamuel1230/stt-test` pulled/inspected and pushed
  with a CPU probe: COMPLETE; Python 3.13.18, torch 2.11.0+cpu, CUDA False,
  internet HTTP 200, `/kaggle/input` empty.
- `UserSecretsClient().get_secret("MDC_API_KEY")` in CLI-pushed `stt-test` failed
  with ConnectionError; Kaggle CLI metadata has no secrets field, so UI-secret or
  time-limited presigned URL route is required.
- CV tarball not uploaded to Kaggle (MDC no-rehost); M0 gate still FAIL and no
  training started.

### Stage 3 Kaggle M1 preflight completed (CPU)

- `wedsamuel1230/stt-test` v6 completed with public Kaggle MCE mirror
  `johnsonhk88/hong-kong-cleaned-mixed-cantonese-english-speech` (Kaggle page
  licence missing; original Whisper_MCE research-only; preflight only).
- 3,983 clips selected = 10.0005 h; 3,783 train / 200 val; char vocab 2,417;
  model 1,976,658 params (CNN + BiGRU char-level CTC; not factorized Jyutping).
- 400 steps; train 523.34 s; device CPU torch 2.11.0+cpu; loss first-20 mean
  11.0094 -> last-20 mean 5.0648; val loss 4.9265; val CER 1.0.
- Checkpoint `/kaggle/working/m1_preflight.pt` (SHA-256 `689aa140…`) saved
  locally under `~/data/cantonese-stt/preflight/`.
- Evidence: `docs/evidence/stage3-m1-kaggle-preflight-2026-12-30.json`.
  Status: **preflight only; M0 still FAIL; not M1 PASS; CV pending.**
- No CV data uploaded to Kaggle; GPU probe still queued.

### Stage 3 local Mac M1 preflight prep

- `scripts/stt_local_cv_preflight.py --check-only` passed on local CV manifest:
  9,566 rows, 10.0004 h, 1,307 syllables, 0 missing clips; 5-clip ffmpeg decode
  sample 1.093 s. No CV transcripts/paths in repo evidence.
- Empty Python 3.14.4 venv created at `~/.venvs/stt`; `uv pip install --dry-run
  torch numpy` resolved 11 packages / 7 downloads (torch 2.16.0, numpy 2.6.0).
  No package installed and no training run; install approval still required.
- Estimated local preflight: install ~1-3 min; default 600 s training loop +
  validation ~10-12 min; not measured. M0 gate still FAIL; M1 not PASS.

---

## 2026-12-30 — Stage 3 STT implementation (Windows desktop, handoff merge)

**Objective:** Merge `origin/stage3-stt-handoff`, read the handoff/pipeline rules, and
implement Stage 3 STT end-to-end as far as this desktop allows (no hardware/data/cloud
credentials present), keeping M0 gate honesty.

**Actions:**
- Read RULES.md (from `wedsamuel1230/skills` main), AGENTS.md, PIPELINE.md,
  activeContext/SESSION; `SESSION-INDEX.md` absent (recorded skipped in omp). Chose
  multi-session playbook and copied its steps verbatim into todo with skipped reasons.
- Fast-forward merged `main` with `origin/stage3-stt-handoff` (`fc87fb6`); implemented on
  `stage3-stt-handoff` tree.
- Froze factorized vocab + ADR 0008 (main 683 = blank + 644 toneless + 38 English
  graphemes; onset 21/final 55/tone 7; 1,891 syllables; sha256 `9e8d143f…`).
- Built deterministic reverse lexicon/LM + ADR 0009: `release/stt-lm-v0/stt_lm.bin`
  492,036 B (1,891 syl / 7,919 chars / 7,000 phrases / 8,329 bigrams, sha `bafc1cb4…`).
- Added `scripts/stt_features.py`, `stt_model.py` (1,775,360 params causal conv, int8
  per-output-channel export), `stt_decode.py`, `stt_train.py` (factorized CTC + aux
  forced-align CE, checkpoints/resume/budget, synthetic fixture), `stt_export.py`,
  `stt_eval.py`, `stt_selftest.py`, `stt_host_selftest.c`, `build_stt_partition.py`,
  and `build_stt_reverse_lexicon.py`.
- Implemented firmware `stt_format.h`, `stt_partition.*`, `stt/{stt_features,stt_model,
  stt_decode,stt}.*`, `audio_in/audio_in.*`, `vad/vad.*`, `dialogue/dialogue.*`,
  `secrets_stt.example.h`; partitioned `stt` 2 MiB @0xC70000 + `stt_lm` 1 MiB @0xE70000
  + `spare` 0x90000 @0xF70000 (dual OTA preserved, ADR 0010); integrated boot/serial
  (`listen`, `stt`, `chat`), `control` busy/stop/status, HTTP `/api/stt`, `/api/listen`,
  `/api/dialogue`, and website Listen/Partial/Text/Dialogue panel.
- Ran synthetic CUDA smoke on RTX 4060 (torch 2.7.1+cu118), export/parity/eval, C host
  parity (MSYS2 gcc 15.2.0), partition audit, and IDF v5.5.3 compile-only check with
  gitignored vendor compile stubs (not v6.1, not hardware).
- Fresh-context reviewer `Stage3Review` found 7 issues (P1 timeout unreachable; P2
  dialogue half-duplex gap, resume normalization mismatch, beam-width parity overclaim;
  P3 syllable cap silent drop, dropped-row silent skip, unsafe torch.load). All fixed
  and re-verified; findings recorded in `memory-bank/plans/2026-12-30-stage3-stt/verification.md`.

**Verified (commands/results):**
- `git merge --ff-only origin/stage3-stt-handoff` → `fc87fb6`.
- `python scripts/stt_selftest.py` → `stt_selftest_ok` (11/11 bool checks;
  `docs/evidence/stage3-m3-host-selftest.json`).
- `python scripts/stt_train.py --fixture synthetic --device cuda --epochs 20 --steps 160
  --batch 8` → CUDA true, RTX 4060; params 1,775,360; 160 steps in 5.82 s; loss
  10.9908 → 0.0092; **synthetic only, NOT M1 gate** (`stage3-m1-synthetic-smoke-2026-12-30.json`).
- `python scripts/stt_export.py --checkpoint ... --out ...` → 1,813,496 B (1,771,264
  weights + 25,592 scales + 16,384 LN + 256 header); fits 2 MiB with 283,656 B margin;
  `stage3-m4-int8-export-2026-12-30.json`.
- `python scripts/stt_eval.py --fixture synthetic --checkpoint ... --model-bin ...` →
  quant parity main cosine min 0.999998; unit CER 0.0 on fixture
  (`stage3-m3-synthetic-eval-2026-12-30.json`).
- C host parity (MSYS2 gcc, `scripts/stt_host_selftest.c`) → status pass: mel max_abs
  9.63e-5; logits cosine ≈1.0 / max_abs 1e-5; 17/17 greedy tokens match; text match;
  `nei5 hou2`→`你好`; ambiguous 13-syllable match (`你好今日天氣好好我地去飲茶`);
  80-syllable run rc=0 len=240; `停`→stop (`stage3-m4-c-host-parity-2026-12-30.json`).
- Resume smoke: 8-step checkpoint + resume 8-step → step 16, input_mean/std 0/1 restored.
- `python scripts/stt_partition_audit.py` → end 16,777,216 exact; stt 2,097,152;
  stt_lm 1,048,576; LM 492,036 fits; spare 589,824; dual OTA preserved.
- `idf.py -B build_check build` (ESP-IDF v5.5.3 + temporary gitignored vendor stubs +
  placeholder secrets) → exit 0; app `cantonese-e12-s3.bin` 0xe0cc0 = 920,768 B; 82% free.
  **Compile-only caveat: not v6.1, stub vendor not real TTS, not hardware.**
- Hardware: **not run** (no serial board; only COM1; no IDF v6.1; CV data/gold set/cloud
  key absent). M0 gate remains **FAIL/BLOCKED**; M1–M6 not PASS.

**Decisions:** ADR 0008 English graphemes in main CTC head + aux heads; ADR 0009
deterministic reverse lexicon + bigram LM from dict_v1.bin + built-in commands; ADR 0010
partition split / PSRAM buffers / half-duplex / privacy boundary.

**Lessons:** (1) Host parity test caught real C frontend chunk/frame bugs and decode
tie-order issues that compile checks alone would not. (2) Compile check with explicit
stubs is valuable for integration but must be labelled compile-only. (3) Reviewer found
real device-logic bugs (unreachable timeout, dialogue half-duplex gap) — keep fresh-context
review before any hardware flash.

**Status:** Commits on `stage3-stt-handoff`: `5bdea28878` (implementation), `732e991b91`
(LM blob), `c4a54c697d` (reviewer fixes) + docs follow-up; not pushed. M0 gate remains
FAIL/BLOCKED; next unblock = real CV data/gold set/licences + Mac IDF v6.1 hardware run.

### Stage 3 follow-up — VAD + dialogue parser host tests (2026-12-30)

- Added pure-C `firmware/main/dialogue/dialogue_parse.{h,c}` (JSON escape/extract, SSE line
  parse, sentence splitter); refactored `dialogue.c` to use it; non-stream fallback now
  accumulates whole 4096 B body across lines; SSE lines >2047 B ignored with warning
  instead of silent truncation.
- Added `scripts/dialogue_parse_selftest.c` (12 checks pass) and `scripts/vad_selftest.c`
  (600 ms endpoint at frame 29, 12 s max at frame 600, 0 low-noise starts).
- Re-ran IDF v5.5.3 compile-only check with temporary gitignored vendor stubs: exit 0,
  app 0xe0ce0 = 920,800 B; stubs/build removed after check.
- Evidence: `docs/evidence/stage3-m6-dialogue-parse-selftest-2026-12-30.json`,
  `docs/evidence/stage3-m5-vad-selftest-2026-12-30.json`,
  updated `stage3-m5-idf55-compile-check-2026-12-30.txt`, report/verification/activeContext.
- M0 gate still FAIL/BLOCKED; hardware/live-cloud rows still BLOCKED.

---

## 2026-12-31 — Stage 3 real-data distillation + model improvement (Windows RTX 4060)

**Objective (Wed):** find open permissive Cantonese datasets/teachers and actually distil a
better STT for daily Hong Kong Cantonese + English code-switching; use Poe/Muse for advice;
work overnight.

**Advisors:** 3 rounds with Gemini-4-Neon (Poe on Brave) + Muse AI "阿福"; consensus in
`docs/stage3-model-improvement-advisors.md`: drop noisy frame-KD, expand unique speaker-diverse
data, augmentation/dropout/cosine/EMA, soft-tone decoder, separate tone CTC/peak alignment,
honest code-switch reporting (MCE quarantined). Poe worked after user login; Muse used as
fallback.

**Data/teachers:**
- Adopted google/fleurs yue_hant_hk (CC-BY-4.0, teacher Qwen3-ASR-0.6B-Cantonese-HK
  Apache-2.0 pseudo-labels 1,935/7.24h), FLEURS en_us (CC-BY-4.0, 1,425/3.95h),
  Common Voice yue via JackyHoCL/common_voice_22_yue mirror (original CC0; 66,862/75.29h,
  human colloquial transcripts) = **70,222 clips / 86.48h unique v5 mix**. Raw data outside git.
- Rejected wordshk_cantonese_speech (synthetic hiujin TTS provenance), MCE (no license),
  johnyy212 jyutping CTC teacher (measured SER 74.8%), hon9kon9ize jyutping (401 gated).
- ctl/wav2vec2-large-xlsr-cantonese (Apache-2.0) used for frame-level soft targets in
  v1/v4; measured SER 23.8% on 5 FLEURS clips.

**Training/eval iterations (details `docs/stage3-real-data-distillation.md`):**
- v1 baseline: external FLEURS dev toneless SER 0.853, Han CER 0.931; best epoch9 0.760.
- v2 from scratch (no KD): blank plateau, unit CER ~1.0; aborted; diagnosed.
- v3 fine-tune 25.7h: external unit CER 0.695→0.485 (ep7); soft-tone Han CER 0.831 vs 0.906.
- v4 58.5h + tone CTC: ep2 EMA 0.4895, tone acc 0.53, deletions up; stopped.
- v5 86.48h from v4 best + peak-aligned aux CE (no tone CTC): ep1 0.4550, **ep2 0.4201
  (best, step 8778, raw)**, ep3 worse; selected ep2 and exported
  `release/stt-v0/model_stt.bin` 1,813,496 B (fits 2 MiB; sha256 `2f2aeba3…`).

**Final eval (v5 best, soft-tone alpha=0.25):**
- FLEURS validation_units n=308: Han CER 0.7400, MER 0.7448, toneless SER 0.4106, toned
  0.6600, tone acc 0.5964, length ratio 0.968.
- FLEURS test_units n=667: Han CER 0.7425, MER 0.7485, toneless SER 0.3899, tone acc 0.6018.
- CV test300 n=296: Han CER **0.5995**, MER 0.5993, toneless SER **0.3023**, tone acc 0.7027.
- Hard decoder first 100 FLEURS val: Han CER 0.7917 (soft 0.74 improves).
- English code-switch **not solved**: FLEURS CS smoke (18/48 Latin rows) English recall 0.0;
  pure FLEURS en validation WER 1.0 / recall 0.0 (mangled graphemes). Teacher reference:
  FLEURS 200 Han CER 0.0429/MER 0.0448; CV 100 Han CER 0.0558; CS 48 Han CER 0.0706/EN recall 0.307.
- Int8 model bin val30: Han CER 0.7427 / toneless SER 0.3831.

**Decoder/runtime:**
- Python `decode_logits_soft` / `decode_tokens_soft` + `stt_eval_v2.py` (MER/EN WER/ins/del/sub).
- C `stt_decode.c/.h`: tone probabilities in tokens, soft-tone candidate beam
  (`STT_TONE_WEIGHT 0.25`), tone-CTC finalize; `stt.c` calls `stt_ctc_finalize`.
- C vs Python parity on final model + FLEURS val clip: **pass** (mel max 5.519e-5, logits
  cos 1.0, tokens/text identical; v4 tone-CTC parity also pass).
- IDF v5.5.3 compile-only check (temp gitignored stubs) after decoder changes: exit 0,
  app 0xe1160 = 922,976 B; stubs removed. NOT v6.1/hardware.

**Verified commands (after last edits):**
- `python scripts/stt_selftest.py` → `stt_selftest_ok` (11/11).
- `python scripts/stt_decode.py` → `stt_decode_selftest_ok`.
- `python scripts/stt_host_parity.py ... --model-bin release/stt-v0/model_stt.bin` → pass.
- `python scripts/stt_eval_v2.py ...` (val/test/CS/CV/model-bin/FLEURS-en) → numbers above.
- `python scripts/teacher_eval.py ...` → reference numbers above.
- IDF v5.5.3 `idf.py -B build_check build` with temp stubs → exit 0, app 0xe1160.
- `python scripts/stt_eval.py` quant parity real manifest didn't emit parity (manifest mode
  has no quant_parity key); int8 consistency verified via model-bin eval + C parity.

**Commits (local, not pushed):** `0d79f85a78` (code/docs/evidence/release manifest),
`4997b6ea8f` (model_stt.bin), plus docs follow-up. `main` fast-forwarded to include.

**Status:** M0 gate still **FAIL/BLOCKED** (gold set 0/300, licence ledger, device
heap/kernel); model is experimental and **not good enough for daily HK mixed-language yet**
(target ~20-30% CER; currently CV Han CER 60%, FLEURS 74%, English CS fails). Next high-ROI:
onset+toned-final single CTC head / dilation+lookahead + pitch features, real HK casual CS
recordings (200-300 utterances), English supervision/MCE licence, Qwen1.7B labels, IDF v6.1
device test.

## 2026-12-31 COM6 hardware smoke + R1/R2/R3 refinements (self-use)

- User approved all remaining gates for self-use; asked 2-3 more model refinements and
  local/hardware run with no sound produce; COM6 is the connected E12 board.
- Hardware: ESP32-S3 rev v0.2 8MB PSRAM/16MB flash; backed up full 16MiB flash
  (`D:/stt-data/board/board-com6-backup-2026-12-31.bin` sha256 60b1a13f...). Board had
  Stage 2 IDF v6.1 app; flashed Stage 3 IDF v5.5.3 test app with temporary TTS stub
  (no sound), Stage 3 partition table, STT model+LM; preserved model/dict/meta.
- Hardware bugs fixed: CFG_LOG_STACK 2048->6144; dict/stt SHA to mbedtls streaming;
  stt_partition mapped size -> hdr->total_size; CFG_STT_STACK 6144->24576.
- Verified COM6: STT model/LM sha256_ok=1, `stt init ok` stack=24576, status available=1;
  micprobe ws=4 sck=5 sd=6 rms=257 peak=3590 read_fail=0; sttprobe psram 2M+512K ok,
  sram64K fail/sram16K ok; listen speech_start/VAD/encode/mic off (tokens=0 ambient;
  RTF 3.53 scalar); `version` fw=stage3-stt stt_available=1; `g2p 你好` -> nei5 hou2;
  `stop` works. TTS sound not produced (stub).
- Refinements: R1 fixed English repeat bug, 22.95h subset, dev120 CER 0.4507; R2
  English-heavy 8x dev CER 0.553 / no EN gain (rejected); **R3 clean low-LR polish
  dev120 0.4167 (selected)**. R3 final: FLEURS val308 Han CER 0.7220 / toneless 0.3914 /
  tone 0.6428; test667 Han 0.7162 / toneless 0.3696; CV300 Han 0.5792 / toneless 0.2713 /
  tone 0.7250; CS test48 Han 0.7865 / EN recall 0.0; pure EN WER 1.0. Int8 model
  1,813,496 B; C/Python parity pass. R3 model flashed to COM6 -> STT init/listen smoke pass.
- Verified commands after last edits: `python scripts/stt_selftest.py` ->
  `stt_selftest_ok`; `stt_decode.py` -> `stt_decode_selftest_ok`; R3 C/Python parity
  -> tokens/text match; IDF v5.5.3 build -> exit 0 app 0xe11b0; COM6 boot/status/g2p/
  micprobe/sttprobe/listen -> logged in evidence.
- Evidence: `docs/evidence/stage3-m5-com6-hardware-2026-12-31.txt`,
  `docs/evidence/stage3-real-data-refinements-2026-12-31.json`,
  `docs/evidence/stage3-m4-c-host-parity-r3-2026-12-31.json`.
- Scope: self-use gates closed (T9 smoke done, T10 live cloud deferred, T8/T12 done);
  production caveats: gold set 0/300, real vendor kernel benchmark, RTF 3.53, English CS
  unsolved, IDF v6.1 app not used (app v5.5.3 / bootloader v6.1), WiFi AP not browser-tested.
- Commits: hardware fixes 5e36db3b3c; R3 model/docs pending local commit.


## 2026-12-31 — COM6 speed, AP webpage, English limit
Verified:
- `python scripts/stt_host_parity.py` on R3 model with batch-4/int8 PIE path -> pass (cosine 0.99999, tokens/text match, flush included).
- IDF v5.5.3 build with temporary vendor stubs -> exit 0; flashed COM6 app only; STT/model partitions preserved.
- Hardware API: POST /api/listen -> GET /api/stt -> rtf=0.7978 (was 3.53), compute_us=1152840, enc_frames=36, duration_ms=1445, tokens=0 ambient, error="".
- PC connected to board AP `cantonese-e12-s3` / `example-ap-password`, got 192.168.4.2; GET http://192.168.4.1/ and /api/stt work; headless screenshot verified STT section on same TTS page.
- `git status` clean after commit (pending).
Decision / Rejected / Why:
- English-only R5 fine-tune (val char CER ~0.55) rejected: destroys Cantonese (Han CER 1.00 / toneless SER 0.999). Checkpoint merge failed to preserve both. 25fps char CTC + 2MiB partition is the limiting constraint; TinyASR 30-38MiB INT4 does not fit device partition. Manual: user needs to speak into INMP441 on the live page; ambient hardware run cannot verify recognition text.
- AP fallback originally lacked WIFI_AP_DEF netif/DHCP server (clients got 169.254.x, page unreachable); fixed.

## 2026-12-31 — Listen early-idle debug, dynamic reload, PCM/VAD hardware proof
- Reproduced: click Listen -> `speech_start db=-11.8 preroll=480` at +26ms -> result
  `dur_ms=965 rtf=0.802 tokens=0 conf=0.000 final_ms=0`; I2S startup transient triggered
  energy VAD and 600ms silence ended before user spoke.
- Fixed: `CFG_STT_WARMUP_MS 600` discards startup frames and calibrates VAD noise floor from
  median (`noise_db=-32.0 min=-42.9 max=-25.7`); listen timeout 6000->12000ms after warmup;
  `audio_in_stop` guard. Hardware POST /api/listen stays `listening` at 4.5s.
- Dynamic model: already loaded from `stt` flash partition -> PSRAM at boot (not compiled in;
  `model_blob=1813496 model_src=psram sha256_ok=1`). Added `stt_reload_model` + POST
  `/api/stt/reload` + page button「重新載入模型」; hardware reload returns `{"ok":true,"reloaded":true}`
  and logs `model reload ok bytes=1813496`.
- Hardware decode without sound: added POST `/api/stt/pcm` (raw s16le 16k mono) feeding the
  VAD path; real FLEURS clip 3s -> `dur_ms=2680 tokens=8 rtf=0.811 text="詞布個開頭線青球"`;
  full 8s direct path `tokens=27 conf=0.7304 rtf=0.8108`. Proves pipeline works; accuracy
  remains experimental R3 (Han CER ~0.72 FLEURS / 0.58 CV300; English CS fails).
- Build IDF v5.5.3 + temporary vendor stub: exit 0, app `0xe4200`, routes=12; flashed app
  only at 0x20000; evidence `docs/evidence/stage3-debug-listen-vad-pcm-reload-2026-12-31.md`.
- Todo debug plan: 5/5; working tree clean after commit.

## 2026-12-31 — Mac IDF v6.1 full app restore (real TTS vendor + STT)

**Objective:** After reading `docs/stage3-handover-2026-12-31.md`, restore speaker
sound on the Stage 3 STT board using real `firmware/vendor/sanotts` + IDF v6.1 and
fix failed-synthesis busy cleanup, preserving model/dict/stt partitions.

**Actions:**
- Build fixes for IDF v6.1: `dict.c`/`stt_partition.c` SHA-256 moved from
  mbedtls legacy (removed in mbedtls 4) to PSA `psa_hash_compute`; `dialogue.c`
  `strncpy` → `snprintf` to satisfy GCC 15 `-Werror=stringop-truncation`.
- TTS failure cleanup: `audio_out.c/.h` add `s_failed` / `audio_out_request_failed()`;
  `control_tick()` clears active request as error on fail/aborted idle.
- Memory fix: first IDF v6.1 flash boot failed `arena too small largest=98304`;
  moved `s_ctc` (stt.c), `s_sent`/`s_last_reply` (dialogue.c) to PSRAM heap; static
  DRAM now 121,395 B vs Stage 2 119,681 B (+1,714 B).
- Preflight: verified board partition table identical to build (sha
  `f67d3654…`), dict/stt/stt_lm partitions matched release blobs; backed up pre-change
  app0 to `~/data/cantonese-stt/board/pre-tts-app0-2026-12-31.bin` (sha `70f1607b…`).
- Flashed app-only at `0x20000` (`Wrote 998800 bytes`, hash verified), captured boot
  log, ran serial `version/status/g2p/say/stt/mem`, HTTP `/api/stt/pcm` + reload.
- Wed rewired board; replayed `say 多謝咁多位` / `say 你好` and Wed confirmed audible.

**Verified (after last edit):**
- IDF v6.1 + real vendor build exit 0; app `0xf3d90` 998,800 B (81% free of 5 MiB).
- Boot: `idf=v6.1`, model `sha256_ok=1`, dict `sha256_ok=1`, `meta match=1`,
  `arena_pool bytes=88000 internal=1`, STT model/LM `sha256_ok=1`,
  `boot complete heap_free=16472`, idle `heap_free=13872`.
- G2P: `好你` no — `g2p 你好` → `nei5 hou2` 10 tokens unknown=0.
- TTS: `多謝咁多位` 22 tokens frames=142 samples=36096 if synth_us=1225258 first_pcm_ms=196.4
  `simd=35310528 scalar=0`; `你好` 10 tokens frames=73 samples=18432 synth_us=390775
  first_pcm_ms=103.4 `simd=15877920 scalar=0`; both `underruns=0`; replay id=3/4 same.
- STT: `POST /api/stt/pcm` 3 s CV clip → `samples=48000`, decode `tokens=8 rtf=0.8066
  conf=0.8271 text="過都好好奇件解你"`, `mic_overruns=0`; reload `{"ok":true,"reloaded":true}`.
- Evidence: `docs/evidence/stage3-v61-tts-restore-{boot,serial}-2026-12-31.log`,
  `stage3-v61-tts-restore-stt-{final,pcm,reload}-2026-12-31.json`;
  report `docs/stage3-v61-tts-restore-report.md`.
- Todo: hardware/verify done; report + local commit this session.

**Decisions / lessons:**
- Keep `CFG_ARENA_RESERVE 16000` and arena cap 88,000; reclaim static DRAM to PSRAM
  instead of shrinking reserve.
- `firmware/sdkconfig` is generated/gitignored and wins over `sdkconfig.defaults`.
- STT RTF 0.8066 is marginally above M5 <0.8; record honestly, not M5 PASS; model
  accuracy/English CS unchanged.

**Status:** TTS sound restored (Wed confirmed audible), STT intact; open: live Listen
user speech, M5 RTF marginal miss, M0 production gates/live cloud. Local commit
pending (no push).
