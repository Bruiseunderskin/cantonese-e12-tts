# Stage 2 M1–M5 報告（ESP32-S3 真機）

日期：2026-12-30
範圍：Stage 2 **M1–M5 全部**（on-device G2P、Core0/Core1 完整韌體、Serial/API/手機網站、clause streaming、加固、benchmark）。
平台：ESP32-S3-N16R8（16 MB flash、8 MB octal PSRAM 80 MHz、2 cores、rev v0.2）；MAX98357A BCLK=GPIO15、LRC=GPIO16、DIN=GPIO7。
工具鏈：官方 **ESP-IDF v6.1**（tag `v6.1`，commit `fff9895c82d744c7237be8847347bdd1b07c6643`），GCC 15.2.0、Python 3.14.4；`-O2` PERF build、`SNT_NANO_FAST_MATH=1` per-TU。
預設音量：**0.30（30%）**（跟 Wed 之前「0.75 太大聲」回饋）。所有結果來自真機，無 QEMU 計時。

## 0. 閘門總表

| Milestone | 閘門 | 結果 | 證據 |
| --- | --- | --- | --- |
| M1 | 完整 Stage 2 app 取代 speed-only app；基礎模組、heap/PSRAM、Serial、穩定開機 | **PASS** | `docs/evidence/stage2-m1-boot-2026-12-30.log`、`stage2-m1-serial-commands-2026-12-30.log` |
| M2 | On-device G2P 冇 browser tokenise；字典 <256 KB；固定句 + oracle parity；unknown 跳過唔崩 | **PASS** | `stage2-m2-g2p-parity-*.json`、`release/g2p-dict-v1/`、`docs/adr/0001-on-device-g2p.md` |
| M3 | Serial 指令 + HTTP API + 手機網站；busy/400/409/403；secret 唔漏 | **PASS** | `stage2-m3-api-tests-2026-12-30.log`、`stage2-m3-web-mobile-2026-12-30.png` |
| M4 | Clause streaming、fade/underrun/stop、malformed input、WiFi 失敗/恢復、meta、watchdog 檢查 | **PASS（有明確限制，見 §5）** | `stage2-m4-*.log/json` |
| M5 | 5 固定句 × 5 次 on-device G2P + pure-compute benchmark（WiFi/API 開住）；報告及原始 log | **PASS** | `stage2-m5-bench-serial-2026-12-30.log`、`stage2-m5-summary-2026-12-30.json` |

## 1. 實作總覽（Core0 / Core1）

- **Core0（control）**：WiFi STA/AP fallback、Serial USB-Serial/JTAG、ESP HTTP server、網頁、G2P、request queue、stats、log drainer。`app_main` 主循環只做 control tick + serial line parser，唔做 TTS。
- **Core1（TTS / audio）**：TTS task（priority 6, stack 8192, `tts.c`）由 clause queue 讀 job，呼叫 `snt_nano_synthesize()`，經 SINGLE producer 寫 internal PCM ring（10,240 samples / 427 ms, 20,480 B）；I2S player task（priority 7, stack 3584, `audio_out.c`）讀 ring、做 0.30 volume、480-sample fade in/out、寫 6×240-frame DMA，量 underrun。
- **Persistent internal arena**：WiFi 連上後、其他 task/HTTP 之前分配，最終固定 **88,000 B**（87,xxx runtime peak 84,208 B，內部 SRAM；`internal=1`、`scalar=0`）。原本 greedy `largest-16000+16` 會食到 98,704 B 令 bench task 8,192 B stack 分配到失敗；加 88,000 B 上限後 free heap 回到 ~20 KB，bench 成功。
- **資料 partition**：`model` @0xA20000（2 MB，model front 194,784 + decoder 164,224，版本/SHA-256 驗證）、`dict` @0xC20000（256 KB，header/version/SHA-256 驗證）、`meta` @0xC60000（64 KB，model/dict version + dict SHA prefix）、`spare` @0xC70000 保留。App 雙 OTA slot（app0 @0x20000 / app1 @0x520000，各 5 MB）。
- **保留介面**：`main/audio_in/`、`vad/`、`stt/`、`dialogue/` 只有 header + `*_reserve_only()`；今個 stage 冇 mic/STT/VAD/cloud LLM。

