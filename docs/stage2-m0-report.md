# Stage 2 — M0 Pure compute RTF report

日期：2026-12-30
狀態：**M0 gate PASS** — WiFi-on median compute RTF **0.3339**（< 0.8）；可進入 M1。
工具鏈：official **ESP-IDF v6.1** tag `v6.1` commit
`fff9895c82d744c7237be8847347bdd1b07c6643`（`~/.espressif/v6.1/esp-idf`），
`xtensa-esp-elf` `esp-15.2.0_20251204`（**GCC 15.2.0**），Python 3.14.4。
與 XiaoZhi firmware v2.5.2 使用的 IDF 6.1.0 線一致；Stage 1 的 v5.5.4 只作歷史 baseline。

## 1. 硬件與 boot 驗證

Evidence：`docs/evidence/stage2-m0-nonprof-2026-12-30.log`（lines 15-100），
`docs/evidence/stage2-m0-env-2026-12-30.txt`。

| 項目 | 量測 |
| --- | --- |
| Chip | ESP32-S3, 2 cores, revision v0.2, features 0x12 |
| CPU / XTAL | 240 MHz / 40 MHz |
| Flash | 16,777,216 B (16 MB), `esp_flash_get_size` ESP_OK |
| PSRAM | 8,388,608 B (8 MB), octal, 80 MHz, PSRAM memory test OK |
| IDF / GCC | v6.1 / GCC 15.2.0 |
| Wiring | MAX98357A BCLK=GPIO15, LRC=GPIO16, DIN=GPIO7 |
| Console | USB-Serial/JTAG (`/dev/cu.usbmodem1101`) |
| Model partition | `model` @ 0xA20000, mmap 2 MiB；header format=1 model=1 tokens=1 sr=24000 hop=256 vocab=131 params=299472；SHA-256 check OK；load 25,393 µs |

## 2. 編譯與 correctness gate

- Fixed flags：`CONFIG_COMPILER_OPTIMIZATION_PERF=y` → **-O2**；
  `SNT_NANO_FAST_MATH=1` per-TU define；**無** global `-ffast-math`；
  SIMD enabled（`SANOTTS_S3_SIMD=1`）。Evidence：`stage2-m0-env-2026-12-30.txt`
  （compile_commands 對 `snt_nano.c`、`snt_kernels_esp32s3.c`、
  `snt_matvec_esp32s3_asm.c` 等 TU 逐一核對）。
- GCC 15.2.0 build：無警告（`snt_kernels_esp32s3.c` inline asm 正常 assemble）。
- Gate fixture：golden row 0 `cv22-0393421b43`，42 ids，frozen durations，
  seed `13151026165292221292`，280 frames，71,424 samples，2.9760 s @ 24 kHz。
- 門檻：`corr > 0.98` 且 `0.80 < rms_ratio < 1.25`。
- 結果：**PASS**，`corr = 0.985955`、`rms_ratio = 1.013893`
  （與 Stage 1 device gate 完全相同）。`macs_simd = 71,135,936`，
  `macs_scalar = 0`；`arena_peak = 84,208 B`、`arena_internal = 1`。
- Gate run（WiFi on）：wall 1,017,831 µs，compute RTF 0.3420，
  request-to-first-PCM 205,191 µs。

## 3. Pure compute RTF（non-PROF build，N=5 + 1 warm-up）

Evidence：`docs/evidence/stage2-m0-nonprof-2026-12-30.log`。
Arena rule：internal SRAM 16-byte aligned；`arena_bytes = largest_free_block − 16,000 + 16`。
實作於 WiFi 連上後分配 **persistent internal arena pool 86,416 B**
（原因是 Wi-Fi 執行期會做短暫 heap allocation，若逐次 alloc/free 會把 102,400 B
連續 block 切細；持久 pool 保證每次 synthesis 都用同一 internal block、SIMD 全走）。

