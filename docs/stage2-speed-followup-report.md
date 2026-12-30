# Stage 1 回應速度 follow-up 報告（ESP32-S3 真機）

日期：2026-12-30
範圍：**只量反應速度**；未加 on-device G2P、website、STT。保留 ids debug path。
硬件：ESP32-S3-N16R8（16 MB flash、8 MB octal PSRAM 80 MHz、2 cores、rev v0.2）；
MAX98357A wiring BCLK=GPIO15、LRC=GPIO16、DIN=GPIO7（XiaoZhi wiring，同 Stage 1）。
工具鏈：官方 **ESP-IDF v6.1**（tag `v6.1`，commit
`fff9895c82d744c7237be8847347bdd1b07c6643`），`xtensa-esp-elf`
`esp-15.2.0_20251204`（GCC 15.2.0），Python 3.14.4；`-O2` PERF build、
`SNT_NANO_FAST_MATH=1` per-TU define、無 global `-ffast-math`。

Correctness baseline：M0 golden gate PASS `corr=0.985955`、`rms_ratio=1.013893`、
`arena_peak=84,208 B`、`macs_simd=71,135,936`、`macs_scalar=0`（與 Stage 1 device
gate 一致）。Speed suite 只讀 ids fixtures；每次 synthesis 後都檢查
`macs_scalar==0`，Null/whole（modes 1–4 + PROF）全部 200 次 measured runs 均 `macs_simd>0`、`macs_scalar=0`；mode 5 stream 40 次 requested runs 亦 `arena_peak=84,208`、無 fallback log（stream path 冇額外 log mac counters）。

## 1. Fixtures 同量測定義

Host tokeniser：現有 frozen Cantonese E12 frontend（ToJyutping 3.3.0 readings），
host 產生 token IDs；synthesis 用 **learned duration student**（無 frozen durations），
noise seed 固定 `SANOTTS_R00_SEED=13151026165292221292`。Fixtures：
`docs/evidence/speed-fixtures-2026-12-30.json`。

| ID | 文字 | 字數 | tokens | clauses | audio（device learned duration） |
| --- | --- | ---: | ---: | ---: | ---: |
| s1 | 多謝咁多位 | 5 漢字 | 22 | 1 | 1.5040 s（142 frames, 36,096 samples） |
| s2 | 港交所想學人哋倫交所 | 10 漢字 | 42 | 1 | 2.8160 s（265 frames, 67,584 samples） |
| s3 | 今日天氣好好，我哋去飲茶。 | 11 漢字 + 2 標點 | 48 | 2 | 2.8267 s（266 frames, 67,840 samples） |
| s4 | 今日係十二月三十號，我想試下喺呢部機上面跑廣東話語音合成，睇下速度夠唔夠快，可唔可以順暢咁講完一段長啲嘅說話，等我知道實際表現同埋仲有咩地方要改善，然後再決定下一步應該點樣做會好啲。 | **85 漢字** + 6 標點（full paragraph） | 348 | 6 | 20.8853 s（1,959 frames, 501,248 samples） |

s4 係完整長段落（85 個漢字，91 chars 連標點），clauses 6 段（tokens 39/75/35/67/75/67，
每段 ≤207）。所有句子 1 warm-up + **10 measured runs**（median/min/max 用 10 次）。

定義（全部 `esp_timer` 微秒）：

- **Token IDs received → synthesis start (`to_synth_us`)**：ids ready timestamp 到
  `snt_nano_synthesize()` call 前一刻。
- **Pure compute**：null-sink run，包住 `snt_nano_synthesize()` 外部 wall time；
  **唔包** G2P、log、arena pool setup、I2S playback、ring backpressure；
  **包** WiFi/API scheduling 同 memory contention。Callback 只做 RMS/count，唔讀 reference PCM。
