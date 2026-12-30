# Stage 3 STT 計劃審計（M0–M6 前置檢查）

日期：2026-12-30  
來源附件：`~/Downloads/cantonese-stt-s3-plan-adr.zip`  
附件 SHA-256：`a204d68d70521878935b2bc3d5acd8d34645e3362ddb183246c8a2d91710b234`  
已複製到 repo：`docs/stt-plan/`（保留原檔名；唔覆蓋現有 TTS ADR）。  
狀態：**Audit 完成；M0 部分可做但未 PASS；M1–M6 被前置條件阻塞，未開始訓練或燒錄 STT。**

## 0. 裁決摘要

1. 計劃方向可理解，但 **仍未達到可以開始 M1/M2 的狀態**：Common Voice Cantonese `yue` 28.0 已於 2026-12-30 用 MDC API 下載、驗 SHA-256、解壓及 audit（self-use，no rehost）；但官方 train 只有 8.27 h（不足 10 h），已建 non-leaky 10 h manifest；M1 training 仍需要 training runtime / Kaggle 批准，M0 gate 仍因 gold set/heap/kernel 未通過。
2. **架構有兩個未解衝突**：ADR 0002 只做 Jyutping CTC，但用戶要求 English code-switch 必須認得；同時 full-plan 寫 English 屬 unknown。此衝突需要 superseding ADR 或明確定義 English 輸出單元，不能靠現有 plan 直接開工。
3. **「用現有 G2P 字典 reverse lookup」不可直接成立**：現有 `dict_v1.bin` 是 Han→Jyutping 的 forward dictionary（8,000 chars / 7,000 phrase exceptions）；未有 Jyutping→Han 詞典或 phrase/n-gram LM。需要新增 reverse lexicon/LM 及相應 licence 審計。
4. **Flash 算術顯示唔一定需要犧牲 OTA slot**：目前 `spare` 有 3,735,552 B，2 MB STT model（2,097,152 B）可放入，仍有 1,638,400 B；犧牲 OTA 係可選，不是 flash 上唯一解。實際 STT model 大小、align/header/scales 未定，所以呢個係 *estimated*，不是 measured。
5. **Heap/arena 未安全**：現有 TTS boot free 22,968 B，idle `/api/status` free 20,124 B / min 19,304 B；M5 bench 期間 free 11,844 B / min 11,268 B（歷史 evidence）。M0 dummy STT arena 真機 probe：PSRAM 2,000,000 B + 524,288 B 可 alloc；**internal 65,536 B 同 16,384 B 都 alloc fail**，largest internal free 只有 12,288 B。Heap reserve gate FAIL。
6. **M0 五個 kill tests**：partition arithmetic **partial PASS**（2 MiB 可放 `spare`，剩 1,638,400 B；actual STT blob 未知）；gold set 0/300、heap reserve FAIL、licence ledger blocked；kernel block benchmark **partial proxy only**（現有 `snt_matvec_s8` 32×256：internal PIE 958.0M MACs/s，PSRAM scalar 29.6M MACs/s），未有 STT encoder block/ESP-DL operator audit。M1–M6 沒有合法數據、模型、訓練 runtime、INMP441 firmware 或 cloud dialogue endpoint，不能聲稱 PASS。

## 1. 附件文件盤點