### Boot 關鍵數字（真機）

- boot heap_free 234,128 B / largest 172,032 B；PSRAM 8,388,608 B。
- 模型 load 25,009 µs；dict load 16,950 µs（SHA-256 OK）；`meta match=1`。
- `arena_pool bytes=88000 internal=1 free_after=67372`；`pcm_ring bytes=20480 free_internal=46888`。
- WiFi STA `192.168.128.120`，power_save=0；`boot complete heap_free=22968 heap_min=22968 psram_free=8312548`；serial driver=1。
- 無編譯 warning 變成 error；build `cantonese-e12-s3.bin` 約 943 KB（小於 5 MB app slot）。

## 2. M1 / M3 — Serial 及 API / 手機網站

### Serial 指令（`USB-Serial/JTAG`, 115200, prompt `>`）

`help`、`status`、`mem`、`say <text>`、`g2p <text>`、`ids <id,id,...>`、`stop`、`volume [0-100]`、`bench`、`reset`、`version`、`model`、`log level <error|warn|info|debug|none>`、`wifi status|off`。

- `ids` debug path 保留：`ids 1,15,60,84,4,2` → 6 tokens、12,032 samples（0.5013 s）、first_audio 102 ms、playback 660 ms、`underruns=0`。
- `say 今日天氣好好，我哋去飲茶。` → clauses 2、tokens 50、audio 3.104 s、first_audio 177 ms、playback 3.299 s、`underruns=0`。
- `g2p` 輸出完整 Jyutping、ids（長行自動續行）、unknown；直接 print 唔經 256-byte log ring，所以長句唔會截斷。
- Serial malformed UTF-8（raw `say \xff\xfe`）→ `[TTS] invalid input (UTF-8/empty/length)`，冇 crash。
- `volume 30` 後確認 `volume=30`；`log level` 可調；`reset` reset stats；`wifi status/off` 唔印 secret。

### HTTP API（port 80，`docs/evidence/stage2-m3-api-tests-2026-12-30.log`）

| Route | 行為 | 驗證 |
| --- | --- | --- |
| `GET /` | 內嵌 5,653 B mobile HTML/CSS/JS，`Cache-Control: no-store`、`X-Content-Type-Options: nosniff`；零外部 script/asset，零 browser tokenization | HTTP 200 |
| `GET /api/status` | JSON：state/busy/queue/ring/volume/model/dict/heap/PSRAM/wifi/stats/bench | HTTP 200，無 secret |
| `POST /api/say` | raw UTF-8 text/plain body，上限 512 B；返回 request_id/clauses/tokens/unknown | 200；busy → **409**；invalid/empty/oversize → **400** |
| `POST /api/g2p` | raw UTF-8 text → jyutping/ids/unknown | 200；invalid UTF-8/empty → **400** |
| `POST /api/bench` | 開始异步 benchmark（5×5） | 200；busy → **409** |
| `POST /api/stop` | 即時 cancel TTS/播放（同 bench cancel） | 200 |
| `POST /api/volume` | body `"35"` 或 `{"volume":35}`，0–100 | 200；200 → **400** |