- **compute_rtf** = compute wall / audio duration。決定性數字用 **non-PROF build**。
- **first_pcm_us**：ids ready → 第一個 non-empty PCM callback。
- **I2S whole**：callback 直接寫 I2S DMA（6×240 frames）；`first_i2s_start_us` =
  ids ready → 第一次 `i2s_channel_write()` start；`playback_finish_us` = ids ready →
  synth 返回後再等 60 ms DMA drain 完成（audible end estimate）。
- **Clause streaming**：Core1 producer task 按 clause 合成，經 6,144 samples
  （256 ms, 12 KiB）internal PCM ring 交給 Core1 priority 7 player task 寫 I2S；
  `playback_finish_us` 同樣包 60 ms DMA drain；`underruns` 係 playback 開始後
  ring 空了 10 ms 仍未有下一個 clause data 嘅次數。
- **PROF build**：獨立 `-DSNT_NANO_PROF=1` build；每個 measured run 讀 9-stage table；
  只用 shares 同相對 stage 時間，不用其 absolute RTF 做 pass/fail。
- **WiFi/API on**：STA associated + DHCP + `WIFI_PS_NONE`，加一個量測用 minimal
  HTTP `GET /status` endpoint（port 80，**唔係** M3 website），host 每 200 ms poll 一次
  （timeout 0.5 s）。**off**：同 binary 靜態佈局、WiFi 從未 init、API 從未 start
  （volatile-zero guard 保留 WiFi/API code linkage；binary 841,392 B vs mode1 841,488 B）。

全部 mode 都係 **10 measured runs + 1 warm-up**，median/min/max 如下。

## 2. Pure compute 時間（Core 1, WiFi+API on）— 主要結果

Mode 1（`null`, Core 1, WiFi+API on）。Raw log：
`docs/evidence/stage2-speed-mode1-null-c1-api-2026-12-30.log`。

| Sentence | tokens | audio_s | **compute median s (min–max)** | **compute RTF median (min–max)** | first PCM ready ms (min–max) | to_synth_start µs | arena_peak B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| s1 多謝咁多位 | 22 | 1.5040 | **0.4437** (0.4394–0.4460) | **0.2949** (0.2921–0.2965) | 174.2 (169.4–175.0) | 93.5 | 76,528 |
| s2 港交所想學人哋倫交所 | 42 | 2.8160 | **0.8171** (0.8111–0.8228) | **0.2902** (0.2880–0.2922) | 184.5 (179.5–185.0) | 94.0 | 84,208 |
| s3 今日天氣好好，我哋去飲茶。 | 48 | 2.8267 | **0.8253** (0.8208–0.8319) | **0.2920** (0.2904–0.2943) | 186.8 (183.3–187.9) | 94.0 | 84,208 |
| s4 full paragraph | 348 | 20.8853 | **6.0070** (5.9750–6.0430) | **0.2876** (0.2861–0.2893) | 256.0 (253.0–261.6) | 94.0 | 84,208 |

- **四句全部 compute RTF 0.288–0.295，遠低於 0.8（PASS）**。
- 純 compute 每秒 audio 約 3.4 s（RTF ~0.29）；s4 完整段落 20.885 s 音頻只需約 6.007 s 計算。
- First PCM ready 179–261 ms：短句 s1 ~174 ms，長段落 s4 ~256 ms（lookahead/context 較長）。
- Token IDs received → synthesis start 只有 ~94 µs（persistent arena pool 已 allocate）。
- 全部 run：`macs_simd > 0`、`macs_scalar=0`、`arena_internal=1`。
- 註：之前 M0 golden-row bench 的 RTF 0.3339 係在 callback 內同時 stream-compare 285 KB
  reference PCM；今次 speed follow-up callback 唔讀 reference，所以係真正 compute 時間。

## 3. Stage timing breakdown（PROF build，WiFi+API on，Core 1）

Mode prof：`-DM0_PROF=1`，10 measured runs per sentence；raw log：
`docs/evidence/stage2-speed-prof-stages-2026-12-30.log`。
每格係 median µs（10 次 median），括號 share。

