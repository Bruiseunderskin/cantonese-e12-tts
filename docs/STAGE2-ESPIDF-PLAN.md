# Stage 2 ESP-IDF Plan — Cantonese Local TTS (revised)

日期：2026-12-30
狀態：**M0 gate PASS（mean/median compute RTF ~0.29 on real hardware）；Stage 1 speed follow-up 已完成，M1–M5 feature work 暫停等 Wed 決定（2026-12-30）**
已採用：官方 ESP-IDF v6.1 tag `v6.1` (`fff9895c...`)、GCC 15.2.0、Python 3.14.4、`-O2` + per-TU `SNT_NANO_FAST_MATH=1`、`CONFIG_ESP_TASK_WDT_TIMEOUT_S=30`；Astra follow-up 批准清單已套用。
前置：Stage 1 friend-test PASS
相關文件：`GLOSSARY.md`、`docs/adr/0001`–`0005`、`docs/esp32-s3-friend-test-report.md`
外部審計：`memory-bank/plans/2026-12-30-stage2-espidf/research/`

## Stage 1 baseline

- Board：ESP32-S3-N16R8，16 MB flash，8 MB octal PSRAM，rev v0.2；port
  `/dev/cu.usbmodem1101`，MAC `10:20:ba:6f:12:80`。
- Wiring：MAX98357A BCLK=GPIO15、LRC=GPIO16、DIN=GPIO7（XiaoZhi wiring）。
- Gate PASS：`corr 0.985955`、`rms_ratio 1.013893`；host reference `0.987887 / 0.995239`。
- Arena peak：84,208 B；model：front 194,784 B + decoder 164,224 B = 359,008 B。
- Playback-inclusive RTF：1.12–1.14（**唔係** pure compute RTF）。
- Audio：聽得清楚；電音係已知 143,682-param TinyVocos decoder 限制，不是 Stage 1 回歸。
- Blocking：合成／播放 block ESPHome 主 loop 約 3.2–3.4 秒。
- 未量：pure compute RTF、first-audio latency、audio recording、exact board silkscreen。

## 目標、範圍、唔做

- 目標：Chinese text -> on-device G2P -> token IDs -> on-device TTS -> speaker。
- 範圍：架構 + local TTS（on-device G2P、tokenise、TTS 合成、I2S 播放、Serial 控制、
  網站文字輸入、benchmark）。
- 預留（唔實作）：`audio_in`、`vad`、`stt`、`dialogue`。
- 唔做：mic／VAD／STT／cloud LLM 實作；browser tokenisation；QEMU timing 作效能證據；
  未量 compute RTF 就放大 model；估讀音或 model data。
- 每個 milestone M0–M5 都係獨立 gate：**停低、交證據、等 Wed 明確批准**先做下一個。

## 已確認決定（Wed 2026-12-30：「全部照建議」）

