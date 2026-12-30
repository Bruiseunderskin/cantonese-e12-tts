# Stage 3 M0 報告 — Data/Label/Metrics + Five Kill Tests

日期：2026-12-30  
狀態：**BLOCKED / PARTIAL — M0 gate 未通過；Common Voice `yue` 28.0 已合法下載、驗 SHA-256、解壓及產生 10 h leak-free manifest；M1 training 仍未開始。**  
範圍：STT 計劃 M0；Common Voice `yue` 28.0 已由 Wed 提供的 MDC API key 下載；仍未有安裝 training 套件、訓練或燒錄 STT model。  
備註：plan 附件有 M0–M6 七個 gate（不是五個獨立 phase）；M0 內有五個 kill tests。

## 0. M0 Gate 結論

| Kill test | 結果 | 證據 |
| --- | --- | --- |
| 1. Gold test set 200 daily + 50 commands + 50 code-switch | **FAIL / BLOCKED**（0/300；冇錄音、冇 consent） | `docs/evidence/stage3-m0-data-inventory-2026-12-30.json` |
| 2. 16 MB partition arithmetic | **PARTIAL PASS**（2 MiB STT 可放 `spare`，剩 1,638,400 B；actual STT blob 未知） | `docs/evidence/stage3-m0-partition-arithmetic-2026-12-30.json` |
| 3. Dummy STT arena / heap reserve | **FAIL**（internal 16 KB 及 64 KB 都 alloc fail；largest internal 12,288 B；PSRAM 2M+512K 可 alloc） | `docs/evidence/stage3-m0-heap-probe-2026-12-30.log` |
| 4. Representative encoder block on S3 | **BLOCKED (partial proxy)**：冇 STT block/operator；IDF v6.1 無 esp-dl/esp-nn/esp-sr；只量到現有 vendor `snt_matvec_s8` 32×256 proxy | `docs/evidence/stage3-m0-runtime-audit-2026-12-30.txt`; `stage3-m0-heap-probe-2026-12-30.log` |
| 5. Licence ledger | **PARTIAL**：CV `yue` 28.0 已下載（MDC API，SHA-256 對 API checksum）；其餘 teacher/Wenet/MDCC 未清 | `docs/stage3-licence-ledger.md`; `docs/evidence/stage3-m0-cv-audit-2026-12-30.json` |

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
  - Common Voice `yue` 28.0 已下載到 `~/Downloads/common-voice-scripted-speech-28-0-canton-e1ab3300.tar.gz`（6,440,284,705 B，SHA-256 `7afbdbb4…` 對 API checksum），解壓到 `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue`；tarball/extract 都唔入 repo。WenetSpeech-Yue、MDCC、zh-HK、gold set：仍未取得。
  - 三個 checked Python 都冇 torch/torchaudio/kaggle/transformers/datasets/esp_ppq；只有 numpy 2.5.4。
  - IDF v6.1 component 搜尋冇 esp-dl/esp-nn/esp-sr/esp-dsp。
  - `audio_in` production 只係 reserve header；但 diagnostic `micprobe` 已用 I2S RX (ws=4, sck=5, sd=6; 16 kHz/32-bit) 量到 20,480 samples（1.28 s）：mean=-17, rms=2313, peak=29443, read_fail=0；冇存 raw audio。證據：`docs/evidence/stage3-m0-mic-probe-2026-12-30.log`。

### 1.6 Common Voice `yue` 28.0 data/split audit（new）

- `validated.tsv`：**184,838 rows / 196.657 h**（README 話 203.39 h validated；量到差 6.73 h，已記錄）；1,089 speakers；17,669 sentence IDs；所有 split paths 都係 validated subset；0 missing clip files。
- 官方 split：train 7,411 rows / **8.266 h** / 96 speakers；dev 5,126 / 6.177 h / 181；test 5,126 / 6.625 h / 801；全部 **speaker / sentence / path overlap = 0**，one clip per sentence_id。**train 只有 8.27 h，不足 M1 10 h。**
- Non-leaky train pool（validated rows whose `sentence_id` in official train + speaker not in dev/test speakers）：**58,582 rows / 60.168 h / 107 speakers / 7,411 sentence IDs**；speaker/sentence overlap dev/test = 0。
- 已建 deterministic **10 h manifest**：`~/data/cantonese-stt/manifests/train10h-v1.tsv`（9,566 rows / 10.0004 h / 107 speakers / 5,079 sentence IDs；cap 3 clips/sentence、900 s/speaker；0 missing；manifest SHA-256 `8f7c8275…`）；summary：`docs/evidence/stage3-m0-cv-train10h-2026-12-30.json`。
- 文字：CV `yue` 只有 **211 rows (0.11%)** 有 Latin tokens（9 unique；無 digits）；英文 code-switch **唔可以**靠 CV 單獨訓練；需要 MCE/CUMIX 等。
- 音頻：抽查 3 個 clip 都係 **32 kHz mono MP3**（`afinfo`），需要 resample 去 16 kHz；validated duration min/median/max = 1.188/3.528/15.588 s；0 clips >20 s。
- 對現有 8k G2P dict 的 CJK 字覆蓋：validated unknown rate **0.7615%**（train 0.7136% / dev 0.8413% / test 0.7361%）；只代表字覆蓋，唔係 STT CTC vocab 或 Jyutping accuracy。
- **10 h manifest label audit**（`scripts/stt_m0_cv_labels.py`, ToJyutping 3.3.0）：9,566 rows / 94,072 Han chars；ToJyutping missing Han = **0**；1,307 unique syllables；5 Latin rows；現有 8k dict unknown rows = **645 / 9,566 (6.74%)**；可比 8,921 rows 中 dict vs ToJyutping mismatch = **294 (3.30%)**（phrase/heteronym 差異，非必然錯）。**16 個 CV syllable 唔在 device 1,891-syllable inventory**：`aam1 dan1 hai1 jaa1 kan2 lam3 lan2 leng1 mang1 mit1 naai6 nan2 ngap1 nung1 paat6 zek1`；如果要直接訓練現有 inventory，需先補 inventory 或映射。詳見 `docs/evidence/stage3-m0-cv-labels-2026-12-30.json`（已紅刪原始 CV sentence，只留讀音）。
- 以上係 measured/parsed from local TSV；未做 acoustic 質量檢查或 model 訓練。