| 文件 | 內容 | 審計備註 |
| --- | --- | --- |
| `README.md` | 計劃狀態 planning only；no training/download/account/firmware change | 同意先做 gate；未有批准前不可下載/訓練 |
| `GLOSSARY.md` | STT/CTC/Jyutping/teacher/student/RTF/CER/half-duplex/endpointing/arena/QAT 定義 | 定義清晰；但未定義 English/ code-switch 的 CTC 輸出單元 |
| `docs/adr/0001-s3-only-half-duplex.md` | S3-only；no LAN/phone/cloud ASR/other chip；half-duplex；no barge-in V1 | 與現有 TTS 預留 boundary 一致；cloud LLM text-only 要同 ADR 0001 區分（LLM ≠ ASR） |
| `docs/adr/0002-factorized-jyutping-ctc-2m.md` | ~2M；int8 ~2 MB；toneless syllable main CTC + tone/initial/final auxiliary；Han output/RNN-T rejected | 與 English code-switch 要求衝突；inventory 是否 1,891 syllables 未在 ADR 定案 |
| `docs/adr/0003-data-and-teacher-licensing.md` | CV CC0 main；Qwen3-ASR primary；SenseVoice cross-check；WenetSpeech-Yue/MDCC verify before product | 未提供 licence ledger；CV download terms 係 blocker；teacher output rights 未驗 |
| `docs/adr/0004-training-compute-budget.md` | Mac M2 pipeline/smoke；Kaggle T4×2 ~30 GPU h/week、12 h cap、checkpoint/epoch、full ≤25 h；4060 teacher labels | 未有實際 GPU 用量或 runtime；本機冇 torch/torchaudio/kaggle package |
| `docs/adr/0005-runtime-partition-arena.md` | Preserve TTS/G2P；decide OTA shrink；current heap min ~11 KB unsafe；PSRAM weights；ESP-DL/PIE | 狀態係 **Proposed**，唔係 Accepted；flash arithmetic 顯示 spare 已可放 2 MB |
| `docs/adr/0006-evaluation-kill-gates.md` | CER/syllable/tone/command/false accept/RTF/latency/heap/arena；clear-short CER >30% stops S3；RTF >0.8 or unsafe heap stops integration | 未有 gold set / baseline；threshold 未有量測基礎 |
| `docs/adr/0007-privacy-dialogue-boundary.md` | Raw audio stays on device；no default logging/upload；cloud receives text; on-device TTS | Cloud LLM endpoint/consent/TLS 未實作；M6 未具備 |
| `docs/plan/full-plan.md` | 產品、架構、數據、訓練、firmware、evaluation、M0–M6、風險、grill answers | 最主要的 plan；以下矛盾/缺口以此為準 |
| `docs/plan/prior-art.md` | Oido、Tiny phoneme TCN、CTC distillation、Zipformer、MultiNet7、microWakeWord、Whistle | 全部係 **author-reported**；未有本機重現或 licence file-level 驗證 |
| `docs/plan/things-needed.md` | 數據、Jyutping、teacher、training、runtime、VAD/AFE、mic、evaluation、licence ledger | 大部分 item 只列名，未 attach 實際 licence 文字或下載批准 |
| `docs/plan/pre-mortem.md` | Top risks + 五個 kill tests + other gates | 與 M0 gate 一致；gold set 需要真人錄音，目前 0 條 |

## 2. 證據分類（Measured / Author-reported / Estimated / Unknown）

### 2.1 Measured（本 session 可驗證）

| Claim | Value | Evidence / source | Date |
| --- | --- | --- | --- |
| Board / flash / PSRAM | ESP32-S3-N16R8, 16 MB flash, 8 MB octal PSRAM | `docs/evidence/stage2-m1-boot-2026-12-30.log`; `curl /api/status` | 2026-12-30 |
| TTS boot heap | free 22,968 B; PSRAM free 8,300,900 B after boot | `docs/evidence/stage2-m1-boot-2026-12-30.log` | 2026-12-30 |
| Current idle heap | `heap_free=20124`, `heap_min=19304` | `curl http://192.168.128.120/api/status` | 2026-12-30 |
| TTS M5 bench heap | free 11,844 / min 11,268 B; PSRAM free 8,300,240 B | `memory-bank/activeContext.md`; `docs/evidence/stage2-m5-summary-2026-12-30.json` | 2026-12-30 |
| TTS M5 RTF (WiFi/API on) | medians s1 0.2762, s2 0.2888, s3 0.2875, s4 0.2863, s5 0.2870 | `docs/evidence/stage2-m5-summary-2026-12-30.json` | 2026-12-30 |
| TTS arena | pool 88,000 B; runtime peak 84,208 B; `scalar=0` | boot log; M5 summary | 2026-12-30 |
| G2P dict | 8,000 chars + 7,000 phrase exceptions; 1,891 syllables; 245,180 B; SHA-256 `9e54371d…` | `release/g2p-dict-v1/manifest.json`; `docs/evidence/stage2-m1-boot-2026-12-30.log` | 2026-12-30 |
| TTS app image | `cantonese-e12-s3.bin` 約 943 KB (boot log / build artifact; exact size from build) | `firmware/build_full/cantonese-e12-s3.bin` | 2026-12-30 |
| Local STT plan archive | SHA-256 `a204d68d…`; 17 files; 13,418 B uncompressed | `unzip -l`; `sha256sum` | 2026-12-30 |
| Host Python | numpy 2.5.4 available; no torch/torchaudio/soundfile/librosa/transformers/datasets/kaggle/esp_ppq in checked Pythons | `python3` import probe | 2026-12-30 |
| Local mics / mic driver | Production `audio_in` is reserve-only, but diagnostic `micprobe` captured 20,480 samples at 16 kHz/32-bit on ws=4 sck=5 sd=6: mean -17, RMS 2313, peak 29443, read_fail=0 (no raw audio stored) | `firmware/main/audio_in/audio_in.h`; `docs/evidence/stage3-m0-mic-probe-2026-12-30.log` | 2026-12-30 |

