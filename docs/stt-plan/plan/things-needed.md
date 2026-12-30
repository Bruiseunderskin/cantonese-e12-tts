# Things Needed Checklist

- Data: Common Voice Cantonese yue 203.39 h validated CC0; download path has account/18+/no-rehost terms, immediate blocker until eligible. zh-HK about 108 h written-style, cap weight. WenetSpeech-Yue 21,800 h licence conflict Apache vs CC BY-NC, research only until verified. Self-recorded HK daily set with consent.
- Jyutping: ToJyutping BSD-2, rime-cantonese CC BY attribution freeze. Existing G2P dictionary reverse lookup plus phrase/n-gram LM for homophones. HKCanCor text CC BY for LM material.
- Teachers: Qwen3-ASR-0.6B Apache-2.0 primary. SenseVoiceSmall FunASR Model License v1.1 cross-check. HK fine-tune data provenance separate.
- Training: icefall/k2/Lhotse Apache-2.0 preferred, WeNet backup, PyTorch/torchaudio versions frozen across Kaggle/4060/Mac.
- Runtime: ESP-DL/ESP-PPQ operator coverage audit, ESP-NN PIE kernels, PSRAM bandwidth/arena profile. Conformer attention/LayerNorm/softmax/dynamic shape unverified.
- VAD/AFE: ESP-SR AFE/WakeNet/VADNet, endpointing design, half-duplex no AEC V1.
- Mic: INMP441 existing experience but discontinued for production; ICS-43434 preferred new board. Acoustic placement/isolation/power noise measured.
- Evaluation: CV yue test, FLEURS written对照 only, MDCC/WSYue licence-gated, self-built真機 ship gate.
- Licence ledger: every dataset/teacher/code/synthetic voice one row, unclear means excluded from product track.