### 3.1 WiFi-on（STA associated + DHCP + `WIFI_PS_NONE`）

| Run | wall_us | internal_us | compute RTF | first PCM µs | arena_peak | macs_simd | macs_scalar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| warmup | 995,526 | 995,467 | 0.3345 | 179,576 | 84,208 | 71,135,936 | 0 |
| 0 | 993,801 | 993,743 | 0.3339 | 179,550 | 84,208 | 71,135,936 | 0 |
| 1 | 993,830 | 993,773 | 0.3339 | 179,776 | 84,208 | 71,135,936 | 0 |
| 2 | 994,359 | 994,300 | 0.3341 | 179,565 | 84,208 | 71,135,936 | 0 |
| 3 | 992,788 | 992,732 | 0.3336 | 179,528 | 84,208 | 71,135,936 | 0 |
| 4 | 994,573 | 994,513 | 0.3342 | 180,154 | 84,208 | 71,135,936 | 0 |

**Median 0.3339；min 0.3336；max 0.3342。**
Wall median 993,830 µs；request-to-first-PCM median 179,565 µs。

### 3.2 WiFi-off（radio stopped via `esp_wifi_stop` + `esp_wifi_deinit`）

| Run | wall_us | internal_us | compute RTF | first PCM µs | arena_peak | macs_simd | macs_scalar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| warmup | 990,850 | 990,782 | 0.3329 | 179,593 | 84,208 | 71,135,936 | 0 |
| 0 | 990,729 | 990,672 | 0.3329 | 179,441 | 84,208 | 71,135,936 | 0 |
| 1 | 990,968 | 990,905 | 0.3330 | 179,668 | 84,208 | 71,135,936 | 0 |
| 2 | 990,803 | 990,746 | 0.3329 | 179,470 | 84,208 | 71,135,936 | 0 |
| 3 | 990,857 | 990,800 | 0.3329 | 179,404 | 84,208 | 71,135,936 | 0 |
| 4 | 991,849 | 991,791 | 0.3333 | 180,396 | 84,208 | 71,135,936 | 0 |

**Median 0.3329；min 0.3329；max 0.3333。**

### 3.3 記憶體

| 時點 | internal free | internal largest | PSRAM free |
| --- | ---: | ---: | ---: |
| boot（WiFi 前） | 234,540 | 172,032 | 8,386,192 |
| WiFi associated（pool 前） | 161,236 | 102,400 | — |
| arena pool 分配後 | 74,816 | 31,744 | — |
| synthesis 期間（pool held） | 74,816 | 31,744 | 8,319,488 |
| I2S run 後 | 71,436 | 31,744 | 8,318,952 |
| WiFi off（pool held / 最終） | — | — | — |

- `internal_min_free`（outside pool，WiFi-on）低見 74,276 B；stack high-water 4,324 B（task stack 12,288 B）。
- Arena pool：86,416 B（`arena_bytes`）；runtime peak `arena_peak` 84,208 B；`arena_internal=1`。
- 未使用 PSRAM 作 arena；model 由 data partition flash mmap（XIP）讀入 staging。

## 4. PROF build（SNT_NANO_PROF=1）9-stage shares

Evidence：`docs/evidence/stage2-m0-prof-2026-12-30.log`。
PROF build 只用於 shares；absolute RTF 取 non-PROF build（上方）。
PROF build wall 約 1,000–1,001 ms（profiled total 977,459 µs），overhead ~0.6%。

| Stage | µs | share | µs / s audio |
| --- | ---: | ---: | ---: |
| duration | 10,930 | 1.1% | 3,673 |
| acoustic | 180,387 | 18.5% | 60,614 |
| embed+stemLN | 67,226 | 6.9% | 22,589 |
| trunk dw+LN | 46,369 | 4.7% | 15,581 |
| trunk pw int8 | 83,012 | 8.5% | 27,894 |
| head LN+quant | 4,958 | 0.5% | 1,666 |
| head int8+spec par | 190,708 | 19.5% | 64,082 |
| ifft | 156,766 | 16.0% | 52,677 |
| ola+emit+dc | 237,103 | 24.3% | 79,672 |
| **TOTAL(profiled)** | **977,459** | **100.0%** | **328,447** |