### 2.2 Author-reported（附件/prior art 陳述，未在本機重現）

| Claim | Reported value | Source | Audit status |
| --- | --- | --- | --- |
| Common Voice Cantonese | README 203.39 h validated, CC0; measured | `docs/stt-plan/plan/things-needed.md`; local CV `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue`; `docs/evidence/stage3-m0-cv-audit-2026-12-30.json` | **Obtained 2026-12-30** for self-use; measured validated 184,838 clips / 196.657 h; tarball SHA-256 matches API checksum; no repo copy |
| WenetSpeech-Yue | 21,800 h; licence conflict Apache vs CC BY-NC | same | **Excluded until resolved** |
| zh-HK | ~108 h written-style; cap weight | same | Not audited |
| Qwen3-ASR-0.6B | Apache-2.0 primary teacher | same; ADR 0003 | Author-reported; model/output rights not verified |
| SenseVoiceSmall | FunASR Model License v1.1 cross-check | same | Author-reported; not verified |
| Oido | ESP32-S3 Conformer-CTC int4 5.9–7.7 MB; streaming RTF 0.54–0.72; final text 259–431 ms; engine GPL-3.0 | `prior-art.md` | Author-reported; weights/file licences unverified |
| Tiny phoneme TCN | 358,504 params; 340 KB int8; RTF ~0.36; PER 22.9–40.2%; licence unknown | `prior-art.md` | Author-reported; not a Cantonese/arbitrary transcription baseline |
| CTC distillation | reported relative CER improvement 16.1% | `prior-art.md` | Author-reported; no citation/dataset details |
| Zipformer small | zh-14M; encoder int8 ~15 MB | `prior-art.md` | Author-reported |
| MultiNet7 | up to 300 zh/en commands; S3 PSRAM 2,920 KB | `prior-art.md` | Author-reported; fixed commands only |
| microWakeWord | 56–130 KB S3 wake models | `prior-art.md` | Author-reported |
| Whistle | 14.5 MB S3 version; no Cantonese | `prior-art.md` | Author-reported |
| TTS model in full-plan | 0.36 MB int8; RTF ~0.28 | `full-plan.md` | Cross-checked against measured TTS report (0.276–0.289 RTF; 359,008 B int8 blob) |

### 2.3 Estimated（算術/投影，非量測）