- Cross-origin POST（`Origin: http://evil.example`）→ **403 `origin`**；Origin 必須同 `Host` 完全一致（防 CSRF）；冇 Origin（curl/嵌入式）允許。
- Busy 期間 `POST /api/say` → 409；clause queue 未滿但 active request/audio 未完都當 busy，防重疊播放。
- 手機網站已在 Chromium 以 390×844 mobile viewport 實測：載入、`G2P preview` 按鈕呼叫 `/api/g2p`、顯示 Jyutping/ids/status、volume slider 同步由 status 回到 30%。截圖：`docs/evidence/stage2-m3-web-mobile-2026-12-30.png`。
- Secret 掃描：`esp32-s3/secrets.yaml` 內所有 secret 值掃 `docs/evidence/`、`firmware/main/*.c`、網站 HTML → **0 hits**；serial log 唔含 SSID/password；`secrets_wifi.h` / `secrets.yaml` gitignore 確認。

## 3. M2 — On-device G2P 及「通用」字典範圍

### 字典規格（最終版，2026-12-30 按 Wed 要求擴充）

- **8,000 繁體中文字** + **7,000 詞組例外**（全部 7,000 都係真正例外：詞組讀音 ≠ 逐字默認讀音），1,891 syllables，**245,180 B**（<256 KB partition，headroom 16,964 B；soft guard 252 KiB）。
- SHA-256：`9e54371d9a4d17e0ad6951a1ea4aeec5bbf51d71857de5dc3402a837a0ec10d1`；格式 header 128 B + aligned sections；由 ToJyutping 3.3.0（BSD-2-Clause；`firmware/main/third_party/ToJyutping-3.3.0-LICENSE.txt`）產生；manifest：`release/g2p-dict-v1/manifest.json`。
- 支援：繁體中文、Cantonese 口語字、標點（，。？！；：、,.?!;:）；`unknown` 規則：英文、數字、簡體、其他不在字典嘅字 → log + skip，**唔估讀音**（唔會估錯讀）。`SPACE`/括號等 ignored。
- 今次擴充：phrases 5,000 → 7,000（+2,000，主要補齊通用中文高頻多音詞組如「什麼／這些／社會／認為／時間」等），bytes 193,768 → 245,180（+51,412 B），syllables 1,796 → 1,891；字數維持 8,000。ADR 0001 已按 Wed 要求更新並註明日期。
- On-device：`dict_load()` mmap partition、validate magic/version/counts/bounds、PSA SHA-256 payload；`g2p_tokenize()` 最長 6-char phrase 先行 binary search、再 char binary search、4-token syllable 展開；decode scratch 用 PSRAM，避免 HTTP stack overflow（debug 時發現長 API 句子在 HTTP stack 4 KB 上 g2p 4 KB stack arrays 會 crash；已修）。

### Parity（host oracle `scripts/g2p_reference.py` vs 真機）

`docs/evidence/stage2-m2-g2p-parity-device-2026-12-30.json`（oracle 版本 `...-oracle...json`）：**all_match=true**

| 句子 | tokens（含 bos/eos） | unknown | 結果 |
| --- | ---: | ---: | --- |
| 多謝咁多位 | 22 | 0 | **MATCH**（ids + Jyutping） |
| 港交所想學人哋倫交所 | 42 | 0 | **MATCH** |
| 今日天氣好好，我哋去飲茶。 | 48 | 0 | **MATCH** |
| 我而家測試緊 ESP32-S3 上面嘅廣東話語音合成速度。 | 75 | 8 | **MATCH**；unknown ASCII `E S P 3 2 - S 3` logged + skipped |
| 85 漢字 long paragraph（91 chars） | 348 | 0 | **MATCH**（`/api/g2p` + oracle） |

- 真機 G2P 耗時（benchmark 5 句 median）：344 µs–6,001 µs（0.34–6.0 ms），唔係瓶頸。

### 「Universal」點定義、幾大？（回答 Wed 問題）

有三個層次，今次揀**實用通用**（唔係全 CJK 生僻字）：