| Stage | s1 | s2 | s3 | s4 |
| --- | ---: | ---: | ---: | ---: |
| duration | 6.7 (1.5%) | 10.9 (1.4%) | 12.2 (1.5%) | 81.6 (1.4%) |
| acoustic | 91.7 (21.2%) | 172.2 (21.5%) | 177.6 (22.0%) | 1,312.8 (22.0%) |
| embed+stemLN | 37.6 (8.7%) | 65.0 (8.1%) | 64.4 (8.0%) | 497.8 (8.4%) |
| trunk dw+LN | 23.6 (5.5%) | 45.6 (5.7%) | 44.6 (5.5%) | 329.9 (5.5%) |
| trunk pw int8 | 42.4 (9.8%) | 80.4 (10.1%) | 80.2 (9.9%) | 592.4 (9.9%) |
| head LN+quant | 2.6 (0.6%) | 4.8 (0.6%) | 5.0 (0.6%) | 35.6 (0.6%) |
| head int8+spec par | 99.2 (22.9%) | 183.1 (22.9%) | 184.6 (22.8%) | 1,355.7 (22.8%) |
| ifft | 80.0 (18.5%) | 150.4 (18.8%) | 152.6 (18.9%) | 1,114.8 (18.7%) |
| ola+emit+dc | 45.5 (10.5%) | 85.5 (10.7%) | 86.0 (10.6%) | 628.4 (10.6%) |
| **decoder total** | **332.0 (76.8%)** | **615.9 (77.0%)** | **618.5 (76.5%)** | **4,555.0 (76.5%)** |
| **TOTAL(profiled)** | **432.4** | **800.0** | **808.3** | **5,954.6** |

Per-stage min/max（10 runs，µs）：

| Stage | s1 min–max | s2 min–max | s3 min–max | s4 min–max |
| --- | ---: | ---: | ---: | ---: |
| duration | 6,646–9,788 | 10,914–12,996 | 12,203–14,413 | 81,458–87,053 |
| acoustic | 90,828–96,260 | 170,377–176,499 | 174,047–180,069 | 1,301,982–1,322,906 |
| decoder total | 325,220–336,535 | 607,014–623,968 | 605,823–622,885 | 4,544,114–4,570,685 |
| TOTAL(profiled) | 422,699–434,445 | 788,731–805,271 | 792,204–813,200 | 5,941,249–5,973,708 |

**Bottleneck**：decoder 佔 76.5–77.0%；acoustic 21.2–22.0%；duration 只 1.4–1.5%。
Decoder 內部最大：`head int8+spec par` 22.8–22.9%、`ifft` 18.5–18.9%、
`ola+emit+dc` 10.5–10.7%、`trunk pw int8` 9.8–10.1%、`embed+stemLN` 8.0–8.7%、
`trunk dw+LN` 5.5–5.7%、`head LN+quant` 0.6%。

## 4. Wi-Fi/API on/off 同 Core pinning

| Condition | s1 compute s / RTF / first PCM | s2 | s3 | s4 | API poll loss |
| --- | --- | --- | --- | --- | ---: |
| Core1, WiFi+API on (mode 1) | 0.4437 s / 0.2949 / 174.2 ms | 0.8171 / 0.2902 / 184.5 ms | 0.8253 / 0.2920 / 186.8 ms | 6.0070 / 0.2876 / 256.0 ms | 3.44% |
| Core0, WiFi+API on (mode 2) | 0.4407 s / 0.2930 / 172.4 ms | 0.8121 / 0.2884 / 184.0 ms | 0.8197 / 0.2900 / 185.1 ms | 5.9708 / 0.2859 / 257.7 ms | **87.69%** |
| Core1, WiFi/API off (mode 3) | 0.4318 s / 0.2871 / 169.1 ms | 0.7979 / 0.2834 / 179.3 ms | 0.8052 / 0.2849 / 181.4 ms | 5.8984 / 0.2824 / 252.6 ms | N/A |