| Estimate | Inputs | Result | Caveat |
| --- | --- | --- | --- |
| 2M int8 weights | 2,000,000 params × 1 B | 2,000,000 B | Excludes header, scales, embeddings, aux heads, alignment; actual could exceed 2 MB |
| STT fit in `spare` | spare `0x390000` = 3,735,552 B; 2 MB partition 2,097,152 B | remaining 1,638,400 B | Partition arithmetic only; not a measured model size |
| STT fit in PSRAM | free 8,298,916 B (idle) − 2,000,000 B | ~6,298,916 B before buffers | Buffers/arena unknown; PSRAM bandwidth contention with TTS untested |
| Current app slot utilization | 5,242,880 B slot; app ~942,800 B | ~18% used | Exact binary size from build; no STT code/stack included yet |
| STT compute budget | 2M params, 16 kHz, chunk 0.64–1.28 s | Unknown RTF | Kernel/operator count not implemented; no benchmark yet |

### 2.4 Unknown（未有證據）

- 實際 STT model 參數量、int8 file size、embedding/aux head 大小、per-channel scale overhead。
- CTC 輸出詞表：toneless syllable + tone/initial/final inventory 的實際 class 數、blank handling、English/code-switch 單元。
- Conformer/Zipformer-lite 在 ESP32-S3 的 operator coverage、PIE/ESP-DL kernel availability、SRAM/PSRAM bandwidth。
- INMP441 是否已接、供電/接線、SNR、acoustic placement、XiaoZhi pins 是否與 reserved config 一致。
- Gold set 300 句存在性、speaker split、consent、錄音設備、標註一致性。
- 真實訓練數據是否曾合法下載；本機冇見 corpus 目錄或合法 manifest。
- Kaggle 帳號是否可用、GPU quota、實際 GPU 小時、是否允許使用帳號/下載。
- Teacher 模型 licenses、output redistribution rights、synthetic voice consent。
- Cloud LLM endpoint、model、API key、TLS、成人/私隱政策、token 成本。
- 任何 M1–M6 的 CER、RTF、latency、heap、arena、power 量測（不存在）。

## 3. 矛盾、缺口與阻擋（Audit findings）

