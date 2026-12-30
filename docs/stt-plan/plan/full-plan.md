# Full Plan — Cantonese STT 2M on ESP32-S3

Date: 2026-12-30
Status: plan for approval. No build/train/download yet.

## 1. Product definition
- Device: ESP32-S3 N16R8, 16 MB flash, 8 MB PSRAM, INMP441-class I2S microphone, MAX98357A speaker.
- Existing assets: Cantonese TTS 0.36 MB int8, RTF about 0.28, G2P dictionary 245,180 B, Core0 control/G2P/API, Core1 TTS/I2S.
- New capability: local Cantonese STT, half-duplex, raw audio never leaves device.
- V1 success: clear near-mic short daily sentences and commands recognised well enough for dialogue; measured CER, command success, RTF, latency, heap.
- Non-goals V1: full dictation, far-field noisy rooms, guaranteed English code-switch, speaker diarisation, full-duplex echo cancellation.

## 2. Architecture
- Input 16 kHz mono, 80-bin log-mel, 10 ms hop.
- Frontend subsampling x4 to about 25 frames/s.
- Encoder Conformer/Zipformer-lite, d_model 128-160, 8-12 layers, about 2M params.
- Heads: toneless syllable main CTC, tone auxiliary, initial/final auxiliary.
- Decode: CTC beam/greedy -> Jyutping syllable+tone -> existing dictionary reverse lookup -> phrase/n-gram rescoring.
- Unknown/English/numbers V1: explicit unknown handling, no invented transcription.
- Runtime: streaming chunks 0.64-1.28 s, VAD/endpoint, half-duplex shared arena with TTS.

## 3. Data plan
- Main train: Common Voice Cantonese validated about 203 h, CC0.
- Held-out: CV yue test, self-recorded HK daily set, command set, noise slice, code-switch slice.
- Teacher pseudo-labels: Qwen3-ASR-0.6B primary, SenseVoice-Yue cross-check; agreement filter.
- Synthetic augmentation: CosyVoice/Wu TTS, labelled synthetic, never replaces real data.
- WenetSpeech-Yue and MDCC only after licence verification for intended use.
- Augmentation: noise, reverb, gain, mic distance, speed, SpecAugment.
- Label pipeline: Han text -> Jyutping via existing dictionary/ToJyutping, inventory freeze, unknown audit.

## 4. Training plan
- M0 pipeline and metrics, no GPU spend.
- M1 smoke: 10 h subset, Mac M2/4060, verify loss, CER trend, export shapes.
- M2 full: Kaggle T4 x2, about 30 epochs, checkpoint every epoch, budget <=25 GPU h of about 30 h/week.
- Optimiser/schedule, mixed precision, gradient clipping, EMA, seed logging.
- Ablations only if budget remains: syllable vs factorized, tone auxiliary on/off.
- Int8 QAT after fp16/bf16 quality gate.

## 5. Firmware plan
- Partition design before integration: preserve TTS model/dict, decide dual OTA shrink vs single OTA recovery.
- Heap recovery first: current bench heap min about 11 KB is unsafe headroom for STT.
- STT weights/buffers in PSRAM where possible; SRAM arena capped and measured.
- State machine: idle -> listening -> endpoint -> decode -> dialogue text -> TTS speaking -> idle.
- Barge-in keyword only later; V1 stop button/serial/API.
- Logs: RTF, first partial, endpoint latency, arena peak, heap min, underrun, unknown rate. No raw audio logging by default.

## 6. Evaluation
- Metrics: Han CER, Jyutping syllable error, tone error, command success, false accept/hour, RTF, first partial, final latency, heap min, arena peak.
- Slices: clean short, daily HK, commands, noise, code-switch, Wed voice, Wu voice, unseen speakers.
- Compare: 1M/2M/4M host only if needed; V1 ship target 2M.
- Human listening/error review sample, not CER alone.

## 7. Milestones and gates
M0 Data/label/metrics. Gate: inventory frozen, splits leak-free.
M1 Smoke train. Gate: loss/CER improves, export works.
M2 Kaggle full train. Gate: checkpoint complete within budget.
M3 Host eval. Gate: clear short CER <=30%; else stop S3 port.
M4 Quantize/kernel/partition. Gate: int8 quality drop acceptable, RTF estimate <0.8.
M5 S3 integration. Gate:真機 RTF <0.8, heap safe, half-duplex stable.
M6 Dialogue end-to-end. Gate: raw audio local, text-only cloud, TTS reply works.

## 8. Risks
- Data coverage: read speech vs spontaneous HK daily speech.
- Homophones: Jyutping to Han ambiguity needs LM/phrase data.
- Tone errors, code-switch, noise, mic placement.
- Flash/heap coexistence with TTS and OTA.
- Kernel quality: generic TFLite Micro may be several times slower than ESP-DL/PIE.
- Licence: dataset, teacher output, synthetic voice consent.
- Kaggle queue/quota/session limits.

## 9. Open decisions for Wed
- Approve M0 only or full plan.
- English/code-switch V1 handling.
- OTA partition sacrifice acceptable or not.
- Recording test set: who records, how many sentences.
- Product vs research licence posture.

## Grill answers 2026-12-30
- Primary use: daily dialogue.
- Acceptable CER: 20-30%.
- English code-switch: must recognise in V1 scope.
- OTA: sacrificing one OTA slot acceptable.
- Data: Common Voice open-source dataset preferred; self-use posture.
- Compute fallback if Kaggle insufficient: undecided.
- Mic: INMP441, XiaoZhi pinout.
- Barge-in/priority answers ambiguous in chat, confirm before ADR change.
- Priority: STT and Wu TTS model refinement in parallel.
- Barge-in stop keyword: not wanted in V1.