- **Wi-Fi/API effect**：WiFi+API on 比 off 慢 **1.8–2.7%**（RTF +0.005–0.008），
  first PCM 多 **4.7–5.3 ms**；API active polling 有少量 timeout（見下）。無 crash。
- **Core 0 vs Core 1**：pure compute 幾乎一樣（Core0 反而快 ~0.6%，因為 API task 被餓死、
  network contention 減少），但 **API availability 崩潰**：Core0 TTS priority 5 連續運算
  （s4 6 s）會餓死 Core0 嘅 HTTP/API task priority 3；Core1 pinning 令 poll loss 由
  **87.69% 降到 3.44%**。因此 **TTS 必須 pin Core 1**，Core 0 留控制面。
- Anchor check：mode 3 同 mode 1 boot heap 完全相同（internal free 235,948、largest
  172,032），binary size 841,392 vs 841,488；只係 runtime 冇 init WiFi/API。

## 5. I2S playback（whole utterance）同 clause streaming

I2S config：BCLK=15、LRC=16、DOUT=7、24 kHz、16-bit mono、DMA 6×240 frames；
volume 0.30（mode 4 final + mode 5）。Whole-mode raw log：
`docs/evidence/stage2-speed-mode4-i2s-whole-api-2026-12-30.log`；
clause-mode raw log：
`docs/evidence/stage2-speed-mode5-i2s-clause-api-2026-12-30.log`。

| Mode / Sentence | clauses | tokens | audio_s | first PCM ms | first I2S write start ms (min–max) | playback finish s (min–max) | playback RTF | underruns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| whole s1 | 1 | 22 | 1.5040 | 169.7 | 169.9 (169.7–175.2) | 1.6880 (1.6870–1.6880) | 1.0821 | — |
| whole s2 | 1 | 42 | 2.8160 | 183.5 | 183.7 (179.9–186.2) | 3.1370 (3.1360–3.1480) | 1.0925 | — |
| whole s3 | 2 | 48 | 2.8267 | 183.3 | 183.5 (182.0–188.4) | 3.1580 (3.1470–3.1680) | 1.0958 | — |
| whole s4 | 6 | 348 | 20.8853 | 258.3 | 258.5 (255.2–262.1) | 23.1175 (23.0970–23.1480) | 1.1040 | — |
| clause s1 | 1 | 22 | 1.5040 | 173.9 | 174.0 (169.9–175.8) | 1.6880 (1.6869–1.6880) | 1.1223 | 0 |
| clause s2 | 1 | 42 | 2.8160 | 181.4 | 181.6 (179.9–185.0) | 3.0079 (3.0069–3.0085) | 1.0682 | 0 |
| clause s3 | 2 | 50 | 3.0613 | 178.8 | 178.9 (174.9–182.1) | 3.2574 (3.2480–3.2580) | 1.0640 | 0 |
| clause s4 | 6 | 358 | 22.3360 | 184.8 | 184.9 (181.1–185.5) | 22.5280 (22.5258–22.5287) | 1.0086 | 0 |

- Whole-mode first PCM → first I2S write start 只差 ~0.23 ms（callback 直接寫 DMA）。
- **Clause streaming first sound**：s3 178.9 ms vs whole 183.5 ms（快 4.6 ms）；
  s4 **184.9 ms vs whole 258.5 ms（快 73.6 ms，-28%）**；s1/s2 單 clause 相若（~1–4 ms overhead）。
- Clause streaming 每 clause 各自有 `<bos>/<eos>`，所以 s3 tokens 50 vs 48（audio +0.235 s）、
  s4 tokens 358 vs 348（audio +1.451 s）。儘管 audio 長咗，s4 總 playback finish 仍由
  whole 23.118 s 降到 clause 22.528 s（快 0.590 s）；playback RTF 1.104 → **1.009**。
