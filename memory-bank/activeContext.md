# Active Context

## Workspace

- Repo: `/Users/wed/Documents/project/GitHub/cantonese-e12-tts` (git, branch `main`,
  base commit `dce4bd4`).
- Note: this repo did not contain `AGENTS.md`, `PIPELINE.md` or `memory-bank/` when
  this session started; the pipeline workflow was referenced from the user prompt and
  this memory-bank was created for Stage 1 continuity.
- Stage 2 architecture docs (attached by user, not yet copied into repo):
  `~/Downloads/cantonese-tts-s3-docs.zip` → `cantonese-tts-s3/GLOSSARY.md` and
  `docs/adr/0001..0005` (Accepted ADRs; do not silently change).

## Current stage

- **Stage 1 (ESPHome friend test): COMPLETE — PASS.**
- **Stage 2 M0: COMPLETE — PASS** (official ESP-IDF v6.1, tag `v6.1` commit
  `fff9895c82d744c7237be8847347bdd1b07c6643`, GCC 15.2.0, Python 3.14.4).
  - `docs/stage2-m0-report.md`; raw logs `docs/evidence/stage2-m0-*.log`,
    `stage2-m0-env-2026-12-30.txt`.
  - Gate PASS: `corr=0.985955 rms_ratio=1.013893`; arena_peak 84,208 B;
    `macs_scalar=0`; M0 golden compute median RTF 0.3339 (included reference compare).
  - Persistent internal arena pool 86,416 B fixed WiFi heap fragmentation that caused
    scalar fallback; model loaded from `model` data partition @0xA20000 (25 ms, hashes OK).
- **Stage 1 speed follow-up: COMPLETE** (2026-12-30) — `docs/stage2-speed-followup-report.md`.
  Real hardware, 4 sentences (incl. full paragraph s4 85 Han chars / 348 tokens), 10 runs
  each, modes 1–5 + PROF:
  - Pure compute median RTF 0.2876–0.2949 (Core1 WiFi+API on); first PCM 174–256 ms.
  - PROF: decoder 76.5–77.0% (`head int8+spec` ~22.8%, `ifft` ~18.7%), acoustic 21–22%,
    duration 1.4–1.5%.
  - WiFi/API adds ~1.8–2.7% compute, +4.7–5.3 ms first PCM; Core1 pinning keeps API loss
    3.4% vs Core0 87.7%.
  - Clause streaming s4 first I2S 185 ms vs whole 258 ms; playback finish 22.53 s vs
    23.13 s; 0 underruns. Volume 0.30 for I2S runs; drain wait 60 ms.
  - 2 MB model projection: linear ~1.60–1.64 RTF (2 MiB ~1.68–1.72); fixed iFFT/OLA
    ~1.22–1.25 → >1.0 fail; recommend don't enlarge to 2 MB yet.
  - PyroArts lookup: no public PyroArts TTS/ESP32 repo/product found; existing
    Cantonese TTS projects are PC/server-class.