| 方案 | 字數 | 詞組例外 | 估計 bytes | 可行性 / 評價 |
| --- | ---: | ---: | ---: | --- |
| 舊 v1 | 8,000 | 5,000 | 193,768 | 已擴充 |
| **現行（建議，已實作）** | **8,000** | **7,000** | **245,180** | 256 KB partition 內；詞組優先，通用多音詞覆蓋最好 |
| 更多字 tradeoff | 12,000 | ~5,000（部分） | ~225 KB | 字覆蓋更廣但少 2,000 高頻詞組例外，日用讀音反而較差 |
| 全量 ToJyutping 繁體 | 26,738 | 11,096 | 約 514,769（2,226 syllables） | 要 dict partition 由 256 KB 加到 ~640 KB（縮 spare）；boot SHA 更久；包含大量罕見/variant 字，唔算「通用」 |

- **Universal 定義**：字 = 現代通用香港／台灣繁體高頻字（`wordfreq` zh top-100k 作 offline ranking，經 OpenCC `s2hk`/`s2tw` 轉字形；唔 redistributed）+ Cantonese 口語常用字 + 測試句強制字；排除 simplified-only、英文、數字、Ext-B 罕見 variant。詞組 = 只收**真正例外**（詞組讀音 ≠ 逐字默認），按通用中文詞頻排序 + 強制 priority 句；唔收「讀音等於逐字」嘅多餘詞組（唔改變輸出但浪費 bytes）。
- **2026-12-30 修正**：舊版用 `s2t` 轉字，將「吃」轉成「喫」、「為」轉成「爲」，令高頻字 `為`、`吃` 跌出 8,000 字；已改用 `s2hk`/`s2tw` 並加入 `為吃説嚐` 強制字。最終字典對 `docs/` 語料 459 個不重複漢字覆蓋 458 個，唯一缺字係簡體 `異` 的簡體形式 `异`（故意排除）；`「」『』` 已加入 ignored 標點。
- **結論**：在 256 KB 限制下，**8,000 字 + 7,000 較通用詞組例外** 係甜點；若日後要全量約 515 KB，需先改 partition table（加大 dict）及 ADR；今次冇靜默改 partition。

### M3 follow-up — 女朋友晚餐句 `400 invalid_text` 修正（2026-12-30）

句子：`上星期晚，我第一次為女朋友準備晚餐。…最後，我們點了外賣。`（100 chars / 300 UTF-8 B）。

- **原因 1**：標點切出 **12 clauses**，舊 `CFG_MAX_CLAUSES=8`，`norm_split_clauses()` 回 -1 → `/api/say` 回 400 `invalid_text`。
- **原因 2**：舊字典漏了高頻字 `為`、`吃`（OpenCC `s2t` variant 問題），另 `説`、`嚐` 未保證覆蓋；`「」` 未列入 ignored。
- **修正**：`CFG_MAX_CLAUSES 8 → 24`（job queue 同 control buffers 在 PSRAM；512 B input 上限不變）；字典改用 `s2hk`/`s2tw` + 強制 `為吃説嚐`；`normalize.c`/host oracle 加入 `「」『』` ignored；重 build/flash app + dict（245,180 B, sha `9e5437…`）。
- **真機結果**（`stage2-m3-user-sentence-fix-2026-12-30.log` / `...g2p...json`）：`POST /api/g2p` 200、chars=100、tokens=358、unknown=[]；`POST /api/say` **200**、clauses=12、tokens=380（per-clause bos/eos+punct）、audio 24.064 s、first audio 182 ms、playback 24.265 s、**underruns=0**、playback_rtf=1.0084；`[TTS] done`，無 unknown。`説` = syut3、`為` = wai6、`吃` = hek3、`嚐` = soeng4。
- 重跑 parity：5 個舊 case + USER_DINNER_12_CLAUSES 全部 `match=true`（`stage2-m2-g2p-parity-device-2026-12-30.json`）；M5 benchmark 亦用最終字典重跑（見 §5）。

## 4. M4 — Streaming、停止、網絡失敗、資料 meta