| ID | 決定 |
| --- | --- |
| D1 | Stage 2 code 放本 repo `firmware/`；`GLOSSARY.md`、`docs/adr/`、本 plan 入 repo docs。 |
| D2 | Upstream 用 pinned `bootstrap.py` commit `fda16d2e…` stage 入 gitignored `vendor/sanotts/`。本 repo 保持 MIT；Stage 2 firmware 含 upstream files 當 **GPL-3.0** 處理，對外分享 firmware 時提供 source。`snt_kernels_esp32s3.c` 無 SPDX 且唔在 upstream `LICENSE.MIT` 清單：未澄清前當 GPL-3.0；若授權不清就停低問 Wed；唔可以偷偷改用 portable C 當 SIMD 結果。記錄 commit、file hashes、licence 同改動。 |
| D3 | M2 字典 primary source：**ToJyutping 3.3.0（BSD-2-Clause package）**，加 copyright/licence notice + attribution（含 canto.hk credit），記錄來源版本／抽取方法。若 data redistribution rights 不清，fallback `rime-cantonese`（CC-BY-4.0）或停低報告；唔准 AI 造讀音。 |
| D4 | M0 protocol 見 M0 章節：golden row 0 frozen fixture、non-PROF 量 absolute RTF、PROF build 量 9-stage share、N≥5、WiFi on/off 各量、arena rule、IDF pin v6.1.0。 |
| D5 | M0 包 I2S：null-sink run 量 pure compute RTF；I2S run 量 first-audio latency + 聽聲。 |
| D6 | Kill gate：median WiFi-on compute RTF >1.0 即停並優化；0.8–1.0 可以去 M1 但標 borderline、唔准放大 model、先優化。**（Wed 決定，保留；Astra 建議 borderline 停低再問 Wed，未改變 Wed 決定。）** |
| D7 | v1 G2P 嚴格跟 ADR 0001：繁中／粵語口語／標點；英文、數字、簡體 = unknown，log + skip。另做 v1-strict reference 做 M2 parity；現有雙語 host frontend 保持做 Stage 1 demo。 |
| D8 | WiFi：STA 用 gitignored build config（同 Stage 1 secrets pattern）+ fallback AP 有密碼；密碼唔入 log／API／website／git。 |
| D9 | M5 benchmark：前 4 句照 brief，第 5 句用本文所列的 85 漢字句；RTF 用 serial `bench` 量 on-device compute（WiFi + website 開住），website first-audio latency 分開報。 |
| D10 | ESP-IDF pin **official tag v6.1**（commit `fff9895c82d744c7237be8847347bdd1b07c6643`，`~/.espressif/v6.1/esp-idf`），跟 XiaoZhi firmware v2.5.2 嘅 IDF 6.1.0 一致；ESPHome 不再涉入 Stage 2。記錄 submodule state、`xtensa-esp-elf` **15.2.0_20251204**（GCC 15.2.0）、Python **3.14.4**（`idf6.1_py3.14_env`）。Stage 1 report 嘅 v5.5.4 只係歷史 baseline，並列記錄。 |
| D11 | Astra IDF6.1 follow-up checklist（mandatory before M0）：compiler `CONFIG_COMPILER_OPTIMIZATION_PERF=y`（-O2），有效 flags 由 `compile_commands.json` 包括 vendor TU 驗證；`SNT_NANO_FAST_MATH` 只做 runtime target define，唔加 global `-ffast-math`；GCC 15 審核 inline asm 警告／對齊／aliasing，確認 SIMD 實際執行（`macs_simd>0`、`macs_scalar==0`）；native IDF port（serial `snt_par_run`、aligned allocation、`esp_timer_get_time`、無 ESPHome dep）；boot 驗 16MB flash、8MB octal PSRAM、CPU/PSRAM freq、arena 位置；Wi-Fi ON = 成功啟動並關聯 STA 或 AP，記錄 power-save mode，init 失敗該 run invalid；M1+ 用 `driver/i2s_std.h` + 明確 `esp_driver_i2s` dep、新 partition table、首次用 `idf.py flash --all`。 |

## 架構

- **Core 0**：Wi-Fi、website、Serial、G2P、控制、log drain、bench control。
- **Core 1**：TTS 合成 + I2S playback worker；priority 高過 website 但唔可以餓死 Wi-Fi。
- **Layers**：`control`、`normalize`、`g2p`、`tts`、`audio_out`、`bench`。
- **Reserved interfaces**：`audio_in`、`vad`、`stt`、`dialogue` 要有 header／stub + 文件
  定義 ownership、sample-rate agreement、half-duplex exclusion、future arena sharing；
  **唔實作功能**。
- **Queue / ring buffer / backpressure**：queue 有上限；滿就拒新 request 回 busy；
  定義 queue depths、buffer ownership、task affinities、priorities、stack budgets。