- **Stage 2 M1–M5: COMPLETE — PASS (2026-12-30)** — `docs/stage2-m1-m5-report.md`.
  - M1: full app replaces speed-only build; boot heap_free 234,128/largest 172,032,
    dict 245,180 B SHA-OK, arena pool **88,000 B** (capped; runtime peak 84,208),
    PCM ring 10,240 samples (20,480 B), serial driver 1, WiFi STA 192.168.128.120.
  - M2: on-device G2P 8,000 chars + **7,000 phrase exceptions** (all true exceptions;
    expanded from 5,000 per Wed) = 245,180 B, 1,891 syllables, sha256 `9e54371d…`;
    oracle parity MATCH on 5 cases (incl 85-Han/348 tokens/unknown=8 ASCII skipped).
    ADR 0001 amended. Host oracle `scripts/g2p_reference.py`; generator
    `scripts/build_g2p_dict.py`; `requirements-g2p.txt`.
  - M3: serial commands (say/g2p/ids/stop/volume/status/mem/bench/wifi/log/model/
    version/reset); HTTP API `/`, `/api/status`, `/api/say` (409 busy), `/api/g2p`,
    `/api/bench`, `/api/stop`, `/api/volume`; invalid UTF-8/oversize 400; cross-origin
    403; mobile website (5,653 B, no external assets/browser tokenisation) verified
    390×844 Chromium; secrets scan 0 hits.
  - M4: 85-Han long clause stream 6 clauses/358 tokens first PCM 218 ms/audio 22.453 s/
    playback 22.693 s/underruns 0; short 3.104 s/underruns 0; stop mid-play cancel clean;
    malformed serial UTF-8 rejected; WiFi off → API down/serial+G2P work → reboot STA
    recovers; meta erase → `meta write=ok` → `meta match=1`; `CONFIG_ESP_TASK_WDT_TIMEOUT_S=30`;
    OTA rollback enabled (`app0 state=2`). Limits: AP fallback/OTA rollback not
    hardware-exercised; model/dict manual separate flashes (no data A/B); fade not
    acoustically measured; web is LAN-only/no auth.
  - M5: final bench 5 sentences ×5 runs (null sink, on-device G2P, WiFi/website up):
    RTF median s1 0.2744, s2 0.2889, s3 0.2885, s4 0.2862, s5 0.2869; G2P 0.34–6.0 ms;
    first_pcm 102–254 ms; 25/25 `scalar=0`; arena_peak 84,208; bench heap_free 11,844/
    min 11,268; PSRAM 8,300,240; raw log has 25 runs + 5 summaries.
  - Key fixes found on hardware: I2S task stack 2,560→3,584 (240-sample blocks);
    g2p decode scratch moved stack→PSRAM (HTTP 4KB stack crash on long API `say`);
    HTTP stack 4,096→5,120; arena cap 88,000 (was 98,704 starving bench 8KB stack).
- Follow-up fix (2026-12-30): dinner sentence 12 clauses > old max 8 → 400; raised
  `CFG_MAX_CLAUSES` to 24; dict selection fixed to HK/TW `s2hk`/`s2tw` and forces
  `為吃説嚐`; final dict 245,180 B / sha `9e54371d`; `「」『』` ignored. M1–M5 commit
  `0780632` was already pushed; follow-up fix to commit/push after verification.
- Git: prior pushes `cf1df7b`, `8c051a4`, `08a0609`; M1–M5 changes uncommitted at
  session end; push next.

## Stage 1 deliverables

- `docs/esp32-s3-friend-test-report.md` — friend-test report (measurements,
  pass/fail, caveats, reproduction steps).
- `docs/evidence/serial-boot-gate-2026-12-30.log`
- `docs/evidence/api-session-2026-12-30.log`
- `docs/evidence/board-probe-2026-12-30.txt`
- `memory-bank/plans/2026-12-30-stage1-friend-test/{audit,test-plan,verification}.md`

## Local changes (uncommitted)

- `scripts/generate_esp32_stage.py` — fixed missing `#endif` in golden header insert.
- `esp32-s3/stage/sanotts_golden.h` — added missing `#endif` (CRLF preserved).
- `esp32-s3/sanotts-cantonese-s3.yaml` — `framework.version: 5.5.4`; I2S XiaoZhi
  wiring (BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7); logger `hardware_uart:
  USB_SERIAL_JTAG`; dropped `baud_rate: 921600` for USB logger.
- Untracked: `docs/evidence/`, `memory-bank/`.
- Gitignored local: `esp32-s3/secrets.yaml` (real Wi-Fi creds from Wed; OTA password
  still placeholder), `esp32-s3/components/sanotts/` (staged upstream GPL component).

## Hardware / bench facts (today only)

- Port `/dev/cu.usbmodem1101` (native USB-Serial/JTAG); ESP32-S3 QFN56 rev v0.2,
  16 MB flash (quad), 8 MB octal PSRAM, 40 MHz crystal, MAC `10:20:ba:6f:12:80`.