- **Clause streaming（85 漢字 long paragraph，`stage2-m4-clause-stream-*`）**：6 clauses、358 tokens；first PCM **218.1 ms**；audio 22.4533 s；playback 22.693 s（包 60 ms DMA tail + first audio latency）；`underruns=0`。Clause wall（包 ring backpressure）：2.324/4.819/2.329/4.129/4.519/4.069 s；每 clause first PCM 181–218 ms。以 playback_us − first_audio_us − audio = 約 21 ms（DMA tail/量測 overhead）→ **clauses 之間無可觀察 gap/underrun**。
- **短句 streaming**：2 clauses、3.104 s audio、first audio 177 ms、playback 3.299 s、underruns 0。
- **Stop mid-play（`stage2-m4-stop-*`）**：開始 long say 後 2.0 s，狀態 `play, active_req=2, queue=5, ring=10176`（queue 多過 1 證明 clause 排隊中）；POST stop → `[TTS] canceled id=2 clause=1/6`、`[TTS] stop active=1`；最後 idle、queue=0、ring=0、canceled+1。無 crash。
- **WiFi failure/recovery（`stage2-m4-wifi-off-recovery-2026-12-30.log`）**：serial `wifi off` → `wifi disconnect reason=8 retry=1`、`wifi state=off radio_stopped=1`；host API `URLError` down；serial `status` 仍 work（heap_free 87,216，website/task 仍跑）、`g2p 多謝咁多位` 仍 22 tokens；reset 後 `wifi state=on mode=sta ip=192.168.128.120`，API 200 恢復。AP fallback code 已 compile（WPA2 AP `cantonese-e12-s3`、192.168.4.1、密碼由 `ota_password` 經 `secrets_wifi.h` 提供，永不 log），但今次冇模擬 router 久斷去做 AP 真機測試 → 列為限制。
- **Meta/data validation（`stage2-m4-meta-write-2026-12-30.log` / `stage2-m4-meta-match-2026-12-30.log`）**：erase `meta` partition 後 reset，真機 log `[MEM] meta write=ok model_v=1 dict_fmt=1 sha_pref_ok=1`；之後 `meta match=1`；直接讀 flash meta 記錄：magic `0x4D455441` (ATEM)、version=1、model_v=1、token_v=1、dict_fmt=1。Model/dict 分開 update 路徑 = 各自用 esptool 寫 `0xA20000` / `0xC20000`；boot loader 各自驗 magic/version/SHA-256，任何一個錯就 halt（唔會半套 load）；`meta` 記錄兼容版本 + dict SHA prefix。
- **Malformed input**：HTTP invalid UTF-8/empty/oversize 400；serial raw invalid 拒絕；unknown chars log + skip；bench 5× 重複 tokenize 無 crash。
- **Memory / stack**：boot free 22,968 → idle 19,564 B（HTTP/website on，heap_min 19,224）；bench 期間 heap_free 11,844 / heap_min 11,268，PSRAM free 8,300,240 B；`arena_peak=84,208`（全部 5 句均 `scalar=0`）；main task stack high-water 6,404 B free（8,192 B stack）在 serial 操作用後。已修兩個真機 stack overflow：(a) I2S task stack 2,560 → 3,584 + 240-sample block；(b) G2P decode scratch 由 task stack 改 PSRAM（HTTP 4 KB stack），HTTP stack 4,096 → 5,120。
- **Watchdog**：`CONFIG_ESP_TASK_WDT_TIMEOUT_S=30`；連續 benchmark 47.9 s、long stream 24.2 s、bench task 5×5 均無 WDT reset/panic；未做人工 hang 測試（限制）。
- **OTA**：`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`；boot log `[BOOT] ota rollback=enabled partition=app0 state=2`（app0 已 valid）；未做實際 bad-OTA 切換/rollback 真機測試（限制）。數據 A/B 事務式更新未做，`spare` 留作未來 double-buffer。

## 5. M5 — On-device G2P + TTS Benchmark（最終 firmware）