- **Can clause streaming hide synthesis time?** 可以：RTF ~0.29，synthesis 遠快過
  realtime；clause-mode `playback_finish − audio` 只有 ~0.19 s（first audio + DMA drain），
  s4 6.007 s pure compute 完全被 playback overlap 隱藏；whole-mode callback 直接阻塞
  I2S 導致 finish − audio ~2.24 s（s4）。所有 clause runs **underruns=0**。
- Whole-mode playback RTF 1.08–1.10 同 Stage 1 的 playback-inclusive RTF 1.12–1.14 同類
  （Stage 1 包含 ESPHome/API overhead）；**唔可以**用 playback RTF 當 compute RTF。

## 6. API /status 量測（量測用 minimal endpoint，非 M3 website）

Host poller 每 200 ms 一個新 TCP connection GET `/status`，timeout 0.5 s；
summary：`docs/evidence/stage2-speed-api-summary.json`。

| Run state | total polls | ok | fail | loss | median ok ms | p95 ms | max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| mode1 Core1 null WiFi+API | 291 | 281 | 10 | 3.44% | 40.5 | 318.1 | 729.1 |
| mode2 Core0 null WiFi+API | 130 | 16 | 114 | **87.69%** | 189.7 | 307.3 | 669.4 |
| PROF Core1 null WiFi+API | 340 | 333 | 7 | 2.06% | 30.3 | 141.3 | 559.3 |
| mode4 Core1 I2S whole | 1,304 | 1,300 | 4 | 0.31% | 27.3 | 196.2 | 571.5 |
| mode5 Core1 I2S clause | 1,287 | 1,275 | 12 | 0.93% | 29.6 | 151.9 | 636.8 |

- Core1 + I2S/clause playback 時 API loss <1%，median 27–30 ms；Core0 時 87.69% loss。
- 少量 timeout 多數出現在長段落 compute 期間（Core1 仍偶爾爭 memory bus/WiFi interrupt）；
  只係量測 endpoint，唔係 M3 website 嘅 SLO。

## 7. Heap / PSRAM / arena

全部 run persistent arena pool held；runtime `snt_nano_synthesize()` 内部唔再 malloc
（heap before/peak/after 相同）；`arena_peak` 係 runtime bump high-water。
`internal_min` 係 boot 以來 minimum free watermark。

| State | internal free | internal largest | internal min | PSRAM free | arena bytes / peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| Boot（mode1/2/3/5） | 235,948 | 172,032 | 235,876 | 8,386,192 | — |
| mode1 pool alloc（after WiFi, before API/tasks） | 58,696 | 31,744 | — | — | **98,704** / — |
| mode1 run（WiFi+API, Core1） | 55,400 | 17,408 | 37,764 | 8,318,872 → 8,315,572 | 98,704 / 84,208（s1 76,528） |
| mode2 run（WiFi+API, Core0） | 55,400 → 54,840 | 17,408 | 37,584 | 8,318,860 → 8,308,892 | 98,704 / 84,208 |
| mode3 anchored（off, no WiFi init） pool alloc | 80,032 | 17,408 | 62,516 | 8,386,192 | **156,048** / 84,208 |
| mode4 I2S whole（WiFi+API） | 50,492 | 17,408 | 36,228 | 8,317,612 → 8,315,300 | 98,704 / 84,208 |
| mode5 I2S clause（WiFi+API） | 33,932 | 15,360 | 33,092 | 8,317,612 → 8,315,300 | 98,704 / 84,208；ring 12,288 |

- mode1 Arena pool size 98,704 B = largest 114,688 − 16,000 reserve + 16；
  runtime peak 84,208 B（s1 76,528），全部 `arena_internal=1`、`macs_scalar=0`。
- mode5 額外 12,288 B internal PCM ring；free 33,932 B、largest 15,360 B，仍然成功。
- PSRAM 只用於 WiFi/LwIP pool/API sockets；audio/arena 全部 internal SRAM。
  細量 PSRAM free 下降（~3 KB）來自 host 每次新建 TCP connection 嘅 socket churn。

