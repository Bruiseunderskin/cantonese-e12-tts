# Stage 3 STT / COM6 Handover — 2026-12-31

> **Current handoff:** `docs/stage3-mac-handoff-2026-12-31.md` (Mac, IDF v6.1, latest runtime
> fixes and next steps). The snapshot below is the earlier Windows-built test-app state.
>
> **Update 2026-12-31 (Mac):** the board now runs the full IDF v6.1 TTS+STT app with
> real `firmware/vendor/sanotts` (speaker path restored, app-only flash at `0x20000`);
> `stt`/`stt_lm`/`dict`/`model` partitions unchanged. See
> `docs/stage3-v61-tts-restore-report.md` and `docs/stage3-open-fixes.md` for the
> current state; the snapshot below is the earlier Windows-built test-app state.

Read this first when resuming. Detailed open issues live in
`docs/stage3-open-fixes.md`; prior desktop handoff is
`docs/stage3-stt-desktop-4060-handoff.md` (historical, M0 audit context).

## Snapshot

- Remote branch only: `stage3-stt-handoff` (pushed; `main` was not pushed).
- Base of this work: `bed1482` + docs commits (`268ec55` open-fixes, this handover
  commit). Check exact head with `git log --oneline -5`.
- Repo: `D:/Github/cantonese-e12-tts` on Windows desktop (RTX 4060 8 GiB).
- Board: COM6, ESP32-S3 rev v0.2, 16 MB flash, 8 MB PSRAM, MAC
  `10:20:ba:6f:12:80`.
- Board currently runs **Stage 3 test app** (IDF v5.5.3 + temporary TTS vendor stub)
  flashed at `0x20000`; model/LM partitions are intact. **TTS speaker is silent**
  because the stub returns `-1`; pressing Speak can leave `state=synth busy=true`
  until `/api/stop`. This is a test build, not a TTS-capable build.

## Current capability (measured)

| Item | Result |
|---|---|
| STT model | R3 int8 `release/stt-v0/model_stt.bin` (1,813,496 B) on `stt` partition @ `0xC70000`; LM `release/stt-lm-v0/stt_lm.bin` @ `0xE70000` |
| Model loading | Boot maps flash partition, SHA-256 validates, copies 1.8 MB blob to PSRAM (`model_src=psram`); not compiled into app |
| Dynamic reload | `POST /api/stt/reload` + webpage「重新載入模型」 -> `{"ok":true,"reloaded":true}`; remaps current flash partition |
| Web page | `http://192.168.4.1/` (AP `cantonese-e12-s3`, password `example-ap-password`); TTS + STT same page; polls `/api/status`, `/api/stt` every 1 s |
| Hardware speed | RTF ~0.79–0.81 (was 3.53); batch-4 PSRAM model + S3 PIE int8 dot |
| Hardware decode | `POST /api/stt/pcm` (raw s16le 16 kHz mono through VAD): real FLEURS 3 s -> `tokens=8 rtf=0.811 text="詞布個開頭線青球"`; 8 s direct -> `tokens=27 conf=0.7304 rtf=0.8108` |
| Live Listen | Startup-transient fix (600 ms warmup, median noise floor) keeps ambient Listen active >4.5 s with `mic_overruns=0`; user live speech test still returned `tokens=0/mic_overruns=67` — see open issues |
| Accuracy | Experimental R3: FLEURS test Han CER 0.7162, CV300 Han CER 0.5792, English CS recall 0.0 (pure EN WER 1.0); not daily HK mixed-language quality |
| TTS sound | **Not working in current firmware** (stub); restore Stage 2 backup or build Stage 3 with real `firmware/vendor/sanotts` + IDF v6.1 on Mac |

## Board access and recovery

- PC must join WiFi AP `cantonese-e12-s3` / `example-ap-password`; PC gets
  `192.168.4.2`; board is `192.168.4.1`. Serial COM6 at 115200 (USB-Serial-JTAG).
