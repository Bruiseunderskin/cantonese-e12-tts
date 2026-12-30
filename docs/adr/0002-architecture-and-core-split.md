# ADR 0002 — 可擴展架構同雙核分工

日期：2026-12-30
狀態：Accepted（Wed 跟建議確認，想整好架構方便之後加嘢）

## 決定

- Core 0：Wi-Fi、網站、Serial、G2P、控制邏輯。
- Core 1：TTS model 合成同 I2S 播放。
- 兩核用 queue／ring buffer 交接，控制面唔直接 block TTS。
- TTS task 優先級高過網站，但唔餓死 Wi-Fi；I2S 用 DMA。
- Benchmark 要開住 Wi-Fi／網站量，計埋 PSRAM contention。
- 字典來源要有清楚授權，唔准 AI 作讀音表；搵唔到授權來源就停低報告。
- 長句按標點分 clause，合成好第一段即播。
- 真機 median RTF 低過 0.8 先叫即時合格；0.8–1.0 邊界；高過 1 唔合格。
- Model 同字典放獨立 data partition，OTA 唔複製 model，app 同 model 分開更新。
- AP 模式要有密碼；網站唔顯示 Wi-Fi 密碼；API 只限本地網絡。
- 順序：先量現有 model 真機 RTF，再做 G2P 字典工具，最後放大 model 同改音質。

## 可擴展邊界

- `control`：Serial、網站 API，只收原始文字同指令。
- `g2p`：文字轉 Jyutping／token IDs；之後加英文、數字、簡體字只改呢層。
- `tts`：token IDs 轉音頻；之後換 model、放大 decoder、換 teacher 只改呢層。
- `audio`：I2S、ring buffer、音量、停止播放。
- `bench`：RTF、延遲、heap、PSRAM 量測，唔污染正常播放路徑。
- 每層用明確介面溝通，唔准網站直接掂 model 內部狀態。

## 理由

- ESP-IDF Wi-Fi 偏向 Core 0，TTS 放 Core 1 最自然，減少搶 CPU。
- 分層之後加英文、數字、新 model、新控制面都唔使推倒重來。
- RTF 合格線留 buffer 俾 Wi-Fi、I2S 同 PSRAM contention。

## 後果

- 要設計 queue 背壓同 busy 處理。
- 雙核同時讀 PSRAM 會互相影響，benchmark 必須貼近真實使用。
- Partition 要一開始設計好，之後改成本高。