方法：`firmware/main/bench.c`，5 條固定句（s1 你好；s2 今日天氣好好，我哋去飲茶。；s3 港交所想學人哋倫交所。；s4 我而家測試緊 ESP32-S3 上面嘅廣東話語音合成速度。；s5 85 漢字 long paragraph），每句 **5 次**；每次先 on-device `g2p_tokenize()`（計 g2p_us），再 `snt_nano_synthesize()` 用 null PCM sink（計 synth_us，learned duration，seed R00，persistent arena 88,000 B）；**WiFi STA 連住 + HTTP server + 手機網站開住**，host 每 2 s poll `/api/status`；Core1 bench task prio 4，TTS idle。原始 25 runs + 5 summaries：`docs/evidence/stage2-m5-bench-serial-2026-12-30.log`；summary JSON：`.../stage2-m5-summary-2026-12-30.json`；status poll：`.../stage2-m5-bench-status-2026-12-30.jsonl`。

| 句 | tokens | unknown | audio s（median） | G2P µs（median） | synth ms（median） | compute RTF median | RTF min–max | first PCM ms（median） | arena peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| s1 你好 | 10 | 0 | 0.7680 | 349 | 212.127 | **0.2762** | 0.2756–0.2971 | 103.5 | 63,280* |
| s2 今日天氣好好，我哋去飲茶。 | 48 | 0 | 2.8267 | 1,136 | 816.460 | **0.2888** | 0.2871–0.2924 | 182.6 | 84,208 |
| s3 港交所想學人哋倫交所。 | 43 | 0 | 2.8267 | 975 | 812.639 | **0.2875** | 0.2872–0.2917 | 184.6 | 84,208 |
| s4 我而家測試緊 ESP32-S3 上面嘅… | 75 | 8 | 4.6080 | 1,989 | 1,319.415 | **0.2863** | 0.2841–0.2880 | 188.3 | 84,208 |
| s5 85 漢字 long paragraph | 348 | 0 | 21.0347 | 5,975 | 6,036.861 | **0.2870** | 0.2869–0.2871 | 257.9 | 84,208 |

\* s1 最短句，arena peak 只用 63,280 B；RTF max 0.2971 為單次 run 波動。全部 25 runs `macs_scalar=0`（SIMD only）；`simd_macs_total=3,887,572,320`；`arena_peak` 最大 84,208 B；bench 期間 heap_free 11,844 / heap_min 11,268 B、PSRAM free 8,300,240 B；`[BENCH] done canceled=0`。

觀察：
- RTF 0.276–0.289 與之前 speed follow-up pure-compute 0.2876–0.2949 一致（新 firmware 加 G2P/website/HTTP 都冇拖慢 TTS；on-device G2P 只 0.35–6.0 ms）。
- 長句 21.03 s audio、6.04 s compute → 約 3.49× realtime headroom；first PCM 258 ms。s4 的 8 個 unknown 係 ASCII 字母/數字/連字符，照 ADR 跳過，tokens 75 個全中文。
- 呢個表係 **pure compute**（null sink）不同於 §4 的 **playback RTF ~1.01–1.10**（包 I2S real-time 播放、clause backpressure、first audio latency）；兩個數字分開報，唔混淆。

## 6. Build / Flash / Run（重現）

```bash
# 1) host G2P deps（若 /tmp/g2p-venv 唔存在）
/tmp/g2p-venv/bin/python -m pip install -r requirements-g2p.txt
/tmp/g2p-venv/bin/python scripts/build_g2p_dict.py    # → release/g2p-dict-v1/dict_v1.bin (245,180 B) + manifest + headers

# 2) IDF v6.1（同 handoff 環境）
cd firmware
source ~/.espressif/v6.1/esp-idf/export.sh   # 需 ~/.espressif/idf-env.json 含 esp32s3（已 patch，備份 .bak-stage2-idf61）
idf.py -B build_full build
idf.py -B build_full -p /dev/cu.usbmodem1101 flash
# dict 分開寫（更新字典唔使重 flash app；app partition 不會被 dict 覆蓋）
python -m esptool --chip esp32s3 -p /dev/cu.usbmodem1101 -b 460800 \
  write-flash --flash-mode dio --flash-size 16MB --flash-freq 80m \
  0xC20000 ../release/g2p-dict-v1/dict_v1.bin
```