### 1.7 On-device G2P over 10 h CV manifest（new）

- Tool：`scripts/stt_device_eval.py`；真機 `POST http://192.168.128.120/api/g2p` 逐句跑 9,566 句 train10h manifest（冇送音頻、冇儲音頻）。
- 結果：**9,566 / 9,566 requests ok；0 errors**；`device_chars=97,928`；`device_tokens=396,513`（含 BOS/EOS）；`rows_with_unknown=645`，unknown char total=678（與 host dict unknown 645 rows 一致）。
- 延遲：wall 475.639 s；per-request HTTP round-trip min 19.49 / median **35.78** / p95 **126.09** / max 1,181.15 / mean 49.51 ms。呢個係 network+HTTP wall time，唔係純 G2P CPU。
- Device 狀態跑完後 idle；`heap_free=20,100`、`heap_min=16,176`、`psram_free=8,298,916`（真機 live status）。
- 仍有限制：645 rows 有 unknown（8k dict OOV）；16 CV syllables 唔在 1,891 inventory；CV 只有 5 Latin rows，English code-switch 未覆蓋。詳見 `docs/evidence/stage3-m0-device-g2p-cv10h-2026-12-30.json`。

## 2. M0 未解 blocker 與 exact unblock

| Blocker | Exact unblock | Owner |
| --- | --- | --- |
| Gold set 0/300 | 確認 INMP441 接線，錄 200 日常 + 50 commands + 50 code-switch；每位 speaker consent；manifest + speaker split | Wed / recorder |
| Licence ledger | CV `yue` 28.0 已由 MDC API 下載（self-use，no rehost；SHA 已驗）；仍需確認 Qwen3-ASR/SenseVoice licence 及 teacher output rights；Wenet/MDCC 唔清就排除 | Wed / legal review |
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
| CV `yue` 28.0 downloaded + SHA checked; 10 h leak-free manifest built | `stage3-m0-cv-audit-2026-12-30.json`; `stage3-m0-cv-train10h-2026-12-30.json`; `~/data/cantonese-stt/manifests/train10h-v1.tsv` | 2026-12-30 | Measured/parsed |
| 10 h CV label audit: 0 ToJyutping missing Han; dict unknown 645/9,566 rows; dict-vs-ToJyutping mismatch 294/8,921 rows; 16 syllables outside device inventory | `docs/evidence/stage3-m0-cv-labels-2026-12-30.json` | `scripts/stt_m0_cv_labels.py`, 2026-12-30 | Measured/parsed |
| Device G2P on 10 h manifest: 9,566/9,566 ok; 645 unknown rows; HTTP median 35.78 ms, p95 126.09 ms; 0 errors | `docs/evidence/stage3-m0-device-g2p-cv10h-2026-12-30.json` | `scripts/stt_device_eval.py` + live ESP32-S3, 2026-12-30 | Measured |
| M1–M6 training not started | no torch/torchaudio or approved Kaggle/runtime | import probe; `stage3-m0-data-inventory-2026-12-30.json` | Blocked |

## 4. 下一個未完成 stage

**M1 smoke train（10 h subset）— BLOCKED at training runtime/approval; data preflight ready.**  
CV `yue` 28.0 已下載及驗 SHA；10 h leak-free manifest 已建（9,566 clips / 10.0004 h / 107 speakers）。但仍未安裝 torch/torchaudio 或使用 Kaggle，M0 仍因 gold set 0/300、internal heap fail、STT kernel block 未有而 FAIL；未清之前唔會開始 M1 train 或聲稱完成。
