# ADR 0003 — Pipeline 補強同未來 STT

日期：2026-12-30
狀態：Accepted（Wed 要求補埋，並提出之後可能加 STT）

## Pipeline 補強

- 音頻 pipeline 用雙 buffer／ring buffer 連接 TTS 合成同 I2S 播放；buffer 水位要 log，underrun 要明確記錄。
- Queue 有上限同背壓；滿咗拒絕新請求並回 busy，唔無限排隊。
- Log 用 ring buffer 非阻塞輸出，由 Core 0 慢慢印，唔拖慢 Core 1 音頻路徑。
- 熱路徑 buffer 放 internal SRAM；model／字典放 flash 或 PSRAM；benchmark 計埋 cache／PSRAM contention。
- G2P token 格式、字典格式、model 格式全部有 version number；唔夾要即刻報錯。
- 加 text normalization 層，之後數字、英文、簡體、日期、金額入呢層，唔塞入 G2P 本體。
- 多音字詞組用 phrase longest-match。
- Clause scheduler 用狀態機管理合成、播放、預取；stop 即刻清 queue。
- Config 集中一處：I2S pins、音量、AP、model／字典路徑。
- OTA 要 rollback；新 app／model 起唔到退回舊版。
- MAX98357A 播放開始／結束淡入淡出，減少 speaker pop。
- Sample rate 合約定死：model 輸出、I2S、buffer 大小一致，唔亂 resample。
- Benchmark 記錄供電條件；留意 Wi-Fi 發射加喇叭大聲嘅 brownout 風險。
- TTS 卡死要有 watchdog／task 監控救回，唔成部機 hang 住。

## 未來 STT 預留

- 之後可能喺同一部 ESP32-S3 加 STT，架構而家預留，唔即刻實作。
- 音頻輸入同輸出共用 `audio` 層，但分開 input pipeline 同 output pipeline。
- 預留模組：
  - `audio_in`：I2S mic、ring buffer、sample rate 合約
  - `vad`：語音活動偵測、起止點、靜音切段
  - `wake`：可選 wake word，之後先決定
  - `stt`：Mic 音頻先喺 S3 本地做 STT 轉文字，唔直接串流原始音頻上雲
  - `dialogue`：本地 STT 文字送雲端 LLM，雲端回傳回覆文字，S3 用現有 `g2p -> tts -> audio` 路徑喺本地播返出嚟
- 目標流程（Wed 2026-12-30 更正）：`mic -> local STT -> text -> cloud LLM -> reply text -> on-device G2P -> on-device TTS -> speaker`
- 定位：好似小智咁樣嘅語音助手，但 STT、G2P 同 TTS 播放喺本地 S3 做，雲端只做 LLM 理解同回覆文字。
- S3 負責收音、VAD 切段、本地 STT、送文字上雲、收回覆文字、本地合成播放；雲端負責理解同生成回覆文字。
- TTS 播放同 STT 收音預設 half-duplex：播緊嗰陣唔收音，或者收音要做 echo cancellation 先開 full-duplex；第一版唔做 AEC。
- Core 分工預留：
  - Core 0：Wi-Fi、網站、Serial、G2P、控制、VAD、送文字上雲
  - Core 1：TTS 合成、I2S 播放；本地 STT model 要同 TTS 錯開時間，唔同時搶 Core 1
- STT 要有私隱邊界：幾時開 mic、錄音去邊、留唔留底，網站同 Serial 要睇得見狀態；未經明確啟用唔好常開 mic。
- STT benchmark 分開量：首字延遲、最終文字延遲、CER、heap、PSRAM、Wi-Fi 開住時嘅 RTF 影響。

## 後果

- 而家多做少少介面設計，之後加 STT 唔使推倒 TTS pipeline。
- 本地 STT 同 2MB TTS model 同時放 flash／PSRAM 要重新計預算。
- Full-duplex 對話係另一級難度，唔好喺第一版偷偷承諾。
