# Data and model provenance

## Cantonese student data

- Teacher model: `jmtl/hk-cantonese-cc0-qwen3-tts` v0.0.6
- Base: Qwen3-TTS 1.7B Base, Apache-2.0
- Baked donor voice: Common Voice CC0
- Generated rows: cleaned with Whisper and duration/text agreement checks
- Final MFA-aligned rows: 3,870
- Alignment: Montreal Forced Aligner with a Cantonese onset/final lexicon
  derived from Jyutping
- Targets: frozen Vocos mel-100 plus frozen-Vocos reference waveforms

The 1.7B teacher weights and raw generated corpus are not stored in Git.

## Cantonese checkpoints

- Duration: `models/cantonese/duration-mfa-trim.pt`
- Acoustic: `models/cantonese/acoustic-weighted5k.pt`
- Device decoder: `models/decoder/decoder-public.pt`

The acoustic student was trained with Cantonese replay and added clean
punctuation/long-sentence data. The selected checkpoint is weighted-5k, chosen
by held-out ASR instead of training loss.

## English front

The bilingual preview uses the public en_US E12-nano front lineage from
Ampixa sanoTTS. The 62-token mapping and eSpeak rewrite rules follow the
upstream `nano_g2p_table.h` contract.

## Third-party code

- Upstream sanoTTS repository: GPL-3.0
- fetched separately at pinned commit
  `fda16d2e12deff2bafa9214db26bcff4329b3d5a`
- Vocos model: MIT, downloaded by bootstrap
- Python packages retain their own licenses

See the root `THIRD_PARTY_NOTICES.md` for the complete notice.
