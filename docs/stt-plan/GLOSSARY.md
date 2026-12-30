# Glossary

- STT/ASR: speech-to-text / automatic speech recognition.
- CTC: Connectionist Temporal Classification, frame-level alignment-free training.
- Jyutping: Cantonese romanisation with initial, final, tone number 1-6.
- Factorized head: separate prediction heads for syllable, tone, initial, final instead of one huge class list.
- Teacher: large ASR model used offline for pseudo-labels/distillation.
- Student: small 2M model deployed on ESP32-S3.
- RTF: real-time factor, compute time divided by audio duration. Lower is better.
- CER: character error rate.
- Half-duplex: listen or speak at one time, not both.
- Endpointing: detecting speech end before final decode/dialogue.
- Arena: preallocated inference memory pool.
- QAT: quantization-aware training.
