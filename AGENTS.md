# AGENTS.md — Cantonese E12 TTS / ESP32-S3 STT

Project-specific guide. Global rules live in `~/.omp/agent/AGENTS.md`.

## Start here

1. Read `memory-bank/activeContext.md`, `memory-bank/SESSION.md`, and `PIPELINE.md`.
2. Find the earliest unfinished milestone in `PIPELINE.md` or the active plan; do not repeat completed work.
3. Read the relevant skill before editing (`skill://<name>`).

## Current state

- **TTS Stage 2 M1–M5: COMPLETE/PASS** on ESP32-S3 N16R8 under official ESP-IDF **v6.1**.
  Last commit `06b4ba7`; final dict `release/g2p-dict-v1/dict_v1.bin` (245,180 B, 8,000 chars,
  7,000 phrase exceptions, sha256 `9e54371d…`).
- **STT Stage 3: planning/audit in progress** (`cantonese-stt-s3-plan-adr.zip`, ADR 0001–0007).
  M0–M6 are gated by `PIPELINE.md`; do not claim a gate without raw evidence.

## Hard constraints

- Reply to Wed in Traditional Chinese/Cantonese; technical literals stay verbatim.
- No downloads, accounts, installs, purchases, or publishing without explicit approval.
- No secrets in logs, API, git, or reports. `firmware/main/secrets_wifi.h` and
  `esp32-s3/secrets.yaml` are gitignored; never print values.
- Separate **measured / author-reported / estimated / unknown**; never invent numbers.
- Gate fail stops that path and reports the evidence; partial work must name the exact unblock step.
- Raw audio stays on device by default; cloud dialogue receives text only.
- Preserve TTS/G2P when adding STT: Core0 control/G2P/API, Core1 TTS/I2S, model @`0xA20000`,
  dict @`0xC20000`, meta @`0xC60000`, arena pool capped at 88,000 B, default volume 30.
- STT: ESP32-S3 only (no LAN/phone/cloud ASR/other chip), half-duplex with no barge-in stop
  keyword, ~2M factorized Jyutping CTC int8 ~2 MB, INMP441/XiaoZhi mic pins (reserved
  `CFG_MIC_WS=4`, `CFG_MIC_SCK=5`, `CFG_MIC_SD=6`; verify wiring before integration),
  acceptable CER 20–30%, English code-switch recognised, one OTA slot may be sacrificed.
- Common Voice/teacher/data licences are binding: never bypass account, age, or no-rehost terms.

## Layout

- `firmware/` — ESP-IDF app; `firmware/main/` modules; `firmware/partitions.csv`.
- `release/` — checked-in model/dict artifacts; `docs/` — plans/reports; `docs/evidence/` — raw logs.
- `memory-bank/` — continuity (`activeContext.md`, `SESSION.md`, plan audits).
- `scripts/` — deterministic build/analysis/capture tools; `distillation/` — host runtime/data.

## Build and verify

```bash
# Build + flash (IDF v6.1, env per memory-bank/activeContext.md)
env -i HOME="$HOME" USER="$USER" TERM="$TERM" \
  PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
  IDF_TOOLS_PATH="$HOME/.espressif" \
  IDF_PYTHON_ENV_PATH="$HOME/.espressif/python_env/idf6.1_py3.14_env" \
  bash -lc 'cd ~/.espressif/v6.1/esp-idf && source ./export.sh >/dev/null 2>&1; \
    cd /Users/wed/Documents/project/GitHub/cantonese-e12-tts/firmware && idf.py -B build_full build'

# Dict regeneration + host oracle
/tmp/g2p-venv/bin/python scripts/build_g2p_dict.py
/tmp/g2p-venv/bin/python scripts/g2p_reference.py --json "<text>"
```

- Hardware port `/dev/cu.usbmodem1101`; TTS I2S MAX98357A BCLK=15, LRC=16, DIN=7.
- Run the narrowest check after the last edit; name commands and results in the reply.
- Commit only intended files with `commit.draft()` / `d.commit()`; push only when asked.
