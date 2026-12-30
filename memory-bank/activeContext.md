# Active Context

## Workspace

- Repo: `D:/Github/cantonese-e12-tts` on Windows desktop (current session);
  branch `main`, HEAD `fc87fb6` (fast-forward merge of `origin/stage3-stt-handoff`).
  Earlier Stage 1/2 work was done on Wed's Mac (`/Users/wed/...`); those hardware facts
  remain historical until re-measured.
- Implemented on `stage3-stt-handoff` (commits `5bdea28878`, `732e991b91`, `c4a54c697d` +
  docs follow-up); `main` fast-forwarded to include them. Not pushed; no push without
  Wed's confirmation. Reviewer findings fixed and recorded in verification.md.
- Note: `memory-bank/SESSION-INDEX.md` does not exist; `SESSION.md` is append-only.

## Current stage

- **Stage 3 STT: M0 gate FAIL / BLOCKED (not flipped).** Implementation + host/compile
  evidence completed this session; no real training, no hardware run, no M0–M6 gate pass.
- **Stage 1 / Stage 2 TTS**: previously COMPLETE/PASS on ESP32-S3 (reports:
  `docs/esp32-s3-friend-test-report.md`, `docs/stage2-m0-report.md`,
  `docs/stage2-speed-followup-report.md`, `docs/stage2-m1-m5-report.md`).
  TTS behavior was not re-verified on hardware this session.

### Stage 3 implementation now in tree (host-tested / compile-checked only)

- ADRs: `docs/stt-plan/adr/0008-english-code-switch.md` (main CTC = blank + 644 toneless
  syllables + 38 English graphemes; aux onset/final/tone), `0009-reverse-lexicon-lm.md`
  (deterministic reverse lexicon + bigram LM from dict_v1.bin + built-in commands),
  `0010-runtime-partition-arena-accepted.md` (stt 2 MiB @0xC70000 + stt_lm 1 MiB @0xE70000
  + spare 0x90000 @0xF70000; dual OTA preserved; PSRAM buffers; half-duplex Core1).
- Frozen vocab: `release/stt-labels-v1/vocab.json` + `firmware/main/stt/stt_vocab_v1.h`
  (683/21/55/7 classes; sha256 `9e8d143f…`; hash excludes date so it is stable).
- Reverse lexicon/LM: `release/stt-lm-v0/stt_lm.bin` 492,036 B, 1,891 syllables / 7,919
  chars / 7,000 phrases / 8,329 bigrams (`manifest.json`).
- Python stack: `scripts/stt_vocab.py`, `stt_features.py`, `stt_model.py`,
  `stt_decode.py`, `build_stt_reverse_lexicon.py`, `stt_train.py`, `stt_export.py`,
  `stt_eval.py`, `stt_selftest.py`, `stt_host_selftest.c`, `build_stt_partition.py`.
- Model: 1,775,360 params (d=256, 5 causal conv blocks, k=5, expansion 2; heads
  683/21/55/7). Synthetic-smoke int8 export: 1,813,496 B (1,771,264 weights + 25,592
  scales + 16,384 LN + 256 header), 2 MiB margin 283,656 B. No trained weights committed.
- Firmware: `firmware/main/stt_format.h`, `stt_partition.{c,h}`, `stt/{stt_features,
  stt_model,stt_decode,stt}.{c,h}` + generated `stt_vocab_v1.h`, `audio_in/audio_in.{c,h}`,
  `vad/vad.{c,h}`, `dialogue/dialogue.{c,h}`, `secrets_stt.example.h`; integration edits in
  `app_main.c`, `control.{h,c}`, `web.c`, `web_assets.h`, `config.h`, `CMakeLists.txt`,
  `partitions.csv`, `sdkconfig.defaults`, `.gitignore`.
- Serial: `listen [stop]`, `stt [status]`, `chat <text>`, `stop` cancels STT/dialogue,
  `version` shows stt availability/vocab/llm config. HTTP: `/api/stt` (GET),
  `/api/listen` (POST), `/api/dialogue` (POST text-only), `/api/stop` cancels all.
  Website adds Listen/停收音/Partial/Text/Dialogue panel.
