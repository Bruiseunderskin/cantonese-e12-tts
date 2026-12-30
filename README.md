# Cantonese E12 TTS

A local Cantonese text-to-speech student based on the sanoTTS E12-nano
architecture, distilled from Qwen3-TTS Cantonese audio and packaged for
host listening tests and ESP32-S3 bring-up.

> **Release status:** host-verified research release. The ESP32-S3 package has
> now been measured on physical ESP32-S3 hardware under official ESP-IDF v6.1
> (M0–M5: on-device G2P, serial/API/mobile website, clause streaming, benchmark).
> See `docs/stage2-m1-m5-report.md` and `docs/stage2-m0-report.md`.

> **Stage 3 STT status:** implementation landed on the `stage3-stt-handoff` line
> (merged to `main` @ `fc87fb6`): frozen factorized vocab, deterministic reverse
> lexicon/LM (492,036 B), 1,775,360-param int8 model format + export, factorized
> CTC trainer, host eval/decoder, firmware `audio_in`/`vad`/`stt`/`dialogue` +
> serial/API/web surfaces. Host checks and an IDF v5.5.3 compile-only check pass;
> **M0 gate is still FAIL/BLOCKED** (gold set 0/300, licence ledger, real-device
> heap/kernel tests) and no trained STT weights are committed. See
> `docs/stage3-implementation-report.md` and `docs/stage3-m0-m6-status.md`.

> **Stage 3 real-data distillation update (2026-12-31):** trained experimental
> `release/stt-v0/model_stt.bin` (1,813,496 B) on 86.5 h open data (FLEURS yue/en
> CC-BY-4.0 + Common Voice yue CC0) using `koelony/Qwen3-ASR-0.6B-Cantonese-HK`
> (Apache-2.0) as sequence teacher; added soft-tone/tone-CTC decoder in Python and C
> (host parity pass) and v5 eval. Measured: FLEURS test Han CER 0.743 / toneless SER
> 0.390; CV test300 Han CER 0.600 / toneless SER 0.302; **English code-switch not
> solved (recall 0 on FLEURS Latin smoke)**. **M0 gate still FAIL/BLOCKED; not
> production-ready.** See `docs/stage3-real-data-distillation.md`.

## Results

| Metric | Result |
| --- | --- |
| Parameters | **299,472** |
| Sample rate | 24 kHz, hop 256, 100-band mel |
| int8 blob size | **359,008 B** (front 194,784 + decoder 164,224) |
| 80 Cantonese short-sentence dev rows | **44 exact**, mean CER **10.41%** |
| 34 Cantonese punctuation dev rows | **11 exact**, mean CER **15.13%** |
| Warm Sound Lab request latency | typically **0.1–0.7 s** on an RTX 4060 Laptop |
| Export parity | 34 int8 regions bit-identical to the MCU quant simulator; 35 f32 regions bit-identical to checkpoints |

The 299,472 parameters are:

- duration student: 24,652
- acoustic student: 131,138
- TinyVocos/iSTFT decoder: 143,682

## Listening samples

- [299k device mode](release/cantonese-e12-weighted5k-int8/samples/device-cantonese.flac)
- [Vocos high-quality mode](release/cantonese-e12-weighted5k-int8/samples/vocos-cantonese.flac)
- [Cantonese-English dual-front phrase](release/cantonese-e12-weighted5k-int8/samples/dual-front-code-switch.flac)
- [Long punctuation sentence](release/cantonese-e12-weighted5k-int8/samples/long-punctuation.flac)

The TinyVocos decoder has a residual synthetic/electronic timbre. The Vocos
mode shows the clean quality ceiling of the same Cantonese acoustic student.
The ESP32 model uses the 143,682-parameter decoder and therefore cannot match
full Vocos timbre.

## Quick start: Sound Lab