- **Log**：non-blocking ring buffer，由 Core 0 drain；唔可以 block audio path；dropped-log counter。
- **Config header**：所有 I2S pins、volume、AP、model／dict 路徑集中一處；預留 mic pins
  註解：WS=GPIO4、SCK=GPIO5、SD=GPIO6。
- **Sample-rate contract（固定）**：model 輸出 24,000 Hz；I2S standard Philips、16-bit、
  mono；DMA 設定沿用 Stage 1 baseline（6 descriptors × 240 frames，除非另行批准）；
  hop 256；唔准任意 resample。`samples = (frames - 1) * hop`。
- **Data partition / version contracts**：model、dictionary、token inventory 分開版本
  number；boot/load 時檢查，唔夾即報錯，唔准靜默 fallback。Model／dict 放獨立 data
  partition；OTA 唔複製 model。M1 要交完整 16 MB partition budget（dual OTA app slots、
  otadata、nvs、data model/dict、metadata/recovery），預留 model 約 2 MB 增長。
- **Memory**：hot buffers 放 internal SRAM；model／dict 留 flash/data partition 或 PSRAM；
  arena 必須係 internal SRAM 連續 block（SIMD weights staging 需要）。量 heap／PSRAM
  before／peak／after、largest free block、stack high-water、arena peak。

## M0 — Pure compute RTF（先做呢步，其他唔郁）

### Scope

- `firmware/` 開 minimal ESP-IDF project（IDF v6.1.0，target esp32s3）。Runtime 由
  `vendor/sanotts/` 提供（pinned bootstrap，未 tracked）；寫自己的 IDF port
  （`snt_par_run` 先用 serial，`snt_now_us=esp_timer_get_time`，`snt_scratch_id=0`）。
- 只行 **ids debug path**；冇 G2P、冇 website。Model/golden 用 repo 現有 Cantonese E12
  blobs + golden row 0；保留 ids path 到永久。
- 先記錄實際 compiler/optimisation flags、CPU 240 MHz、flash/PSRAM、model hashes、
  SIMD 狀態（`macs_simd`／`macs_scalar=0`）。

### Fixture and correctness gate

- 固定 fixture：golden row 0 `cv22-0393421b43`；42 ids、frozen `SANOTTS_R00_DURS`、
  row seed、280 frames、71,424 samples、2.976 s @ 24 kHz。
- Corr／RMS 比較喺 volume／fade／I2S conversion 之前嘅 float PCM。
- 接納門檻：`corr > 0.98` 且 `0.80 < rms_ratio < 1.25`（Stage 1 值：0.985955 /
  1.013893；記錄差額）。數值唔啱嘅 SIMD port 要 fail M0。

### Measurement definitions

- `audio_duration = samples / 24000`。
- `compute_RTF = synthesis_wall_time / audio_duration`。
- `synthesis_wall_time` 由 `snt_nano_synthesize` 前一刻開始，到最後 PCM 產生為止；
  唔包 G2P、log、allocation／setup、playback waits、ring-buffer backpressure；
  **包** scheduling interruption 同 memory contention。
- 兩個 build：
  1. **Non-PROF release build** 量 absolute compute RTF（唯一可用作 pass/fail）。
  2. **`SNT_NANO_PROF=1` build** 只量 9 stage shares：duration；acoustic；decoder
     （embed+stemLN、trunk dw+LN、trunk pw int8、head LN+quant、head int8+spec par、
     ifft、ola+emit+dc）。PROF build 有幾個 % overhead，唔准當 absolute RTF。
- **Null-sink run**：non-blocking PCM sink，量 pure compute RTF；同時用 streaming
  accumulators 計 corr／rms（唔使存 71,424 samples 的 PCM）。
- **I2S run**：BCLK=GPIO15、LRC=GPIO16、DIN=GPIO7，量 first-audio latency + 聽聲；
  唔用嚟計 pure compute RTF。