- Full pre-Stage-3 board backup (Stage 2 TTS app + original partition table/model/dict):
  `D:/stt-data/board/board-com6-backup-2026-12-31.bin` (16 MiB, sha256 `60b1a13f...`).
- Restore TTS-only board (loses STT page):
  ```bash
  esptool --chip esp32s3 --port COM6 --baud 921600 write_flash 0x0 \
    D:/stt-data/board/board-com6-backup-2026-12-31.bin
  ```
- Current Stage 3 partition layout (`firmware/partitions.csv`): app0 `0x20000` 5 MiB,
  model `0xA20000` 2 MiB, dict `0xC20000` 256 KiB, meta `0xC60000` 64 KiB,
  stt `0xC70000` 2 MiB, stt_lm `0xE70000` 1 MiB, spare `0xF70000` 576 KiB.
- To restore only Stage 3 app: build `firmware/build_check/cantonese-e12-s3.bin` and
  flash at `0x20000` (model/LM partitions survive).

## Repo artifacts

- Model/LM: `release/stt-v0/model_stt.bin` (R3 selected), `release/stt-v0/model_manifest.json`,
  `release/stt-lm-v0/stt_lm.bin`, `release/stt-lm-v0/manifest.json`,
  `release/stt-labels-v1/vocab.json`, `release/g2p-dict-v1/dict_v1.bin`.
- Firmware: `firmware/main/stt/` (features, model, decode, dot PIE kernel, API),
  `firmware/main/stt_partition.c`, `audio_in/`, `vad/`, `dialogue/`, `web.c`,
  `web_assets.h` (STT controls + reload button), `config.h`, `partitions.csv`.
- Scripts: `scripts/stt_{vocab,features,model,decode,train,train_v2,export,eval,eval_v2,host_parity,selftest}.py`,
  `scripts/fleurs_en_prepare.py`, `scripts/cv_prepare.py`, `scripts/teacher_*.py`,
  `scripts/build_stt_partition.py`, `scripts/stt_partition_audit.py`,
  `scripts/dialogue_parse_selftest.c`, `scripts/vad_selftest.c`.
- Evidence: `docs/evidence/stage3-debug-listen-vad-pcm-reload-2026-12-31.md`,
  `docs/evidence/stage3-speed-and-web-2026-12-31.md`,
  `docs/evidence/stage3-m5-com6-hardware-2026-12-31.txt`,
  `docs/evidence/stage3-real-data-refinements-2026-12-31.json`.
- Open issues: `docs/stage3-open-fixes.md`.

## Data/checkpoints outside git (Windows desktop)

All under `D:/stt-data` (do not commit raw audio/transcripts/secrets):

- FLEURS yue/en prepared: `D:/stt-data/fleurs-yue/prepared/`,
  `D:/stt-data/fleurs-en/prepared4h/`; full en `preparedfull/`.
- Common Voice yue mirror/prepared: `D:/stt-data/cv-yue/` (`subset10k.jsonl`,
  `test300.jsonl`); raw parquet shards in same tree.
- Teacher labels: `D:/stt-data/fleurs-yue/prepared/distill_train.jsonl`.
- Training runs: selected `D:/stt-data/runs/stt-r3-polish/best.pt`; earlier
  `stt-v5-86h/best.pt`; rejected English R4/R5 in `stt-r4-en-only`, `stt-r5-en`.
- Hardware test clip: `D:/stt-data/pcm_test_clip.raw` (3 s/8 s slices from
  `fleurs_yue_validation_1569`), ref `D:/stt-data/pcm_test_ref.txt`.
- Board backup: `D:/stt-data/board/board-com6-backup-2026-12-31.bin`.

## Build / environment on this desktop

- ESP-IDF: `C:\Espressif\frameworks\esp-idf-v5.5.3` (project target on Mac is v6.1;
  v6.1 is not installed here).
