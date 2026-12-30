# ADR 0004 — 本地 STT 補強

日期：2026-12-30
狀態：Accepted（Wed 要求補埋）

## 流程

`mic -> local STT -> text -> cloud LLM -> reply text -> on-device G2P -> on-device TTS -> speaker`

## 決定

- STT 用 streaming 方式邊講邊轉，chunk 大小要實測後定，平衡 overhead 同延遲。
- Feature extraction（Log-Mel／MFCC）同 STT model 一齊計 CPU、SRAM、PSRAM，唔只計 model 大小。
- Endpointing 用 VAD、靜音時間、最長錄音三樣一齊定，避免截斷尾音。
- STT 輸出要有 confidence；低信心要 log／顯示，俾用戶重講，唔扮聽得清。
- STT 詞表同 TTS G2P 一齊考慮中英混讀。
- STT 同 TTS 唔同時跑，運算 arena 可以共用同一塊 PSRAM。
- 量 STT／TTS model 載入時間；由 flash 換入 PSRAM 嘅延遲要計入 latency budget。
- 定 latency budget：VAD、STT、雲端 LLM、G2P、TTS 首段各佔幾多，講完到出聲總目標幾多。
- Benchmark 量溫度、供電跌幅、Wi-Fi 開住時嘅影響。
- Barge-in 第一版唔支援要寫明；half-duplex 播緊唔收音。
- 收音觸發方式之後定：wake word、按鈕、網站／Serial 指令；常開 mic 要考慮私隱同功耗。
- 冇網時本地 STT 至少認基本離線指令：停、音量、重播。
- 雲端 LLM 逐句串流回覆，S3 逐句合成播放；網絡斷開要乾淨停止。
- 對話狀態機要分清：收音中、STT 中、等雲端、播緊、錯誤；狀態要喺網站／Serial／燈睇得見。

## 優先級

1. Streaming STT、endpointing、latency budget
2. Arena 重用、model 載入時間
3. Confidence、中英混讀
4. Wake word、barge-in、離線指令
