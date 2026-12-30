# Glossary — Cantonese TTS on ESP32-S3

- **G2P**：將漢字轉成粵語讀音（Jyutping）嘅過程。第一版喺 ESP32-S3 上面做，唔喺瀏覽器做。
- **Tokenise**：將 Jyutping 讀音轉成 TTS model 接受嘅 token IDs。
- **控制面**：Serial 同網站。只負責輸入、控制、顯示狀態，唔負責 G2P。
- **RTF**：Real-Time Factor，合成時間除以音頻長度。低過 1 先有機會即時播放；接近 1 係邊界。
- **Unknown character**：字典未收錄、或者第一版唔支援嘅字元，包括英文、數字、簡體字。處理方式係記錄並跳過，唔估讀音。
- **成功定義（第一版）**：S3 自己 G2P、播到廣東話、量到真機 RTF。唔要求音質好、英文支援或任意長文。
- **Clause**：按標點切出嘅短段。長句逐 clause 合成同播放，減低首字延遲。
- **Data partition**：獨立存放 TTS model 同 G2P 字典嘅 flash 分區，同 app 分開更新。
- **Core 0 / Core 1**：Core 0 做控制面同 G2P；Core 1 做 TTS 合成同 I2S 播放。
- **STT**：Speech-to-Text，將語音轉文字。Stage 3 實作喺 ESP32-S3 本地做（INMP441 mic → VAD → factorized CTC → 反查字典/ LM → 文字）；M0 gate 未 PASS。
- **VAD**：Voice Activity Detection，偵測幾時有人講嘢、幾時停；Stage 3 用能量 VAD + 靜音 600 ms + 最長 12 s endpointing。
- **Half-duplex**：同一時間只播或者只收，唔同時。TTS 播緊嗰陣唔收音，避免自己聽返自己。
- **Backpressure（背壓）**：Queue 滿咗就拒絕新請求，唔無限排隊拖死系統。

- **Factorized CTC head**：主 CTC head 出 toneless 粵語音節或英文 grapheme；tone／onset／final 輔助 head 喺同一 frame 對齊（Cantonese）或忽略（English）。
- **Log-mel**：16 kHz mono、80 mel bins、25 ms window、10 ms hop 嘅對數梅爾特徵；STT encoder 再 subsample ×4 到 25 fps。
- **Reverse lexicon / LM**：Jyutping 讀音反查 Han 字/詞候選 + character bigram 分數；由 `dict_v1.bin` + 小型 command corpus 建成，唔係 trained corpus LM。
- **Endpointing**：VAD、靜音時長、最長錄音三者一齊決定語句結束；本實作 600 ms / 12 s。
- **Confidence（STT）**：CTC token confidence × lexical coverage；低信心會顯示/log，唔扮聽得清。
- **int8 per-output-channel**：STT model weights int8（每 output channel scale）、activation 同 LayerNorm 用 float32。
