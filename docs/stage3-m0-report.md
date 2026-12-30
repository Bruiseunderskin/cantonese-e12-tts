# Stage 3 M0 報告 — Data/Label/Metrics + Five Kill Tests

日期：2026-12-30  
狀態：**BLOCKED / PARTIAL — M0 gate 未通過，M1–M6 未開始。**  
範圍：STT 計劃 M0；沒有下載數據、安裝套件、使用帳號、訓練或燒錄 STT model。  
備註：plan 附件有 M0–M6 七個 gate（不是五個獨立 phase）；M0 內有五個 kill tests。

## 0. M0 Gate 結論

| Kill test | 結果 | 證據 |
| --- | --- | --- |
| 1. Gold test set 200 daily + 50 commands + 50 code-switch | **FAIL / BLOCKED**（0/300；冇錄音、冇 consent） | `docs/evidence/stage3-m0-data-inventory-2026-12-30.json` |
| 2. 16 MB partition arithmetic | **PARTIAL PASS**（2 MiB STT 可放 `spare`，剩 1,638,400 B；actual STT blob 未知） | `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` |
| 3. Dummy STT arena / heap reserve | **FAIL**（internal 16 KB 及 64 KB 都 alloc fail；largest internal 12,288 B；PSRAM 2M+512K 可 alloc） | `docs/evidence/stage3-m0-heap-probe-2026-12-30.log` |
| 4. Representative encoder block on S3 | **BLOCKED (partial proxy)**：冇 STT block/operator；IDF v6.1 無 esp-dl/esp-nn/esp-sr；只量到現有 vendor `snt_matvec_s8` 32×256 proxy | `docs/evidence/stage3-m0-runtime-audit-2026-12-30.txt`; `stage3-m0-heap-probe-2026-12-30.log` |
| 5. Licence ledger | **FAIL / BLOCKED**（CV terms、teacher rights、Wenet/MDCC licence 未清） | `docs/stage3-licence-ledger.md` |

**Gate 判定：M0 FAIL（blocked）。** 依規則停止 M1/M2/M3/M4/M5/M6；唔會聲稱 PASS。

## 1. 已完成嘅 M0 工作

### 1.1 Label inventory v0（surface inventory）

- Script：`scripts/stt_m0_label_inventory.py`
- 輸入：`release/g2p-dict-v1/dict_v1.bin`（SHA-256 `9e54371d…`，245,180 B）
- 產出：`release/stt-labels-v0/inventory.json`；evidence：`docs/evidence/stage3-m0-label-inventory-2026-12-30.json`
- 量測/解析結果：
  - 1,891 syllables；0 invalid；644 toneless bases
  - 20 onsets；54 finals used；6 tones
  - tone counts：1=457, 2=351, 3=357, 4=249, 5=147, 6=330
- **重要限制**：呢個係 G2P surface inventory，**唔係**已凍結 STT CTC vocabulary。English code-switch、數字、標點、unknown/blank、initial/final auxiliary head 格式全部未決（見 audit A1/A15）。

### 1.2 Metrics harness

- `scripts/stt_metrics.py`：Han CER、Jyutping syllable error rate、tone error rate、command exact match、English token recall；dependency-free。
- Self-test：`docs/evidence/stage3-m0-metrics-selftest-2026-12-30.log` → `metrics_selftest_ok`。
- 未有真實 model/gold set，所以未有 CER/SER/TER 量測結果；只驗證 metric 實作。

### 1.3 Partition arithmetic（kill test 2）

- `scripts/stt_partition_audit.py` 解析 `firmware/partitions.csv`，確認 partition 總和 = 16,777,216 B（exact），app bin 現時 942,768 B（app0 slot 用 17.98%）。
- `spare` = 3,735,552 B（`0x390000`）。
- 2 MiB = 2,097,152 B 放入 `spare` 後剩 **1,638,400 B**（`0x190000`），**保留雙 OTA**。
- Caveat：2,000,000 params × int8 只係 weights 的粗估；未計 header、embedding、aux heads、scale 等。實際 STT blob 未存在，呢個係 estimated。

### 1.4 Heap probe（kill test 3）

在現有 TTS firmware 加短暫診斷 `sttprobe`（`m0_stt_probe.c`；診斷後 free；唔錄音），真機量測：

| Scenario | Result | Heap/PSRAM after alloc |
| --- | --- | --- |
| PSRAM 2,000,000 B | ok | psram_free 6,300,484 B |
| PSRAM + 524,288 B scratch | ok | psram_free 5,776,192 B |
| Internal SRAM 65,536 B | **fail** | heap_free 20,256 B; largest 12,288 B |
| Internal SRAM 16,384 B | **fail** | heap_free 20,256 B; largest 12,288 B |
| After free | restored | heap_free 20,256 B; heap_min 19,696 B; psram_free 8,300,488 B |
| Kernel proxy：internal SRAM 32×256 int8 matvec | PIE path | 191,897,600 MACs / 200,307 µs = **958.0M MACs/s**; `simd_delta=208,281,600`, `scalar_delta=0` |
| Kernel proxy：PSRAM 32×256 int8 matvec | scalar fallback | 16,449,536 MACs / 556,402 µs = **29.6M MACs/s**; `simd_delta=0`, `scalar_delta=16,449,536` |