| ID | 類型 | 問題 | 證據 | 影響 / 必要處理 |
| --- | --- | --- | --- | --- |
| A1 | 架構矛盾 | ADR 0002 只做 **Jyutping CTC**、reject direct Han/RNN-T；但 full-plan 的 V1 success 要求 English code-switch must recognise；glossary/plan 又寫 English/numbers V1 unknown | `docs/stt-plan/adr/0002...`; `docs/stt-plan/plan/full-plan.md` §1/§2/grill; `docs/stt-plan/plan/pre-mortem.md` kill gate 4 | **Cannot satisfy both**. 需要新 ADR：English 輸出單元（grapheme/word piece/auxiliary English head/code-switch lexicon）及 unknown policy；否則 V1 只能純粵語，kill gate 會 fail |
| A2 | 實作前提錯誤 | Full-plan 寫「existing G2P dictionary reverse lookup and phrase/n-gram rescoring」；現有 dict 只有 Han→Jyutping forward entries，沒有 reverse lookup table/LM | `release/g2p-dict-v1/manifest.json`; `firmware/main/g2p.c`; `firmware/main/dict.c` | 需要新建 reverse Jyutping→Han lexicon、phrase/n-gram LM（資料/licence 另計）；不能當作現成資產 |
| A3 | 數據/licence 部分解決 | CV `yue` 28.0 已由 Wed 的 MDC API key 下載（6,440,284,705 B，SHA-256 matched）；self-use/no rehost；官方 train 8.27 h；non-leaky train pool 60.17 h；10 h manifest 已建；本機仍無 torch/torchaudio/Kaggle package | `docs/evidence/stage3-m0-cv-audit-2026-12-30.json`; `stage3-m0-cv-train10h-2026-12-30.json`; runtime audit | Data preflight done；M1 training 仍 blocked by runtime/approval；M0 gate 仍 FAIL；不可 rehost |
| A4 | Licence 未清 | WenetSpeech-Yue Apache vs CC BY-NC 衝突；MDCC licence-gated；teacher output rights 未驗；synthetic voice consent 未見 | `things-needed.md`; ADR 0003 | 呢些數據/teacher 只能排除或等 verification；licence ledger kill test FAIL |
| A5 | Flash 算術矛盾/過度保守 | Full-plan 說 sacrifice one OTA slot acceptable；但現有 `spare` 3,735,552 B 可放 2 MB STT model，仍有 1,638,400 B；反而 TTS model partition 2,097,152 B 只用了 359,008 B | `firmware/partitions.csv`; boot log; 上文算術 | 唔需要先犧牲 OTA 就可放 2 MB（estimated）；需 superseding ADR 0005 定義 exact partition、是否重用 spare、model layout；若 actual model >~3.56 MB 才需 OTA shrink |
| A6 | Heap/arena 未證 | boot free 22,968 B；idle free/min 20,124/19,304 B；M5 bench 11,844/11,268 B；dummy probe：PSRAM 2M+512K ok，internal 16K/64K fail，largest internal 12,288 B | boot log; `/api/status`; M5 summary; `docs/evidence/stage3-m0-heap-probe-2026-12-30.log` | M0 kill test 3 **FAIL**；STT arena 必須先改設計（PSRAM 主導或釋放 internal），並量 playback/bench 重疊 heap |
| A7 | 2M/2MB 尺寸樂觀 | 2M params × int8 = 2,000,000 B；2 MB partition = 2,097,152 B，只剩 97,152 B；embedding/heads/scales/header 未計 | 算術；ADR 0002 | 需要凍結 architecture + export header，量實際 bytes；唔可以現在聲稱 fit |
| A8 | Runtime 未驗 | IDF v6.1 components 未見 esp-dl/esp-nn/esp-sr；本機冇 esp_ppq；operator coverage/PIE kernels 未 audit | `ls ~/.espressif/v6.1/esp-idf/components`; import probe | M4 gate 未開始；generic C fallback RTF unknown；要先 operator audit 或提供 ESP-DL component（需要批准下載/安裝） |
| A9 | 訓練環境未驗 | 本機 checked Python 冇 torch/torchaudio/kaggle；ADR 0004 未有實際 GPU/時間；Kaggle 帳號 credentials 存在但使用帳號需批准 | import probe; `~/.kaggle/credentials.json` existence | M1/M2 blocked；需批准安裝/使用帳號、凍結版本；M2 未花 GPU |
| A10 | 評測缺基準 | Gold set 200 日常 + 50 commands + 50 code-switch 未錄；CV test 未取得；無 baseline CER | `pre-mortem.md` kill test 1; 本機搜尋 | M0 kill test 1 FAIL；M3 無從計算 CER/syllable/tone；不能知 20–30% 是否達標 |
| A11 | Mic 只做 diagnostic probe | `audio_in` production header 仍 reserve-only；`micprobe` 在 ws=4/sck=5/sd=6 量到 RMS 2313、peak 29443、read_fail=0（1.28 s，未存 raw audio） | `docs/evidence/stage3-m0-mic-probe-2026-12-30.log`; `audio_in.h` | 物理 mic/pins 可用（measured diagnostic），但未有 production audio_in ring/VAD；M5 仍未可做；M0 gold set 仍要真人錄音 |
| A12 | Dialogue 未定 | ADR 0007 要求 cloud 只收文字；但 cloud LLM endpoint、TLS、API key、回覆串流、錯誤處理未定義/未實作 | ADR 0007; repo 搜尋冇 dialogue implementation | M6 未可做；亦要 privacy/consent 決定 |
| A13 | ADR namespace 衝突 | 附件有 `docs/adr/0001..0007`；repo 已有 TTS `docs/adr/0001-on-device-g2p.md` … `0005-phase-scope.md`；直接複製會覆蓋/混淆 | repo `docs/adr/`; 已複製到 `docs/stt-plan/adr/` | 未改現有 ADR；需命名空間/合併決策（例如 STT ADR 0006–0012 或 `docs/stt-plan/adr`），不能靜默改 accepted TTS ADR |
| A14 | ADR 0005 狀態 | ADR 0005 係 `Proposed`，不是 `Accepted`；但 prompt 把 ADR 0001–0007 當作計畫一部分 | `docs/stt-plan/adr/0005...` | 要先 accept 或明確 supersede；目前 partition/arena 未定案 |
| A15 | 語言/標點資料 | 計劃說 G2P inventory freeze；但 STT 需要 Jyutping+tone/initial/final inventory，現有 G2P dict 的 1,891 syllables 係 forward readings；English/數字/簡體與標點 policy 未定 | ADR 0002; `release/g2p-dict-v1/manifest.json`; TTS ADR 0001 | 要先產生 STT label inventory + unknown audit；唔可借用 TTS token inventory 當 STT token inventory（TTS 有 131 tokens，STT 係 phoneme/CTC） |
| A16 | 半雙工/共用 arena | ADR 0001/0003 說 half-duplex、shared arena；但現有 TTS arena 係 internal SRAM 88,000 B，STT 可能要 PSRAM；切換 timing/ownership 未設計 | boot log; ADR 0001/0005; `firmware/main/tts.c` | 需定義 state machine + arena handoff；M5 gate 不能只靠靜態分開 |
| A17 | Prior art 推薦風險 | Oido engine GPL-3.0；weights licence per file verify；Tiny TCN licence unknown；多數係 English/其他語言 | `docs/stt-plan/plan/prior-art.md` | 唔可以未查 licence 就 reuse code/weights；只可借架構概念，除非 licence 清晰 |
| A18 | 用戶要求覆蓋 | 用戶要求 M0–M6 全部做；但規則同時禁止未批准 downloads/accounts/installs/purchases/publishing | user prompt; plan README | 只能做本地可驗證部分；訓練/下載 gate 要明確 unblock；不可偷偷安裝/下載 |