- Build command:
  ```powershell
  cd firmware
  powershell -NoProfile -ExecutionPolicy Bypass -Command "& 'C:\Espressif\frameworks\esp-idf-v5.5.3\export.ps1'; idf.py -B build_check build"
  ```
- Real `firmware/vendor/sanotts` is **not present** on Windows. For compile checks I
  temporarily created gitignored stubs (`snt_nano.c`, `snt_kernels_*.c`, `snt_port.h`,
  `snt_arch.h`, `snt_nano.h`) and `cp firmware/main/secrets_wifi.example.h
  firmware/main/secrets_wifi.h`; then removed `firmware/vendor`, `build_check`,
  `secrets_wifi.h`. `snt_nano_synthesize` stub returns `-1` -> **do not treat this build
  as TTS-capable**.
- Firmware compile result after fixes: exit 0; app `0xe4200` (934,400 B); routes=12.
- Host C toolchain: MSYS2 `C:/msys64/ucrt64/bin/gcc.exe`; host checks:
  `python scripts/stt_selftest.py`, `python scripts/stt_decode.py`,
  `python scripts/stt_host_parity.py ...` (parity pass before hardware tests).

## Verified debug commands

```bash
# connect PC to board AP then:
curl http://192.168.4.1/api/stt
curl -X POST -H "Origin: http://192.168.4.1" http://192.168.4.1/api/listen
curl -X POST -H "Origin: http://192.168.4.1" http://192.168.4.1/api/stt/reload
# no-sound hardware decode (raw s16le 16k mono body):
curl -X POST -H "Origin: http://192.168.4.1" \
  --data-binary @D:/stt-data/pcm_test_clip.raw http://192.168.4.1/api/stt/pcm
```

Observed after fixes:
- Listen ambient 4.5 s: `state=listening, mic=true, mic_overruns=0` (no early idle).
- Reload: `{"ok":true,"reloaded":true}`, serial `model reload ok bytes=1813496`.
- PCM 3 s through VAD: `dur_ms=2680, tokens=8, rtf=0.811, text="詞布個開頭線青球"`.

## Open fixes / next actions (priority)

1. **Speaker silent**: obtain real vendor source on Mac, build Stage 3 app with IDF
   v6.1, flash app only; alternatively restore board backup for TTS-only and defer STT.
   Also fix failed-synthesis cleanup so `control_is_busy()` clears (`state=synth`
   stuck until `/api/stop`).
2. **Live Listen user speech**: reproduce with serial logs (`[STT] mic warmup...`,
   `speech_start db=...`, `result ... tokens=0`), tune VAD start margin/noise clamp
   and onset count; check `mic_overruns` and Core1 TTS/i2s contention; make sure TTS
   busy is not blocking STT. PCM/VAD path already proves model/decoder works.
3. **Dynamic model**: reload endpoint currently reloads current `stt` partition only;
   add upload/select-model via webpage if required, with validation/rollback.
4. **Model quality**: R3 is experimental (English CS 0 recall, FLEURS/CV CER ~0.72/0.58).
   Need real HK English/Cantonese code-switch recordings, better architecture/vocab
   (50 fps/word-level) or larger model/budget; current 2 MiB partition limits TinyASR
   (30–38 MiB INT4 does not fit).
5. **Production gates**: gold set 0/300, real vendor kernel benchmark, IDF v6.1 full
   app on board, browser/AP validation, live cloud LLM (T10) deferred. M0 is not PASS.

## Handover rules

- Do not push `main` unless user asks; current branch push is `stage3-stt-handoff`.
- Always back up/verify COM6 before flashing partitions; do not overwrite NVS/model/dict
  without a backup. Model and dict are preserved across app-only flashes.
- Raw audio/transcripts stay under `D:/stt-data` outside git; no secrets in logs/git.
- Never claim M0/M1–M6 PASS or "daily HK ready" until the corresponding evidence rows
  pass; state measured vs estimated honestly.
