# Third-party notices

This repository's original source code, Cantonese training orchestration,
sound lab, documentation, sample audio, and the Cantonese E12 model artifacts
identified as project artifacts are released under the root MIT license.

Third-party components are not relicensed by this project:

## Ampixa sanoTTS

- Repository: <https://github.com/Ampixa/sanoTTS>
- Upstream license: GPL-3.0
- Pinned upstream commit used by `scripts/bootstrap.py`:
  `fda16d2e12deff2bafa9214db26bcff4329b3d5a`
- The upstream runtime/trainer and ESPHome component are fetched at setup time
  into ignored directories. They remain under GPL-3.0. They are not copied
  into this MIT repository.

## Qwen3-TTS Cantonese teacher

- Adapter: <https://huggingface.co/jmtl/hk-cantonese-cc0-qwen3-tts>
- Base model: `Qwen/Qwen3-TTS-12Hz-1.7B-Base`
- Model license: Apache-2.0
- Donor voice: Common Voice CC0
- The 1.7B teacher weights are not distributed in this repository. The teacher
  was used offline to create synthetic audio for distillation.

## Vocos

- Model: `charactr/vocos-mel-24khz`
- License: MIT
- The model is downloaded by bootstrap rather than stored in Git history.

## Public en_US E12 front

The optional bilingual preview uses the public `en_US` E12-nano front and
decoder published by Ampixa sanoTTS. Their upstream repository and model
provenance remain applicable. These components are used only by the
high-quality bilingual listening mode, not by the single 299,472-parameter
Cantonese device model.

## Python dependencies

PyTorch, NumPy, SciPy, SoundFile, faster-whisper, phonemizer,
espeakng-loader, ToJyutping, CMUdict, Vocos, and other dependencies retain
their own licenses.
