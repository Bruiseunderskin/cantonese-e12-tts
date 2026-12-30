# Prior Art

Date: 2026-12-30. Research only.

1. Oido: ESP32-S3 N16R8 open-vocabulary Conformer-CTC, int4 5.9-7.7 MB, streaming RTF 0.54-0.72, final text 259-431 ms. Borrow frame stacking, PSRAM weights, int4 QAT, chunked attention, small LM. Do not copy English/Spanish weights/BPE/size. Engine GPL-3.0, weights licence verify per file. https://github.com/lokutor-ai/oido
2. Tiny phoneme TCN: 358,504 params, 340 KB int8, RTF about 0.36, English PER 22.9-40.2%. Borrow causal TCN, CTC posteriors, keyword-filler Viterbi. Not arbitrary transcription. Licence unknown. https://huggingface.co/IOTEverythin/phoneme-wake-word
3. CTC distillation: reported relative CER improvement 16.1%. Borrow dual-teacher agreement, pseudo-label filtering, Jyutping/tone auxiliary loss.
4. Zipformer small: zh-14M, encoder int8 about 15 MB. Borrow streaming cache ideas only.
5. MultiNet7: up to 300 Chinese/English commands, S3 PSRAM 2,920 KB. Fixed-command fallback, not Cantonese STT.
6. microWakeWord: 56-130 KB S3 wake models. Wake word only.
7. Whistle: 14.5 MB S3 version, no Cantonese. Proof only, not adopted.

Conclusion: Oido runtime ideas + tiny phoneme factorized validation + CTC distillation. MultiNet/microWakeWord fallback only.