- Wiring: XiaoZhi — MAX98357A DIN=GPIO7, BCLK=GPIO15, LRC=GPIO16.
- Device on Wi-Fi (DHCP, last seen 192.168.128.120), API encrypted with
  `secrets.api_key`; mDNS name `cantonese-e12-s3.local`.
- Do not print/log secrets; evidence logs sanitized (SSID/BSSID redacted).

## Toolchain

- Official ESP-IDF **v5.5.4** at `~/esp/esp-idf` (symlink to `~/esp/esp-idf-v5.5.4`).
  Must use a clean env with Python 3.12 first (`/tmp/idfpy/python3` symlink exists):
  ```bash
  env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
    PATH="/tmp/idfpy:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    bash -c 'cd ~/esp/esp-idf && source ./export.sh; ...'
  ```
- ESPHome 2026.12.3 (`~/.local/bin/esphome`, uv tool). Build with
  `IDF_CCACHE_ENABLE=1 ESPHOME_CCACHE_ENABLE=1` (ccache 4.14.4 installed via brew).
- Build artifacts: `esp32-s3/.esphome/build/cantonese-e12-s3/build/`
  (`cantonese-e12-s3.bin`, `firmware.ota.bin`, `firmware.factory.bin`.

## Recovery

1. Read this file, `SESSION.md`, `docs/stage2-m0-report.md`,
   `docs/stage2-speed-followup-report.md`, `docs/STAGE2-ESPIDF-PLAN.md`, and
   `plans/2026-12-30-stage2-espidf/discovery.md` + `research/` audits.
2. Stage 1/M0/speed follow-up and Stage 2 M1–M5 are closed; hardware board is on
   `/dev/cu.usbmodem1101`, flashed with final M1–M5 app + `dict_v1.bin` @0xC20000,
   idle at STA IP 192.168.128.120, volume 30.
3. Use IDF v6.1 (`~/.espressif/v6.1/esp-idf`, env `idf6.1_py3.14_env`, GCC 15.2.0);
   build dir `firmware/build_full`. Keep TTS on Core1, Core0 control; persistent arena
   pool capped 88,000 B; model @0xA20000, dict @0xC20000, meta @0xC60000, partition
   table in `firmware/partitions.csv`.
4. Local setup: `scripts/bootstrap.py --no-vocos --vendor` (may need
   `SSL_CERT_FILE=/etc/ssl/cert.pem`), `scripts/build_model_partition.py`,
   `scripts/build_g2p_dict.py` (`/tmp/g2p-venv` or `requirements-g2p.txt`),
   `scripts/sync_wifi_secrets.py`; `~/.espressif/idf-env.json` v6.1 targets had
   `esp32s3` added locally (backup `.bak-stage2-idf61`).
5. Git: pushes `cf1df7b`, `8c051a4`, `08a0609`, `0780632`, `06b4ba7`; follow-up
   dinner-sentence/dict fix committed/pushed. No secrets committed; vendor/build/secrets gitignored.

## Stage 3 STT (2026-12-30, audit + M0 blocked)

- Read/extracted STT plan zip (`~/Downloads/cantonese-stt-s3-plan-adr.zip`, SHA
  `a204d68d…`) to `docs/stt-plan/`; wrote `docs/stage3-stt-audit.md` and
  `docs/stage3-licence-ledger.md`.
- Audit blockers: English code-switch vs Jyutping-only ADR 0002; existing G2P
  dict is forward-only (no reverse lexicon/LM); CV terms/no local corpus;
  ADR 0005 Proposed; spare 3,735,552 B fits 2 MiB STT without OTA sacrifice;
  no torch/kaggle/ESP-DL in environment.
- M0 partial: `scripts/stt_m0_label_inventory.py` (1,891 syllables, 644 toneless
  bases, 20 onsets, 54 finals, 6 tones), `scripts/stt_metrics.py` self-test,
  `scripts/stt_partition_audit.py` (spare remainder 1,638,400 B).
- M0 heap probe (firmware `sttprobe`): PSRAM 2,000,000 B + 524,288 B alloc ok;
  internal 65,536 B and 16,384 B alloc fail; largest internal block 12,288 B.
  M0 gate FAIL; M1–M6 blocked, no downloads/installs/accounts used.
- Board still runs TTS firmware + diagnostic command; short `/api/say` regression
  passed (HTTP 200, idle, underruns 0, heap_free 20,012 B).
- M0 kernel proxy (not an STT block): existing `snt_matvec_s8` 32x256 internal
  PIE 958.0M MACs/s vs PSRAM scalar fallback 29.6M MACs/s (32.4x); partial only.
  Linear-only 2M x 25 fps estimate: PIE upper-bound RTF ~0.052, scalar ~1.69;
  excludes attention/nonlinear/staging, not a gate.
- Artifacts: `docs/stage3-m0-report.md`, `docs/stage3-m0-m6-status.md`,
  `release/stt-labels-v0/inventory.json`, `docs/evidence/stage3-m0-*`;
  `AGENTS.md` + `PIPELINE.md` initialized.

- CV `yue` 28.0 downloaded via Wed's MDC API key (6,440,284,705 B tarball in
  `~/Downloads`; SHA-256 `7afbdbb4…` matches API checksum; extracted to
  `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue`, outside repo). Audit:
  validated 184,838 clips / 196.657 h (README 203.39 h), 1,089 speakers;
  official train 7,411 clips / 8.266 h (<10 h), dev 6.177 h, test 6.625 h, all
  speaker/sentence/path overlaps 0. Non-leaky pool 58,582 clips / 60.168 h /
  107 speakers; deterministic 10 h manifest `~/data/cantonese-stt/manifests/train10h-v1.tsv`
  (9,566 clips / 10.0004 h / 107 speakers / 5,079 sentences; overlap 0; SHA
  `8f7c8275…`). CV only 211 Latin-token rows; code-switch needs MCE/CUMIX.
  M1 training still blocked: no torch/torchaudio or approved runtime; M0 gate
  still FAIL (gold set, heap, kernel block, teacher licences).
  Label audit on 10 h manifest: ToJyutping missing Han=0, 1,307 syllables;
  existing 8k dict unknown 645/9,566 rows; dict-vs-ToJyutping mismatch
  294/8,921 rows (3.30%); 16 CV syllables outside device inventory.
  On-device G2P eval over 10 h manifest: 9,566/9,566 requests ok, 0 errors,
  645 unknown rows, 396,513 device tokens, HTTP latency median 35.78 ms /
  p95 126.09 ms (wall-clock). Evidence: stage3-m0-device-g2p-cv10h-2026-12-30.json.
  Kaggle `wedsamuel1230/stt-test` v6 CPU char-CTC preflight on public MCE mirror:
  10.0005 h / 3,983 clips; 1,976,658 params; 400 steps; 523.34 s; loss 11.0094 →
  5.0648; val loss 4.9265; val CER 1.0. Preflight only; M0 still FAIL; CV pending;
  checkpoint local `~/data/cantonese-stt/preflight/m1_preflight.pt`.
- Factorization label audit: 94,072 tokens / 1,307 syllables, 0 bad tokens; 20/20
  onsets, 53/54 finals (`eu` absent), 6/6 tones (`stage3-m0-cv-factorization-2026-12-30.json`).
- Local Mac preflight prep: `scripts/stt_local_cv_preflight.py --check-only` passed
  (9,566 rows / 10.0004 h / 1,307 syllables / 0 missing); `~/.venvs/stt` is empty,
  dry-run `torch numpy` resolved 11 packages / 7 downloads; no torch install.
  Desktop RTX 4060 runbook: `docs/stage3-stt-desktop-4060-handoff.md`.
- Branch `stage3-stt-handoff` (based on local main `2f28d27`) pushed to
  `origin/stage3-stt-handoff`; includes handoff corrections; `main` not pushed.
  M0 gate still FAIL; M1-M6 not complete.

*Last Updated: 2026-12-30 (Stage 3 audit + M0 blocked; Stage 2 TTS still PASS)*