- First-audio latency 定義：
  - `request-to-first-PCM`：接受 `ids` command 到第一個 non-empty PCM callback。
  - `request-to-first-I2S-write`：接受 command 到第一個 I2S DMA write 開始／完成。
  - audible onset 冇 mic 時只可作 listener observation，寫明限制。
- Arena rule（沿用 Stage 1 pattern）：internal SRAM 16-byte aligned；size =
  largest free internal block − 16,000 B reserve + 16；記錄 `arena_bytes`、
  `arena_peak`、`arena_internal` / SIMD staging 結果。Heap／PSRAM 記錄
  before／at peak／after 同 largest free block。

### Runs and Wi-Fi states

- 每個 condition 先做 ≥1 個 warm-up（唔計數），再 **≥5 個 measured runs**；報
  median／min／max。
- Wi-Fi **on**：STA 連上 Stage 1 AP + DHCP（M0 未有 HTTP server）。
  Wi-Fi **off**：radio stopped。
- 決策指標：**Wi-Fi-on median compute RTF**；Wi-Fi-off 數字分開報。
- 所有 runs 固定：IDF v6.1 tag commit `fff9895c82d744c7237be8847347bdd1b07c6643`、xtensa-esp-elf 15.2.0_20251204（GCC 15.2.0）、Python 3.14.4、CPU 240 MHz、`-O2` + `SNT_NANO_FAST_MATH`、SIMD enabled、
  model hashes、arena rule、fixture seed/durations。

### Exit gate

| Wi-Fi-on median compute RTF | 決定 |
| --- | --- |
| < 0.8 | Pass，可申請去 M1 |
| 0.8–1.0 | Borderline；可去 M1 但唔准放大 model、先優化，marked borderline（Wed D6） |
| > 1.0 | **KILL**：停止，報 per-stage bottleneck（PROF shares）同 runtime／decoder 優化建議；唔開 M1 |

### M0 deliverables（每個 milestone 都要）

- Code changes（`firmware/`）、build／flash／run instructions、raw serial log、
  measurement table、pass/fail against acceptance、known limitations、next gate decision。
- **M0 完即停，等 Wed 批先開 M1。**

## M1 — Architecture skeleton

- ESP-IDF project skeleton、完整 partition table（見架構）、central config header、
  版本檢查。
- Core 0／Core 1 tasks、queue、ring buffer、backpressure、busy errors、non-blocking log
  ring（tags：`[BOOT] [MEM] [G2P] [TTS] [I2S] [WEB] [BENCH] [ERROR]`）。
- Serial parser + 全部指令：`help`、`status`、`mem`、`say`、`g2p`、`ids`、`stop`、
  `bench`、`volume`（0–100）、`wifi status`、`log level`、`reset stats`。
  M1 未有 G2P：`say`／`g2p` 要清楚回「G2P not available until M2」，`ids` 係
  M1 playback path；`bench` 可重跑 M0 fixture。
- Log 要覆蓋：boot、flash/PSRAM、heap/PSRAM free+min、model/dict size+load time、
  Wi-Fi IP（唔印密碼）、input text、Jyutping（M2 起）、token IDs、unknown chars、
  stage timings、audio duration、RTF、first-audio latency、ring buffer level、
  I2S underruns。
- I2S：DMA、獨立 playback writer／task 或 bounded-time writer（`i2s_channel_write`
  可能 block）；ring buffer watermarks；underrun log；sample-rate contract 固定；
  hot buffers internal SRAM。
- `stop` 清 queue；`reset stats` 歸零 counters；`log level` 改 runtime 級別。
- Acceptance：
  - Serial `ids` 播放到聲（audible check by Wed），同時 `stop` 可以停。
  - 播放期間 serial `status` 回覆（目標 <200 ms，記錄 p95），serial command 唔 timeout。
  - 播放期間 Wi-Fi STA 保持連線；Wi-Fi ping 量度（記錄 median／p95／loss，目標 0 loss）。
  - Heap／PSRAM／stack high-water／arena peak 全部量到並 log。