- Evidence:
  - `docs/stage3-implementation-report.md` (summary + blockers + exact unblock steps)
  - `memory-bank/plans/2026-12-30-stage3-stt/{discovery,spec,tickets,verification}.md`
  - `docs/evidence/stage3-m3-host-selftest.json` — PASS 10/10 bool checks
  - `docs/evidence/stage3-m1-synthetic-smoke-2026-12-30.json` — CUDA RTX 4060, 160 steps,
    loss 10.99→0.0092, 5.82 s (synthetic prototype fixture, NOT speech)
  - `docs/evidence/stage3-m4-int8-export-2026-12-30.json` — 1,813,496 B
  - `docs/evidence/stage3-m3-synthetic-eval-2026-12-30.json` — unit CER 0.0 (fixture),
    quant parity main cos min 0.999998
  - `docs/evidence/stage3-m4-c-host-parity-2026-12-30.json` — C vs Python: mel max
    9.63e-5, logits cos≈1.0, tokens 17/17, text match, `nei5 hou2`→`你好`, `停`→stop
  - `docs/evidence/stage3-m5-idf55-compile-check-2026-12-30.txt` — IDF v5.5.3 + gitignored
    vendor compile stubs; exit 0; app 0xe0ce0 B after reviewer fixes + dialogue_parse refactor;
    compile-only caveat (NOT v6.1/hardware)
  - `docs/evidence/stage3-m6-dialogue-parse-selftest-2026-12-30.json` — 12 checks pass
  - `docs/evidence/stage3-m5-vad-selftest-2026-12-30.json` — 600 ms / 12 s / 0 false starts
  - `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` — exact 16 MiB updated
    for stt/stt_lm/spare.

### Open blockers / next actions

1. M0 gate: gold set 0/300 (record 200 daily + 50 command + 50 code-switch, consent);
   internal heap real-device re-measure with PSRAM STT buffers; kernel/encoder block
   benchmark + RTF on device; licence ledger rows (CV teacher output/WeNet/MDCC etc.).
2. Real data: CV `yue` 28.0 extract + `train10h-v1.jyutping.jsonl` are NOT on this
   desktop; transfer privately outside git, ensure ffmpeg/soundfile available for MP3,
   then run `scripts/stt_train.py --manifest ... --clips ... --device cuda` and M1/M2/M3
   (M0 must PASS first per gate rule). No real training ran here.
3. Mac hardware with IDF v6.1 + real `firmware/vendor/sanotts`: build app + flash
   `stt`/`stt_lm` images from `scripts/build_stt_partition.py` (needs real trained
   `release/stt-v0/model_stt.bin` via `scripts/stt_export.py`); capture boot log, TTS
   regression (`/api/say 你好`, dict sha, G2P parity), then `listen`/VAD/mic/half-duplex,
   measure RTF/latency/heap/PSRAM. Compile stubs here are NOT valid for device.
4. M6 live: create gitignored `firmware/main/secrets_stt.h` from example with provider
   URL/key; test `chat <text>` and `/api/dialogue`; confirm privacy boundary (text only).
5. Pending docs/process: fresh-context reviewer findings into verification.md; commit
   locally (no push); update SESSION entry with commit SHA.

## Local environment (this Windows desktop, 2026-12-30)

- Python 3.13.3 (`D:\Python\python313\python.exe`), numpy 2.3.3, torch 2.7.1+cu118,
  CUDA true, RTX 4060 (8 GiB). `torchaudio` installed but no working audio backend;
  `ffmpeg`/`soundfile` absent (WAV fallback only in `stt_train.py`).
- ESP-IDF v5.5.3 at `C:\Espressif\frameworks\esp-idf-v5.5.3` (v6.1 NOT installed);
  enabled via PowerShell `& 'C:\Espressif\frameworks\esp-idf-v5.5.3\export.ps1'; idf.py ...`.
- Host C compiler: MSYS2 gcc 15.2.0 at `C:\msys64\ucrt64\bin\gcc.exe`; run with
  `env "PATH=C:\msys64\ucrt64\bin;C:\Windows\System32;C:\Windows" "C:/msys64/ucrt64/bin/gcc.exe" ...`.
- No serial board: only `COM1`; no `/dev/cu.usbmodem*` equivalent.
- Gitignored local files created ONLY for compile/cross-check (do not commit):
  `firmware/vendor/sanotts/*` compile stubs, `firmware/main/secrets_wifi.h` placeholder,
  `firmware/build_check/`. Real vendor/secrets/build belong on the Mac.
- Skills/pipeline: `RULES.md`/playbooks fetched from `wedsamuel1230/skills` main into
  temp (installed kit has `AGENTS.md`/`PIPELINE.md` in repo); `SESSION-INDEX.md` absent.

## Recovery

1. Read this file, latest `memory-bank/SESSION.md` entry,
   `docs/stage3-implementation-report.md`, `memory-bank/plans/2026-12-30-stage3-stt/verification.md`.
2. Run `python scripts/stt_selftest.py` (fast host checks; writes selftest evidence).
3. Do not claim M0–M6 PASS while blockers above remain; record new measured evidence
   under `docs/evidence/` and update the report/verification table.