Float glue（已計入上面 stages）：LayerNorm 12,569 µs，1.3%。
最大三個 stage：ola+emit+dc 24.3%、head int8+spec par 19.5%、acoustic 18.5%；ifft 16.0%。

## 5. I2S run（first-audio latency + playback；不計 compute RTF）

Evidence：`docs/evidence/stage2-m0-nonprof-2026-12-30.log`（lines 135-141）；
參數 BCLK=15、LRC=16、DOUT=7、24 kHz、16-bit mono、DMA 6 × 240 frames。

| Run | wall_us | playback-inclusive RTF | request→first PCM µs | →first I2S write start µs | →first I2S write end µs | write rc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 3,249,336 | 1.0918 | 181,489 | 182,261 | 182,354 | 0 |
| 1 | 3,257,295 | 1.0945 | 179,797 | 180,573 | 180,672 | 0 |

- `corr=0.985955`、`rms_ratio=1.013893`、`macs_scalar=0`、`arena_peak=84,208`。
- Audible check：I2S writes return ESP_OK；Stage 1 同一 I2S 路徑已由 Wed 確認有聲；
  M0 兩次 I2S 播放的 audible confirmation 待 Wed 確認（無 mic recording）。

## 6. 與 Stage 1 baseline 比較

| Metric | Stage 1 (ESPHome, IDF 5.5.4, -Os) | M0 (IDF 6.1, -O2) | 備註 |
| --- | ---: | ---: | --- |
| Gate corr / rms_ratio | 0.985955 / 1.013893 | 0.985955 / 1.013893 | 一致 |
| Arena peak | 84,208 B | 84,208 B | 一致 |
| Playback-inclusive RTF (golden) | 1.1408 | 1.0918 / 1.0945 | 同類比（兩者都包 I2S playback） |
| Pure compute RTF | 未量 | **0.3339 median**（WiFi on） | Stage 1 無同類數字，不可直接 speedup 比較 |
| Request→first PCM | 未量 | 179,565 µs median | 定義為 ids request 到第一個 PCM callback |

## 7. Known limitations

- M0 fixture 只有 golden row 0（frozen durations）；其他句子、learned duration、G2P、
  website、clause streaming 屬 M1–M4。
- PROF build 只跑 WiFi-on 2 個 measured runs；shares 是單 fixture。
- I2S audible confirmation 未由 mic 錄音；只記錄 write rc 與 listener 確認（待 Wed）。
- Model partition 需獨立 flash（`0xA20000`, `model_partition.bin`）；OTA/data update 未做（M4）。
- 發現 WiFi 短暫 heap allocation 會令逐次 arena alloc/free 偶然跌落 scalar path
  （RTF ~0.85）；M0 改用 persistent arena pool（86,416 B）解決，日後 M1–M4 必須保持此規則。
- `snt_kernels_esp32s3.c` 仍按 D2 當 GPL-3.0 處理（upstream commit pinned）。

## 8. 重現步驟

見 `firmware/README.md`；實際執行命令：
`python3 scripts/bootstrap.py --no-vocos --vendor` →
`python3 scripts/build_model_partition.py` → `python3 scripts/sync_wifi_secrets.py` →
`cd firmware && idf.py -B build_m0 -DM0_PROF=0 build` →
flash bootloader/partition/otadata/app/model partition（0xA20000）→
`scripts/capture_idf_monitor.py`。PROF：`-B build_m0_prof -DM0_PROF=1`。

## 9. Gate decision

**PASS**：WiFi-on median compute RTF **0.3339 < 0.8**；kill gate 未觸發；
可以進入 M1 architecture skeleton。