- **M1 完即停，等 Wed 批先開 M2。**

## M2 — On-device G2P

- 先過 licence gate（D3）：ToJyutping 3.3.0 BSD-2-Clause；加入 BSD notice／attribution/
  canto.hk credit；記錄來源版本同抽取方法；授權不清就停低報告或 fallback
  rime-cantonese CC-BY-4.0。
- Host Python tool（例如 `scripts/build_g2p_dict.py`）由 source 可重複產生 compact
  dictionary；格式有 version；sorted Unicode + binary search 或 compact trie。
- 硬性規格：**8,000 字 + 5,000 詞組例外**；完整 serialized artifact（含 indices／
  metadata）**< 256 KB**；phrase longest-match；多音字用最常見讀音 + 詞組例外。
- v1 只支援繁體中文、粵語口語字、標點；英文、數字、簡體 → unknown，log + skip，
  唔估讀音；invalid UTF-8 要報錯／跳過唔可以 crash；unknown code point log。
- Token inventory v1 對照（131 tokens）；token／dict／model version mismatch 即報錯。
- v1-strict reference oracle（唔用現有雙語 host frontend 的數字／英文／簡體行為）；
  fixed sentences 對照 host tokenization：Jyutping、token IDs、unknown chars 一致。
- Serial `g2p <text>` 顯示 Jyutping、token IDs、unknown characters。
- Acceptance：fixed sentences match v1-strict oracle；`serial g2p` 顯示全部欄位；
  dict <256 KB；invalid UTF-8／unknown 唔 crash。
- **M2 完即停，等 Wed 批先開 M3。**

## M3 — Website control plane

- ESP32-hosted mobile-first website；無 CDN／無 internet dependency；所有 assets 內嵌。
- UI：文字輸入、Speak、Stop、G2P preview、Benchmark、Volume；status panels：
  model／dictionary version、heap／PSRAM、RTF、first-audio latency、Jyutping、
  token IDs、unknown characters、timings。
- 精確 API（JSON）：
  - `GET /`（HTML/CSS/JS）
  - `GET /api/status`
  - `POST /api/say`（raw UTF-8 body，bounded；async 回 request id；busy `409`；
    malformed／oversized `400`）
  - `POST /api/g2p`（raw UTF-8；回 Jyutping、token IDs、unknown chars）
  - `POST /api/bench`
  - `POST /api/stop`（queue 滿都要可用）
  - `POST /api/volume`（0–100）
- Browser 只送 raw UTF-8 text，**唔做 tokenisation**；tokenise 一定喺 S3。
- Security：AP 有密碼；STA 用 gitignored config；只限 local network；
  credentials／API key／Wi-Fi password 唔入 log、API response、HTML、git；
  request size limits；browser-origin protections；預設唔 log 完整輸入文字，
  unknown code point 另存統計。
- Acceptance：手機 browser 唔使 internet 都播到 Cantonese；busy 回 409；
  malformed UTF-8 唔 crash；Stop 有效；secrets 唔洩漏；raw text only。
- **M3 完即停，等 Wed 批先開 M4。**

## M4 — Clause streaming + hardening

- Clause scheduler state machine（idle／synth／prefetch／play／cancel／error）；
  按標點分 clause，第一 clause 合成好即播；punctuation-free／oversized input 有界處理。
- PCM ring buffer 接 TTS 同 I2S；log water level；explicit underrun detection + log +
  dropped counters；fade in/out 減 speaker pop。
- `stop` 即時清 active synthesis、pending clauses、PCM ring、queued DMA audio；
  numeric targets（first-audio latency、stop response、control responsiveness）要
  喺測試前經 Wed 批。
- Watchdog／task monitor；卡死可救回；stale playback 檢查。
- Network failure：website-origin pending work 乾淨取消；local serial-initiated
  playback 預設繼續（除非 stop）；狀態顯示喺 website／Serial。