- `firmware/main/CMakeLists.txt` 已由 speed-only build 改為 M1–M5 app；舊 `speed_bench.c`、`bench_fixtures.c`、`api_status.c`、`m0_bench.c` 留在 repo 作歷史/報告，唔再 link。
- `firmware/sdkconfig.defaults` 改 `CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192`（sdkconfig 同步）；`CONFIG_ESP_TASK_WDT_TIMEOUT_S=30`、`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`。
- 開機後 serial prompt `>`；手機/LAN 瀏覽器開 `http://<device-ip>/`（今次 `192.168.128.120`）；`wifi status` 可在 serial 查 IP（唔印 secret）。

## 7. 限制 / 未做（誠實列明）

1. **STT/VAD/audio_in/dialogue** 只保留介面，今個 stage 唔做（跟 ADR 範圍）。
2. **AP fallback** 已實作（WPA2，SSID `cantonese-e12-s3`，密碼由 `ota_password` 提供）但今次未用壞 STA 真機測 AP；已真機測 `wifi off` → API down/serial 仍可控制/reboot 恢復 STA。
3. **OTA app rollback** 只啟用 IDF 設定及 boot 檢查（`state=2`），未做壞 OTA 自動回滾測試；**model/dict** 更新係手動 esptool 分開寫，boot 驗 SHA/version，fail 就 halt；未有 A/B 事務式資料更新（`spare` 保留）。
4. **Fade** 已在 I2S player 做 480-sample fade in/out；冇錄音/頻譜量測 pop，只有 underrun=0 及 function log。
5. **Web 安全**：只供 LAN/手機用，HTTP 明文、冇 login/token；只靠 exact-host `Origin` 擋 cross-site browser POST；唔好 expose 去 untrusted network。Unknown 字照 ADR 跳過；英文/數字/簡體唔讀。
6. 輸入上限：raw body 512 B、max 24 clauses、each hard split ≤40 codepoints / ≤176 tokens；長過會 400/invalid。
7. 音量預設 30%；website slider 可改 0–100（唔 persist，reboot 回 30）。
8. Bench「WiFi/API on」係指 STA 連住、HTTP server 活躍、網站開住、host poll status；benchmark 用 null sink（唔經 I2S），與 playback streaming 分開量度。

## 8. 主要新增/修改檔案

- `firmware/main/`: `app_main.c`, `config.h`, `log_ring.{c,h}`, `normalize.{c,h}`, `dict.{c,h}`, `g2p.{c,h}`, `pcm_ring.{c,h}`, `audio_out.{c,h}`, `tts.{c,h}`, `control.{c,h}`, `bench.{c,h}`, `web.{c,h}`, `web_assets.h`, `wifi_ctrl.{c,h}`, `model_partition.{c,h}` (blob getters), `g2p_format.h`, `g2p_inventory_v1.h`, `audio_in/vad/stt/dialogue` reserved headers, `third_party/ToJyutping-3.3.0-LICENSE.txt`, `CMakeLists.txt`。
- `scripts/`: `build_g2p_dict.py`, `g2p_reference.py`, `sync_wifi_secrets.py` (加 `BENCH_AP_PASSWORD`；header gitignored)。
- `release/g2p-dict-v1/`: `dict_v1.bin` (245,180 B), `manifest.json`。
- `docs/`: 本報告、`docs/adr/0001-on-device-g2p.md` 更新、`docs/evidence/stage2-m1..m5-*`。
- `requirements-g2p.txt`。