## 8. 回答問題

1. **每句 pure compute 幾秒？**（median，WiFi+API on Core1）
   s1 **0.444 s**、s2 **0.817 s**、s3 **0.825 s**、s4 **6.007 s**。
2. **First sound 幾時？**
   Pure compute first PCM ready：s1 174 ms、s2 185 ms、s3 187 ms、s4 256 ms。
   實際 I2S first write：whole s1 170 ms、s2 184 ms、s3 183 ms、s4 259 ms；
   clause streaming s1 174 ms、s2 182 ms、s3 179 ms、s4 **185 ms**。
   （DMA/analog audible onset 未用 mic 錄；listener 確認聲音正常。）
3. **Compute RTF 邊界？** 全部 **< 0.8**（0.2876–0.2949）→ **PASS**。
4. **Bottleneck 係邊個？** **Decoder**（`head int8+spec` 22.8%、`ifft` 18.7%、
   `ola+emit+dc` 10.6% 等合計 76.5–77.0%）；acoustic 21–22%；duration 1.4–1.5%。
5. **Wi-Fi/API 有冇影響？** 有少少：compute 慢 ~1.8–2.7%，first PCM +4.7–5.3 ms；
   API poll loss ~0.3–3.4%（Core1）。**Core0 會令 API 餓死（87.7% loss）**。
6. **Core 1 pinning 有冇幫助？** 對 compute 幾乎無（Core0 反而 ~0.6% 快，因為 API 被餓死），
   但對控制面/API availability **決定性**（loss 87.7% → 3.4% / <1% during playback）。
   保留 Core1 TTS、Core0 control。
7. **Clause streaming 可唔可以隱藏 synthesis 時間？** 可以：s4 pure compute 6.0 s
   完全 overlap；playback finish = audio + ~0.19 s；first sound 由 259 ms 降至 185 ms
   （-74 ms）；所有 underruns=0。代價係每 clause 加 bos/eos，s4 audio 由 20.885 s
   變 22.336 s（+1.45 s）。
8. **如果 model 長到 ~2 MB，projected RTF？**（projection，未砌 2 MB 實機）
   現時 model 359,008 B（front 194,784 B + decoder 164,224 B）。2 MB = 2,000,000 B
   → **5.57×**（2 MiB → 5.84×）。
   - 線性全 stage scaling（假設 RTF ∝ parameters）：RTF ≈ 0.2876–0.2949 × 5.57 =
     **1.60–1.64**（2 MiB **1.68–1.72**）→ **>1.0 fail**。
   - 只有 weight-dependent stage 隨 model 長，iFFT + OLA（共 ~29.3%）固定：
     multiplier = 0.293 + 0.707×5.57 = 4.23 → RTF ≈ **1.22–1.25** → 仍然 **>1.0 fail**。
   - 若 front/acoustic 不變、decoder 獨自撐到總 2 MB（decoder 164 KB→1,805 KB = 11.0×）：
     RTF ≈ 0.2876 × (0.528 + 0.472×11.0) = **1.65** → fail。
   - 維持 RTF < 0.8 嘅 budget：all-stage linear 最多 ~2.78×（~1.0 MB）；
     固定 iFFT/OLA 下 weight-dependent 最多 ~3.52×（total ~1.26 MB）；
     decoder-only weight-dependent 最多 ~4.7×（decoder ~0.78 MB、total ~0.98 MB）。
   **結論：2 MB model 以現時 runtime 會超 RTF budget；唔好直接放大到 2 MB。**
9. **Recommendation**：**proceed with ESP-IDF architecture**（RTF 0.29 已 pass、
   Core1 分工+clause streaming 有效），**唔好**將 decoder 直接放大到 2 MB；
   如要改善音質，先做 runtime optimisation（decoder/head/iFFT 合共 77%），
   或將 decoder 控制在大約 ≤0.78 MB / total ≤~1.0–1.26 MB 內（projected）。

