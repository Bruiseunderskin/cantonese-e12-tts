# Stage 3 STT — Audit + M0–M6 Status Report

日期：2026-12-30  
平台：ESP32-S3-N16R8（16 MB flash, 8 MB octal PSRAM, 2 cores），ESP-IDF v6.1  
輸入 plan：`~/Downloads/cantonese-stt-s3-plan-adr.zip`（SHA-256 `a204d68d70521878935b2bc3d5acd8d34645e3362ddb183246c8a2d91710b234`）  
狀態：**Audit 完成；M0 gate FAIL / BLOCKED；M1–M6 未開始（依 gate 規則停止）。**

## 0. 目前 Stage / Artifact / Gate

- **Current stage**：Stage 3 M0 — 已做 audit、label inventory、metrics harness、partition arithmetic、真機 heap probe；**gate 未通過**。
- **Artifact**：
  - Audit：`docs/stage3-stt-audit.md`
  - M0 report：`docs/stage3-m0-report.md`
  - Licence ledger：`docs/stage3-licence-ledger.md`
  - Raw evidence：`docs/evidence/stage3-m0-*.{json,log,txt}`
  - 本文件：`docs/stage3-m0-m6-report.md`
- **Gate to pass next**：M0 五個 kill tests 全部 PASS（目前 1 個 partial、3 個 FAIL、1 個 blocked）；未過之前唔進入 M1。

## 1. 里程碑總表（M0–M6）

| Milestone | Gate 要求 | 狀態 | 已有 artifact / evidence | 未過原因 / 下一步 |
| --- | --- | --- | --- | --- |
| Audit | 讀完 plan/ADR/prior art/things-needed/pre-mortem；列矛盾、缺證、licence、flash/heap；分 measured/author/estimated/unknown | **COMPLETE** | `docs/stage3-stt-audit.md`；`docs/stt-plan/` | — |
| M0 | Data/label/metrics + 5 kill tests | **FAIL / BLOCKED** | `docs/stage3-m0-report.md`；`release/stt-labels-v0/inventory.json`；`docs/evidence/stage3-m0-*` | gold set 0/300；internal heap 16 KB/64 KB alloc fail；kernel block 只有 proxy、未跑 STT block；licence ledger 未清 |
| M1 | 10 h legally obtained subset smoke train；loss/CER 改善；export shapes 可行；projection ≤25 GPU h | **BLOCKED (preflight only)** | CV `yue` 28.0 下載+解壓；`train10h-v1.tsv`（9,566 clips / 10.0004 h / 107 speakers）；Kaggle `stt-test` char-CTC preflight on MCE 10.0005 h（3,983 items; 1,976,658 params; loss 11.01→5.06; val CER 1.0）；`stage3-m1-kaggle-preflight-2026-12-30.json` | Preflight 只係 CPU char CTC、MCE mirror licence 未清；CV pending；依賴 M0 PASS |
| M2 | Kaggle full train 2M；每 epoch checkpoint；≤25 GPU h | **BLOCKED** | 無 | 依賴 M1；只有 CPU char-CTC preflight，未開始 2M gate training；GPU probe queued |
| M3 | Host eval CER ≤30% clear-short；syllable/tone/code-switch/noise slices | **BLOCKED** | metrics harness `scripts/stt_metrics.py`（只驗 metric 実作，非 model 結果） | 冇 STT model/gold set；冇 baseline CER |
| M4 | int8 QAT quality gate；ESP-DL/PIE operator audit；partition/arena fit | **BLOCKED** | partition arithmetic + PIE/scalar matvec proxy（非 model/operator audit） | 冇 quantized model；IDF v6.1 冇 esp-dl/esp-nn/esp-sr；quantization runtime 未安裝 |
| M5 | S3 half-duplex integration；真機 RTF <0.8、latency、heap、arena | **BLOCKED** | baseline TTS/PSRAM/internal heap probe；INMP441 `micprobe` ws=4/sck=5/sd=6，RMS 2313；production `audio_in` 仍 reserve-only | 冇 STT model/production audio_in driver/半雙工 state machine |
| M6 | STT text → cloud LLM text only → on-device G2P/TTS；raw audio 留 device | **BLOCKED** | ADR 0007 boundary；現有 TTS/G2P 可播文字 | 冇 STT 文字輸出、冇 cloud LLM endpoint/TLS/key/私隱決定 |

## 2. Proof of Evidence（逐 milestone）