- OTA：16 MB partition budget 定案（dual app slots + data model/dict + metadata/
  recovery）；app rollback 同 model／dict transactional update 分開設計：
  version compatibility、integrity check、atomic activation、fallback、interrupted
  update tests。ESP-IDF app rollback 唔等於 data partition 有 transactional recovery。
- Acceptance：長句第一 clause 快播；stop 清晒；連續播放（soak duration 要定義，
  目標 0 unexpected underrun、0 watchdog reset）；OTA rollback／model-dict update
  中斷測試通過。
- **M4 完即停，等 Wed 批先開 M5。**

## M5 — Benchmark + report

Benchmark sentences（五句 freeze 喺呢度）：

1. `你好`
2. `今日天氣好好，我哋去飲茶。`
3. `港交所想學人哋倫交所。`
4. `我而家測試緊 ESP32-S3 上面嘅廣東話語音合成速度。`
5. `今日係十二月三十號，我想試下喺呢部機上面跑廣東話語音合成，睇下速度夠唔夠快，可唔可以順暢咁講完一段長啲嘅說話，等我知道實際表現同埋仲有咩地方要改善，然後再決定下一步應該點樣做會好啲。`

註：第 4 句含 `ESP32-S3`（英文／數字），按 ADR 0001 v1 會當 unknown，log + skip，
報告要列 unknown characters；第 5 句 85 個漢字（≥80）。

- Protocol：每句 ≥1 warm-up + **≥5 measured runs**；Wi-Fi 連上 + website running
  並有明確 polling workload；CPU／compiler／IDF／model hash／volume／供電條件
  （USB／PSU 電壓）記錄；board identity 驗證。
- 用 serial `bench` 量 on-device compute（唔包 network）；website 路徑另外量
  first-audio latency。
- 報告每句 median／min／max：compute RTF（non-PROF）、playback-inclusive RTF
  （分開）、first-audio latency（request-to-first-PCM、request-to-first-I2S-write）、
  G2P time、synthesis time、audio duration、char/token count、unknown chars、
  heap/PSRAM before/min/after、arena peak、I2S underruns。
- Compare against Stage 1 baseline：只可以同類比（Stage 1 只有 playback-inclusive
  RTF 1.12–1.14；compute RTF 喺 Stage 1 未量）。唔准拎唔同 metric 當 speedup。
- 錄音（external recorder 或 Wed 提供）、raw serial logs、known limitations
  （電音＝known TinyVocos；decoder 放大係 hypothesis，唔係 requirement；
  英文／數字／簡體未支援；STT 未實作）。
- 判決：median compute RTF <0.8 pass；0.8–1.0 borderline；>1.0 fail（同 ADR 0002）。
- **M5 完即停，等 Wed 批先宣佈完成。**

## 風險

- Pure compute RTF 可能 >1；2 MB model 放大會更慢。SIMD kernel 0.185 xRT 係
  header claim，唔係我哋真機結果。
- `snt_kernels_esp32s3.c` 授權未清 → GPL-3.0 義務同 distribution 問題。
- 字典 data provenance／授權；8,000+5,000+<256 KB 要實測。
- PSRAM contention（Wi-Fi + website + TTS）；arena 只可 internal SRAM。
- I2S write block／underrun／brownout；Wi-Fi TX + speaker 大聲供電風險。
- OTA model／dict 分開更新嘅 transaction／rollback 唔等於 app rollback。
- Exact board silkscreen/model 未記錄；需 M0 前確認（或由 Wed 提供）。
- 所有 ADR 只可透過新 ADR／Wed 明確決定先改；唔准靜默改。

## 批准閘

Wed 批准本修訂 plan 先開始 **M0 only**。M0 完交齊 evidence + pass/fail + next gate
decision，等 Wed 批先開 M1。之後每個 milestone 一樣。