## 9. PyroArts / 重造輪子檢查

- 搜尋 web、GitHub users/repos API：**冇公開嘅 PyroArts speech/TTS/ESP32 repo 或產品**
  （GitHub API users=0、repos=0；search 只見同名 VFX studio `pyroarts-sfx.com` 同無關語音）。
- 公開 Cantonese TTS 方案全部係 PC/server-class：`cantonese.dev`（0.6B GGUF）、
  `typangaa/canto-tts`（0.1B MOSS-TTS-Nano ONNX CPU Python SDK）、
  `koelony/koel-tts-pica`（1.7B Qwen3-TTS）、`JyutVoice`（CosyVoice2）、
  `quantrpeter/cantonese-text-to-speech`（OmniVoice）；ESP32-S3 Cantonese 專案
  （如 `KenAir/hey-muse-175c-hk`）係 gadget/cloud SDK，唔係 self-contained on-device model。
- 結論：冇可以直接 drop-in 取代現有 custom int8 runtime 嘅現成 on-device Cantonese
  TTS 方案；G2P 層我哋可以重用 ToJyutping（BSD-2，Stage 2 M2 先用），唔需要重造字典。
  如果 PyroArts 係一個私人/未公開連結，請提供，我可以再審。

## 10. Raw evidence 同重現

- Fixtures：`docs/evidence/speed-fixtures-2026-12-30.json`
- Mode 1（null Core1 WiFi+API）：`docs/evidence/stage2-speed-mode1-null-c1-api-2026-12-30.log`、
  `...-mode1-api-poll-2026-12-30.log`
- Mode 2（null Core0 WiFi+API）：`...-mode2-null-c0-api-2026-12-30.log`、`...-mode2-api-poll-...`
- Mode 3（null Core1 WiFi/API off anchored）：`...-mode3-null-c1-wifi-off-2026-12-30.log`
- Mode 4（I2S whole，volume 0.30）：`...-mode4-i2s-whole-api-2026-12-30.log`、`...-mode4-api-poll-...`
- Mode 5（I2S clause streaming，volume 0.30）：`...-mode5-i2s-clause-api-2026-12-30.log`、`...-mode5-api-poll-...`
- PROF：`...-speed-prof-stages-2026-12-30.log`、`...-speed-prof-api-poll-2026-12-30.log`
- 分析：`scripts/analyze_speed_log.py`、`scripts/analyze_api_poll.py`；summary JSON 同 log 同名
  `stage2-speed-*-summary.json`、`stage2-speed-api-summary.json`
- Build/flash/run：見 `firmware/README.md`「Speed follow-up」; 所有 commands 已實際執行。

## 11. Known limitations

- 冇 mic 錄音量 audible onset / clipping；只確認 I2S write rc=0、無錯誤、listener 聽到聲。
- API 係量測專用 minimal `GET /status`（port 80），未係 M3 website；WiFi/API off
  binary static layout 近似 mode1（binary 841,392 vs 841,488 B），但 off 時 pool 較大
  因為冇 WiFi/API 已分配 heap。
- 句子均由 host tokenise（on-device G2P 未做）；learned duration student；noise seed
  固定 `SANOTTS_R00_SEED`（同 Stage 1 `say` 一致）；每個 sentence 1 warm-up + 10 measured。
- Clause mode 每 clause 用獨立 bos/eos，s4 audio 比 whole 長 1.45 s；呢個係設計差異，
  已分開報 audio_s 同 playback finish。
- PROF stage timer 有輕微 overhead；absolute RTF 只取 non-PROF build。
- 長時間 API polling（每次新 TCP connection）造成少量 PSRAM/socket churn；係量測
  workload 特性，唔等於 M3 正式 API。
- M0 之前報告嘅 RTF 0.3339 包含 callback 內 reference PCM compare；今次純 compute
  0.288–0.295。兩者都係真機、同一 runtime，只係量度定義唔同。
