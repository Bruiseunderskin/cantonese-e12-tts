# ADR 0005 — 階段範圍

日期：2026-12-30
狀態：Accepted（Wed 確認）

## 決定

- 而家先做架構同 local TTS part。
- Local TTS part 包括：on-device G2P、tokenise、TTS 合成、I2S 播放、Serial log/control、網站文字輸入、benchmark。
- Local STT、mic、VAD、cloud LLM dialogue 只預留介面，唔喺第一階段實作。
- 架構要預留之後加 STT：`audio_in`、`vad`、`stt`、`dialogue` 邊界先定，唔好寫死 TTS pipeline 令之後加唔到。
- 第一階段成功定義：S3 自己 G2P、播到廣東話、量到真機 RTF；網站同 Serial 都控制到。

## 理由

- 先證明本地 TTS 真機跑得通同 RTF 合格，再加 STT 先唔會兩個瓶頸撈埋。
- 架構先行，之後加 mic／STT／LLM 係加模組，唔推倒重來。