- Boot: `heap_free=22,968`, `heap_min=22,968`, PSRAM free 8,300,900 B.
- 結論：現有 idle firmware 無法 allocate 16 KB contiguous internal SRAM；任何 internal STT arena/task stack/audio ring 都要先釋放或搬去 PSRAM，並重新量測。**Heap reserve gate 未通過。**
- Kernel proxy（只係現有 TTS 用嘅 int8 matvec，不是 STT encoder block）：internal PIE 比 PSRAM scalar fallback 快 **32.4×**。若用 2M params × 25 frames/s = 50M MACs/audio-s 做 linear-only 粗估，PIE upper-bound RTF ~0.052；PSRAM scalar ~1.69（一定 >1）。呢個只係 estimate，未計 attention/softmax/LayerNorm/memory staging，唔可當 M4 gate 或 M0 kernel gate PASS。

### 1.5 Runtime / data inventory

- `docs/evidence/stage3-m0-data-inventory-2026-12-30.json`
  - 本機只有 6 個 TTS sample FLAC（共 27.01 s），唔係 STT corpus。
  - Common Voice yue、WenetSpeech-Yue、MDCC、zh-HK、gold set：全部唔在 repo。
  - 三個 checked Python 都冇 torch/torchaudio/kaggle/transformers/datasets/esp_ppq；只有 numpy 2.5.4。
  - IDF v6.1 component 搜尋冇 esp-dl/esp-nn/esp-sr/esp-dsp。
  - `audio_in` production 只係 reserve header；但 diagnostic `micprobe` 已用 I2S RX (ws=4, sck=5, sd=6; 16 kHz/32-bit) 量到 20,480 samples（1.28 s）：mean=-17, rms=2313, peak=29443, read_fail=0；冇存 raw audio。證據：`docs/evidence/stage3-m0-mic-probe-2026-12-30.log`。

## 2. M0 未解 blocker 與 exact unblock

| Blocker | Exact unblock | Owner |
| --- | --- | --- |
| Gold set 0/300 | 確認 INMP441 接線，錄 200 日常 + 50 commands + 50 code-switch；每位 speaker consent；manifest + speaker split | Wed / recorder |
| Licence ledger | 以合資格帳號接受 Common Voice terms；確認 Qwen3-ASR/SenseVoice licence 及 teacher output rights；Wenet/MDCC 唔清就排除 | Wed / legal review |
| Heap reserve | 重新設計 STT arena（PSRAM 為主）；驗證 internal 16 KB 以上係唔係必要；量測 playback/bench 重疊時 heap min | Firmware |
| Kernel block benchmark | 提供/批准 ESP-DL/ESP-NN（或等效 PIE kernel）；先定 provisional encoder block shapes；在真機跑 operator benchmark | Firmware / approval |
| English code-switch | 新 ADR 定義 English 輸出單元與 unknown policy（現時 ADR 0002 vs V1 要求矛盾） | ADR decision |
| Reverse lexicon/LM | 建立 Jyutping→Han lexicon + phrase/n-gram LM，並做 licence ledger | Data/ML |

## 3. Proof of Evidence

| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| M0 gate 未通過 | kill test 1/3/4/5 fail/blocked | 本文件 §0 | Verified |
| 1,891 syllables, 644 toneless bases, 20 onsets, 54 finals, 6 tones | `release/stt-labels-v0/inventory.json` | `scripts/stt_m0_label_inventory.py`, 2026-12-30 | Measured/parsed |
| 16 MB partition exact; spare fits 2 MiB | `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` | script output, 2026-12-30 | Measured/calculated |
| 2 MB PSRAM alloc works; 16 KB internal alloc fails | `docs/evidence/stage3-m0-heap-probe-2026-12-30.log` | real ESP32-S3 serial, 2026-12-30 | Measured |
| No local STT corpus/model/runtime | `docs/evidence/stage3-m0-data-inventory-2026-12-30.json`, runtime audit | file search + import probe, 2026-12-30 | Measured |
| Metrics harness verified | `docs/evidence/stage3-m0-metrics-selftest-2026-12-30.log` | script output, 2026-12-30 | Verified |
| Kernel proxy：PIE 958M MACs/s vs PSRAM scalar 29.6M MACs/s | `docs/evidence/stage3-m0-heap-probe-2026-12-30.log` | real S3 serial, 2026-12-30 | Measured (proxy only) |
| Mic diagnostic：ws=4/sck=5/sd=6, 16 kHz, samples=20480, RMS=2313, peak=29443, read_fail=0 | `docs/evidence/stage3-m0-mic-probe-2026-12-30.log` | real S3 serial, 2026-12-30 | Measured (diagnostic; no raw audio stored) |
| M1–M6 not started | no data/model/GPU/approval | audit §0, §7 | Blocked |

## 4. 下一個未完成 stage

**M1 smoke train（10 h subset）— BLOCKED at data/legal approval.**  
先完成 §2 嘅 gold set/licence/heap/kernel + ADR 決策；未清之前唔會下載數據、安裝 training stack、使用 Kaggle 帳號或聲稱 M1–M6 完成。