### M0
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M0 gate 未 pass | Kill tests 1/3/4/5 fail/blocked | `docs/stage3-m0-report.md` §0 | Verified |
| Partition arithmetic：2 MiB 可放 spare，剩 1,638,400 B | `stage3-m0-partition-arithmetic-2026-12-30.json` | script + partitions.csv, 2026-12-30 | Measured/calculated |
| PSRAM 2,000,000 B + 524,288 B alloc ok；internal 64 KB/16 KB fail；largest internal 12,288 B | `stage3-m0-heap-probe-2026-12-30.log` | real S3 serial, 2026-12-30 | Measured |
| Kernel proxy（非 STT block）：PIE 958.0M MACs/s vs PSRAM scalar 29.6M MACs/s | `stage3-m0-heap-probe-2026-12-30.log` | real S3 serial, 2026-12-30 | Measured (proxy only) |
| Label inventory：1,891 syllables, 644 toneless bases, 20 onsets, 54 finals, 6 tones | `stage3-m0-label-inventory-2026-12-30.json` | `scripts/stt_m0_label_inventory.py` | Measured/parsed |
| Metrics harness self-test pass | `stage3-m0-metrics-selftest-2026-12-30.log` | `scripts/stt_metrics.py` | Verified |
| No local STT corpus/gold set/runtime | `stage3-m0-data-inventory-2026-12-30.json` | search + import probe | Measured |
| Mic diagnostic ws=4/sck=5/sd=6：20,480 samples, RMS 2313, peak 29443, read_fail=0 | `stage3-m0-mic-probe-2026-12-30.log` | real S3 serial, 2026-12-30 | Measured (diagnostic; no raw audio stored) |
| Licence ledger has blockers | `docs/stage3-licence-ledger.md` | plan/terms audit | Blocked |

### M1
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M1 data preflight | CV `yue` 28.0 downloaded/verified; 10 h leak-free manifest built (9,566 clips, 10.0004 h, 107 speakers, 0 overlap); label audit: ToJyutping missing Han 0, dict unknown rows 645/9,566, dict-vs-ToJyutping mismatch 294/8,921; 16 CV syllables outside device inventory | `stage3-m0-cv-audit-2026-12-30.json`; `stage3-m0-cv-train10h-2026-12-30.json`; `stage3-m0-cv-labels-2026-12-30.json` | Measured/parsed |
| M1 Kaggle preflight | CPU char-CTC on MCE 10.0005 h: 3983 items, 1,976,658 params, 400 steps, 523.34 s, loss first20 11.0094 → last20 5.0648, val loss 4.9265, val CER 1.0; not factorized Jyutping; no gate | `stage3-m1-kaggle-preflight-2026-12-30.json`; `wedsamuel1230/stt-test` v6 | Measured (preflight only; M0 still FAIL) |
| On-device G2P over 10 h manifest | 9,566/9,566 requests ok, 0 errors, 645 unknown rows, device tokens 396,513, HTTP median 35.78 ms / p95 126.09 ms | `stage3-m0-device-g2p-cv10h-2026-12-30.json` | Measured (HTTP wall-clock) |
| M1 gate training not started | only CPU char-CTC preflight on MCE; no factorized Jyutping 2M training; M0 gate still FAIL | `stage3-m1-kaggle-preflight-2026-12-30.json` | Blocked |
| 未聲稱 M1 gate loss/CER/export 結果 | 只有 CPU char-CTC preflight (val CER 1.0); 冇 factorized 2M model | `stage3-m1-kaggle-preflight-2026-12-30.json` | Preflight only / gate blocked |

### M2
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M2 未開始 | 依賴 M1；冇 Kaggle 使用批准、冇 data、冇 runtime | `docs/stage3-stt-audit.md` §0 A3/A9; ADR 0004 | Blocked |
| 未花 GPU 時間 | 無 Kaggle job / 無 metric | 本 session 冇執行帳號操作 | Verified (no action) |

### M3
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M3 未評估 | 冇 STT model/gold set；只有 metrics harness | `docs/stage3-m0-report.md` §1.2 | Blocked |
| CER/syllable/tone/code-switch/noise 未有數 | 無 eval 結果檔 | 本 session 冇 model | Unknown |

### M4
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M4 未開始 | 冇 int8 QAT model；IDF v6.1 未見 esp-dl/esp-nn/esp-sr；冇 esp_ppq | `stage3-m0-runtime-audit-2026-12-30.txt` | Blocked |
| Partition spare 可放 2 MiB（只係算術） | `stage3-m0-partition-arithmetic-2026-12-30.json` | 2026-12-30 | Partial evidence |