## 4. Flash / heap 算術（Measured partition + arithmetic）

### 4.1 目前 partition table（measured：`firmware/partitions.csv` + boot log）

| Region | Offset | Size (B) | Size (KiB) | Notes |
| --- | ---: | ---: | ---: | --- |
| bootloader + table + gaps | `0x000000`–`0x009000` | 36,864 | 36 | bootloader `0x0`, table `0x8000` |
| `nvs` | `0x009000` | 24,576 | 24 | |
| `otadata` | `0x00F000` | 8,192 | 8 | |
| gap | `0x011000`–`0x020000` | 61,440 | 60 | alignment |
| `app0` | `0x020000` | 5,242,880 | 5,120 | running app; ~942,800 B used |
| `app1` | `0x520000` | 5,242,880 | 5,120 | empty/OTA slot |
| `model` | `0xA20000` | 2,097,152 | 2,048 | TTS model; 359,008 B blob |
| `dict` | `0xC20000` | 262,144 | 256 | 245,180 B dict |
| `meta` | `0xC60000` | 65,536 | 64 | |
| `spare` | `0xC70000` | 3,735,552 | 3,648 | free |
| **total** | `0x1000000` | **16,777,216** | **16,384** | exact 16 MiB |

Check: `0x390000` = 3,735,552 B; `0x200000` = 2,097,152 B; remainder = `0x190000` = 1,638,400 B.

### 4.2 Target options（estimated）

| Option | STT model | Result | Verdict |
| --- | ---: | --- | --- |
| Put STT in `spare` 2 MB | 2,097,152 B | leaves 1,638,400 B; dual OTA preserved | **Feasible arithmetic**; actual model layout must be measured |
| Put STT in `spare` 2.5 MB | 2,621,440 B | leaves 1,114,112 B | Feasible if spare expanded/tight; not yet needed |
| Sacrifice `app1` (5,242,880 B) | any | adds 5,242,880 B; single OTA | Only if actual needs >3.56 MB or app grows; user permits sacrifice but not required for 2 MB |
| Reuse `model` 2 MB for STT | 2,097,152 B | TTS model 359,008 B must move/shrink/be multiplexed | Not viable while TTS coexists unless dual model slots |

### 4.3 Runtime memory（measured baseline）

