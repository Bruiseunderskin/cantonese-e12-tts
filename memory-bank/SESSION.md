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