### M5
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M5 未開始 | production `audio_in` reserve-only；mic diagnostic 已有 I2S RX 讀數；冇 STT model、production driver、半雙工 state machine | `firmware/main/audio_in/audio_in.h`; `stage3-m0-mic-probe-2026-12-30.log` | Blocked |
| 現有 TTS baseline 仍運作 | TTS 短句 `/api/say` 200；idle status；heap free 20,012 B | live curl, 2026-12-30 | Measured |

### M6
| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M6 未開始 | 冇 STT text output/cloud LLM endpoint/TLS/API key/dialogue 実作 | ADR 0007; repo search | Blocked |
| 私隱邊界已記錄 | ADR 0007（raw audio local, cloud text only）；現有 TTS 可本地播 G2P | `docs/stt-plan/adr/0007-privacy-dialogue-boundary.md` | Documented only |

## 3. 已寫入 repo 的檔案

- 文件：`AGENTS.md`、`PIPELINE.md`、`docs/stage3-stt-audit.md`、`docs/stage3-m0-report.md`、`docs/stage3-m0-m6-report.md`、`docs/stage3-licence-ledger.md`、`docs/stt-plan/`（原附件 13 個 md）。
- Scripts：`scripts/stt_m0_label_inventory.py`、`scripts/stt_metrics.py`、`scripts/stt_partition_audit.py`。
- Evidence：`docs/evidence/stage3-m0-*.json/log/txt`。
- Firmware diagnostic：`firmware/main/m0_stt_probe.{c,h}` + `app_main.c` 的 `sttprobe` / `micprobe` serial commands（heap/kernel proxy/mic probe；已 build/flash 並跑，TTS 迴歸短句成功）。
- Label inventory output：`release/stt-labels-v0/inventory.json`。

## 4. 驗證執行紀錄（本 session）

- `python3 scripts/stt_m0_label_inventory.py` → 1,891 syllables, 0 invalid。
- `python3 scripts/stt_metrics.py` → `metrics_selftest_ok`。
- `python3 scripts/stt_partition_audit.py` → `end_used=16777216`, `remaining=1638400`。
- `idf.py -B build_full build` → `Project build complete`；flash → hash verified。
- 真機 `sttprobe` 與 `mem` → PSRAM allocation ok；internal 64K/16K fail；kernel proxy：PIE 958.0M MACs/s、PSRAM scalar 29.6M MACs/s；heap restored。
- 真機 `micprobe` → ws=4/sck=5/sd=6、16 kHz/32-bit、20,480 samples、RMS 2313、peak 29443、read_fail=0（冇存 raw audio）。
- TTS regression `/api/say 你好` → HTTP 200；state idle；underruns 0；`heap_free=20012`。
- 所有未經授權的 download/account/install/purchase/publish：**未執行**。

## 5. 下一個 exact unblock（若要繼續 M1–M6）

1. 批准/決定 ADR 矛盾：English code-switch 詞表、reverse lexicon/LM、ADR namespace、ADR 0005 partition/arena acceptance。
2. 批准合法取得 Common Voice yue（合資格帳號接受 terms；唔 rehost）及安裝/使用 training runtime（torch/torchaudio 或已有環境）；批准 Kaggle 使用。
3. 錄 gold set 300 句（同意書）並確認 INMP441 接線。
4. 提供 ESP-DL/ESP-NN 或等效 PIE kernel 並做 operator audit；重新設計及量 STT arena。
5. 上述完成後由 M0 五 kill tests 重跑，全部 PASS 才入 M1。

---

## 2026-12-30 implementation session update (Windows desktop)

- Merged `origin/stage3-stt-handoff` into `main` (`fc87fb6`); Stage 3 implementation
  added: frozen vocab, reverse lexicon/LM (492,036 B), 1,775,360-param int8 model format
  + export (synthetic export 1,813,496 B), factorized CTC trainer, host eval/decoder,
  firmware `audio_in`/`vad`/`stt`/`dialogue` + serial/API/web surfaces, partition split
  (`stt` 2 MiB + `stt_lm` 1 MiB + `spare` 0x90000; dual OTA preserved).
- Host checks pass (`scripts/stt_selftest.py`, C host parity, synthetic CUDA smoke
  160 steps loss 10.99→0.0092, export parity cos 0.999998); firmware compile/link
  check passes under ESP-IDF **v5.5.3 + temporary vendor stubs** (compile-only, not v6.1,
  not hardware). See `docs/stage3-implementation-report.md`.
- **M0 gate still FAIL/BLOCKED** (gold set 0/300, licence ledger, real-device heap/kernel
  benchmark); M1–M6 not PASS; no trained STT weights committed; no hardware/cloud run.