| Pool | Idle now | During TTS bench | Headroom concern |
| --- | ---: | ---: | --- |
| Internal heap free | 20,124 B | 11,844 B | STT task stacks + I2S RX + VAD + arena need reserve; no STT measurement |
| Internal heap min | 19,304 B | 11,268 B | Worst case may fragment; TTS arena cap 88,000 B already chosen for this reason |
| PSRAM free | 8,298,916 B | 8,300,240 B | 2 MB model weights + STT activations possible, bandwidth untested |
| TTS arena pool | 88,000 B | peak 84,208 B | Shared-arena handoff not designed/tested |

## 5. M0 五個 kill tests 現況

| Kill test | Required | Evidence now | Result |
| --- | --- | --- | --- |
| 1. Gold test set | 200 self-recorded HK daily short sentences + 50 commands + 50 code-switch; consent | Searching repo/Downloads found no such corpus; no recordings; no mic driver | **BLOCKED / FAIL** |
| 2. Partition arithmetic | 16 MB line-by-line; OTA decision | Partition table + arithmetic above; `spare` fits 2 MB; actual model size unknown | **PASS (arithmetic)**; model fit still estimated |
| 3. Heap reserve test | Dummy STT arena in existing firmware; measure heap min | `stage3-m0-heap-probe-2026-12-30.log`：PSRAM 2M+512K ok；internal 64K/16K fail；largest internal 12,288 B | **FAIL** |
| 4. Kernel block benchmark | Representative encoder block on real S3; project RTF | No ESP-DL/PIE components/STT block; proxy `snt_matvec_s8` 32×256: PIE 958.0M MACs/s, PSRAM scalar 29.6M MACs/s (`stage3-m0-heap-probe-2026-12-30.log`) | **BLOCKED (partial proxy only)** |
| 5. Licence ledger | Every data/teacher/code/synthetic row clear or excluded | CV gates + Wenet/MDCC conflicts + teacher output/consent unverified; ToJyutping BSD-2 seen | **BLOCKED / FAIL** |

## 6. Proof of Evidence 表

| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |
| 附件已完整讀取並複製入 repo | 17 files, archive SHA-256 `a204d68d…`; `docs/stt-plan/` | `unzip -l`, `sha256sum`, `cp` | Verified |
| 目前 TTS baseline 運行正常 | boot log; `/api/status` idle; 20,124 B heap; 8,298,916 B PSRAM | `stage2-m1-boot-2026-12-30.log` + live curl | Measured |
| TTS M5 benchmark available | 5 sentences × 5 runs; RTF 0.2762–0.2888; 25/25 scalar=0 | `stage2-m5-summary-2026-12-30.json` | Measured |
| 附件 ADR 0005 仍 Proposed | Attachment text line `Status: Proposed` | `docs/stt-plan/adr/0005-runtime-partition-arena.md` | Verified |
| English code-switch conflict | ADR 0002 Jyutping CTC vs full-plan V1 must recognise English; pre-mortem gate says if English recall <50% V1 scope pure Cantonese | attached ADR 0002 + full-plan + pre-mortem | Verified (document conflict) |
| Reverse lookup not existing | `g2p.c` + `dict.c` functions only Han→Jyutping; manifest dict forward | `firmware/main/g2p.c`, `dict.c`, manifest | Verified |
| Partition spare fits 2 MB | `0x390000` − `0x200000` = `0x190000` = 1,638,400 B | `firmware/partitions.csv`; arithmetic | Measured/Calculated |
| Heap baseline vulnerable | 20,124 B free idle; 11,844/11,268 during bench | live status + M5 summary | Measured |
| No local STT data/model/training runtime | Downloads/Repo search; import probe; no torch/kaggle/esp_ppq | file search + Python probe | Verified |
| M0 kill 1/3/4/5 not passed | 0 gold recordings; dummy probe internal 16K/64K fail; no kernel bench; ledger unresolved | section 5; `docs/stage3-m0-report.md` | Blocked |

## 7. 未解問題（需要 Wed / 資料決定）