Prerequisites: Python 3.12, Git, and a CUDA-capable GPU are recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\bootstrap.py
python workbench\server.py
```

Open <http://127.0.0.1:8765/>.

`bootstrap.py` downloads:

- the MIT-licensed `charactr/vocos-mel-24khz` weights into `distillation/vocos-mel-24khz/`;
- nothing from the GPL upstream unless `--esp32` is also requested.

The repository includes a self-contained MIT host runtime in
`distillation/e12_runtime.py`. No GPL Python file is required to run the
single-model Sound Lab.

### Sound Lab modes

| Voice | What it runs | Purpose |
| --- | --- | --- |
| Cantonese E12 Student | 299,472-param duration + acoustic + TinyVocos | On-device model preview, with 10 kHz low-pass and 6 kHz high-shelf attenuation |
| Cantonese E12 · Vocos | Same Cantonese acoustic front + full Vocos | Removes the small decoder from the equation and shows the acoustic quality ceiling |
| Cantonese-English Dual Front | Cantonese 299k front + public English 294k front + Vocos | High-quality bilingual preview |

The dual-front mode is a listening/demo architecture. It is not the single
299,472-parameter Cantonese device model.

## Training and data

The training corpus contains **3,870 MFA-aligned clean Cantonese utterances**
created offline with the Qwen3-TTS Cantonese teacher. MFA aligns Jyutping
onsets/finals and word boundaries; leading/trailing teacher hallucinations are
removed before target extraction.

Training recipe:

1. Qwen3-TTS generates 24 kHz Cantonese audio.
2. Whisper verifies text/audio agreement and removes bad rows.
3. Montreal Forced Aligner produces word and onset/final boundaries.
4. Target mel-100 frames are extracted with the frozen Vocos feature extractor.
5. Duration student predicts token frame counts.
6. Acoustic student predicts mel-100 frames from context-expanded token IDs.
7. TinyVocos decoder predicts complex STFT frames and reconstructs PCM with iSTFT.
8. QAT and the upstream exporter produce the 299,472-parameter int8 contract.

Detailed architecture and provenance notes:

- [Architecture](docs/architecture.md)
- [Data and model provenance](docs/provenance.md)
- [ESP32-S3 friend test](docs/esp32-s3-friend-test.md)
- [Binary export report](release/cantonese-e12-weighted5k-int8/export-report.json)

## ESP32-S3 package

The ESP32-S3 target is a bare **ESP32-S3-N16R8** board with 16 MB flash,
8 MB octal PSRAM, and a MAX98357A I2S DAC wired to GPIO5/6/7.

Prepare the upstream GPL-3.0 ESPHome component and inject the Cantonese model:

```powershell
python scripts\bootstrap.py --no-vocos --esp32
```

This creates an ignored `esp32-s3/components/sanotts/` directory containing:

- the upstream GPL-3.0 ESPHome component;
- `sanotts_model_data.c/.h` generated from the Cantonese int8 blobs;
- `sanotts_golden.c/.h` generated from two Cantonese golden rows;
- `nano_q8_meta.h` for the 131-token Cantonese vocabulary;
- a small bootstrap patch that plays the correctness utterance to I2S and
  accepts pre-tokenized Cantonese strings prefixed with `ids:`.

Copy the secrets template and compile:

```powershell
Copy-Item esp32-s3\secrets.example.yaml esp32-s3\secrets.yaml
# Edit WiFi, OTA, and API credentials first.
esphome compile esp32-s3\sanotts-cantonese-s3.yaml
```

After boot and the on-chip correlation gate, the board plays the Cantonese
golden phrase `港交所想學人哋倫交所`. The dashboard also exposes buttons for two
pre-tokenized Cantonese presets.

### Tokenize arbitrary text for the ESP32

On-chip Cantonese G2P is not included in this release. Produce token IDs on the
host:

```powershell
python scripts\tokenize_for_esp32.py --ids-only "多謝咁多位"
```

This prints a string such as:

```text
ids:1,15,60,84,4,26,48,89,4,19,42,86,4,15,60,84,4,25,40,89,4,2
```

Send that string to the ESPHome API action `say`. Synthesis then runs fully
on-chip from the supplied token IDs.

The on-device smoke test is marked **pending hardware confirmation**. Passing
the host quantisation parity check is not a substitute for an ESP32-S3 board
measurement.

## Repository layout

```text
distillation/      MIT inference runtime, frontends, renderers, data builders
models/            Small PyTorch checkpoints used by the host renderer
release/           int8 blobs, generated header, golden rows, reports, samples
scripts/           Bootstrap, ESP32 staging, text tokenization
workbench/         Local browser Sound Lab
esp32-s3/          ESPHome config, staged C data, friend-test templates
docs/              Architecture, provenance, and hardware test notes
```

## Limitations

- The small 143k decoder still sounds electronic compared with full Vocos.
- The single Cantonese device model does not read English. The bilingual
  listening mode uses a separate public English front.
- English multi-word phrases are much more reliable than isolated English
  words in dual-front mode.
- Cantonese text-to-ID conversion currently runs on the host for ESP32 tests.
  A production device needs an on-chip Cantonese lexicon/normalizer/G2P.
- Real ESP32-S3 memory, RTF, I2S, and correlation results must come from the
  friend/first-board test.

## License

Original code, documentation, sample audio, training orchestration, and the
Cantonese model artifacts in this repository are released under the **MIT
License**.

The upstream Ampixa/sanoTTS trainer and ESPHome component are GPL-3.0 and are
fetched separately by bootstrap; they are not copied into this repository.
See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for model and dataset
provenance.
