# Architecture

## Data path

```text
Cantonese text
  -> ToJyutping / phrase-aware tokenizer
  -> 131-token inventory
       structural tokens
       onset + final + tone + <syllable>
       namespaced English tokens
  -> duration student
  -> token durations at 24 kHz / hop 256 (93.75 frames/s)
  -> contextual acoustic student
  -> 100-band log mel
  -> TinyVocos ConvNeXt + iSTFT decoder
  -> 24 kHz PCM
```

## Model dimensions

| Component | Dimensions | Parameters |
| --- | --- | ---: |
| Duration | hidden 26, depth 3, kernel 5, max tokens 207, max duration 80 | 24,652 |
| Acoustic | hidden 44, token depth 3, depth 3, kernel 5, out channels 100 | 131,138 |
| Decoder | dim 48, blocks 4, expansion 3, n_fft 1024, hop 256, noise 4 | 143,682 |
| **Total** |  | **299,472** |

## Quantised layout

`front_q8.bin` contains the duration and acoustic models. `model_q8.bin`
contains the decoder. Dense convolutions use per-output-channel symmetric int8
weights; dynamic activations use a per-output-column window scale. Embeddings,
LayerNorm parameters, residual scales, depthwise kernels, and decoder head
projections remain float where required by the upstream contract.

Actual sizes:

- `front_q8.bin`: 194,784 bytes
- `model_q8.bin`: 164,224 bytes
- total: 359,008 bytes

SHA-256:

- front: `e612a5cbf18743ab1dc071a233002968a0bb5e19591b782d50ee2c22e104ef84`
- decoder: `5d7fef542537263392cac522daf10b0e5039309d7985ef4e74bdced06a583c97`

## Sound Lab filters

The device preview low-passes at 10 kHz and attenuates energy above a 6 kHz
split to 45% of its original level. This reduces the small decoder's harsh
high-frequency artifacts. These filters are host DSP only and are not embedded
in the int8 blobs.

## Dual-front bilingual preview

The bilingual preview splits text into Cantonese and English spans:

- Cantonese spans use the 131-token Cantonese front.
- English spans use the public en_US E12 62-token frontend with the frozen
  misaki/eSpeak rewrite table.
- Both fronts share the same decoder; PCM segments are joined with a short
  silence gap and edge fades.

This is not a parameter-free join: it requires both front sets. It exists to
give a reliable high-quality bilingual reference while work continues on a
single-model implementation.