1. **English code-switch 的 V1 定義**：要英文單字/詞（word pieces）、字母（grapheme）、mixed Jyutping+English tokens，還是只做 code-switch 命令？CTC 詞表怎樣表示？如無定義，M3 code-switch slice 無法達標。
2. **CV 帳號/下載批准**：是否批准使用合資格帳號接受 Common Voice Cantonese terms 並下載 validated data？不能用未授權鏡像；不可 rehost。
3. **Teacher 使用**：Qwen3-ASR-0.6B 及 SenseVoice 的 licence/output rights；能否使用 4060 生成 pseudo-label；synthetic voice consent 誰擁有？
4. **數據隔離**：WenetSpeech-Yue/MDCC 是否直接排除直至 licence verified？zh-HK 是否排除（written-style）？
5. **錄音 gold set**：誰錄 300 句（200 daily + 50 commands + 50 code-switch），用甚麼 mic、怎樣 consent、儲存在邊？
6. **Mic wiring**：INMP441 是否已經接落 XiaoZhi pins？目前 firmware 只有 reserve header；需要確認 SCK/WS/SD 及供電。
7. **Training 批准**：是否批准安裝 torch/torchaudio 或使用 Kaggle（帳號/quota）？如果唔批准，M1/M2 只能留在 blocked。
8. **Partition/OTA**：是否接受先用 `spare` 放 2 MB STT model，保留雙 OTA？如實際 model >3.56 MB 才提議犧牲 app1（需 supersede ADR 0005）。
9. **Cloud LLM**：M6 用哪個 LLM endpoint/model、誰付 token 費、文字私隱/留存政策、API key 如何儲存？
10. **Mic/VAD 觸發**：M5/V1 用按鈕/Serial/API 觸發錄音還是常開？ADR 0004 寫未經明確啟用不要常開 mic。

## 8. 下一步（按 gate 順序）

1. **先決定 A1/A2/A13/A14**：新增/修改 ADR 定 English code-switch、reverse LM、ADR namespace、接受 partition/arena 方案；不要改 accepted TTS ADR。
2. 取得書面批准後再：
   - 開設/使用合資格 Common Voice 帳號，接受條款，下載 `yue` validated corpus（不可 rehost）。記錄 licence/日期；寫 `docs/stage3-licence-ledger.md`。
   - 安裝凍結版 torch/torchaudio（或批准使用已存在環境）及 Kaggle CLI；先跑 M1 smoke，再決定 M2。
3. 錄 300 句 gold set（需 mic 先驗）；同 consent/manifest；做 speaker/command/code-switch splits。
4. 實作 production `audio_in` I2S RX ring + VAD（INMP441 diagnostic probe 已量到 ws=4/sck=5/sd=6 有信號：RMS 2313）；做 encoder-block microbenchmark（需要 ESP-DL/PIE 或 approved equivalent）。
5. 只有 M0 五個 kill tests 全部 PASS 後才進入 M1。任何 gate fail 立即停該路徑，報告 partial evidence。

## 9. 目前里程碑狀態

| Milestone | 狀態 | 已產出 | 未過 gate / 原因 |
| --- | --- | --- | --- |
| Audit | **完成** | 本文件、`docs/stt-plan/`、AGENTS.md、PIPELINE.md | — |
| M0 | **BLOCKED / partial** | partition arithmetic、label inventory、metrics harness、heap probe、kernel proxy、mic probe | gold set 0/300、heap internal alloc fail、STT kernel block 未跑、licence ledger 未清 |
| M1 | **BLOCKED (data preflight ready)** | CV `yue` 28.0 audit + 10 h leak-free manifest（9,566 clips / 10.0004 h / 107 speakers） | 無 training runtime/批准；依賴 M0 PASS |
| M2 | **BLOCKED** | — | 依賴 M1；無 Kaggle 批准/數據 |
| M3 | **BLOCKED** | — | 無 STT model/gold set；CER 等未量 |
| M4 | **BLOCKED** | — | 無 model；ESP-DL/PIE operator 未 audit |
| M5 | **BLOCKED** | mic diagnostic（ws=4/5/6 RMS 2313） | 無 STT model；production audio_in/VAD/half-duplex 未實作 |
| M6 | **BLOCKED** | — | 無 STT/cloud LLM endpoint；privacy/TLS 未實作 |
