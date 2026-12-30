# Stage 3 real-data distillation and model improvement (2026-12-30 overnight)

Status: research/prototype runs complete or in progress on RTX 4060; **M0 gate still FAIL/BLOCKED**
(gold set 0/300, licence ledger, real-device heap/kernel benchmark). No hardware claim.

## Data and teachers

- Chosen human datasets: **google/fleurs yue_hant_hk** (CC-BY-4.0) and **FLEURS en_us**
  (CC-BY-4.0); **Common Voice yue** (original Mozilla CC0-1.0; obtained through
  `JackyHoCL/common_voice_22_yue` parquet mirror with its own mitnc packaging label; raw data
  stays outside git). MCE quarantined (no licence); wordshk_cantonese_speech rejected
  (synthetic "hiujin" TTS provenance). Details: `docs/stage3-open-dataset-fleurs.md`,
  `docs/evidence/stage3-open-data-and-teacher-2026-12-30.json`.
- Teachers evaluated: `koelony/Qwen3-ASR-0.6B-Cantonese-HK` (Apache-2.0, selected sequence
  teacher), `koelony/Qwen3-ASR-1.7B-Cantonese-HK` (Apache-2.0, optional),
  `alvanlii/whisper-small-cantonese` (Apache-2.0), `AlienKevin/whisper-small-jyutping-without-tones-all`
  (Apache-2.0), `ctl/wav2vec2-large-xlsr-cantonese` (Apache-2.0, frame-level soft targets),
  `johnyy212/wav2vec2_cantonese_jyut-20hr` (rejected: measured SER 74.8%),
  `hon9kon9ize/wav2vec2bert-jyutping` (401 gated, CC-BY-SA; unavailable).
  See `docs/stage3-teacher-selection.md`.
- External advisor loop (authorized Poe on Brave + Muse AI; 3 rounds):
  `docs/stage3-model-improvement-advisors.md`.

## Data mix prepared (outside git under `D:/stt-data`)

| Source | Licence | Clips | Hours | Labels |
| --- | --- | ---: | ---: | --- |
| FLEURS yue train (teacher Qwen0.6B pseudo-labels) | CC-BY-4.0 | 1,935 | 7.24 | 63,655 syllables, 1,228 EN graphemes (4 digit rows skipped) |
| FLEURS en train sample | CC-BY-4.0 | 1,425 | 3.95 | 146,448 EN grapheme units |
| Common Voice yue train + 9 validated shards | CC0-1.0 (mirror label) | 66,862 | 75.29 | human colloquial transcripts (ToJyutping units) |
| **v5 unique total** | — | **70,222** | **86.48** | — |
| FLEURS yue validation_units / test_units | CC-BY-4.0 | 308 / 667 | 0.93 / 2.07 | human text + units; 18/48 Latin rows (100/440 EN units) |
| Common Voice yue test300 | CC0 | 296 | 0.376 | human transcripts |
| FLEURS en validation | CC-BY-4.0 | 343 | 0.877 | eval only |

## Teacher reference metrics (Qwen3-ASR-0.6B, 100 rows each manifest)

| Slice | n | Han CER | MER | English WER | EN recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| FLEURS val+test (1st 100 each) | 200 | 0.0429 | 0.0448 | 0.765 (17 tokens) | 0.963 |
| FLEURS test Latin rows (CS smoke) | 48 | 0.0706 | 0.1023 | 0.818 (77 tokens) | 0.307 |
| Common Voice test300 (first 100) | 100 | 0.0558 | 0.0558 | — | 1.0 |

## Student runs (1,775,360-param factorized causal CTC; input stats mean -8.8721 std 3.9382)

Legend: external FLEURS dev unit CER = greedy main-token edit distance on 120 (or 40/30) speaker-disjoint clips, includes English grapheme targets. Soft decoder = CTC + reverse lexicon beam with soft-tone scoring α=0.25.

| Run | Data / init | Recipe | Result |
| --- | --- | --- | --- |
| v1 | FLEURS Qwen labels 7.24h, scratch; ctl frame-KL | 20 ep, batch8, AdamW 1e-3, aux0.3, KD0.5 T=2 | train loss 0.61, internal holdout 0.288 (leak), external dev toneless SER **0.853** / toned 0.911 / tone acc 0.667 / Han CER 0.931; epoch9 best 0.760, epoch20 0.855; memorized train (SER 0) |
| v2 | FLEURS+CV 15.5h, scratch, no KD | SpecAugment/speed/dropout0.1, aux0.1, lr7e-4 warmup800+cosine, EMA | CTC blank plateau; external unit CER 1.0→0.984, train loss stuck ~6.5; aborted at 2.5 epochs; diagnosis |
| v3 | 25.7h (FLEURS+CV valid0+FLEURS en), init v1 epoch9 | dropout0.15, aux0.2, SpecAugment/speed/noise, lr5e-4, batch16, EMA | external unit CER: ep1 0.695, ep2 0.658, ep3 0.616, ep4 0.575, ep5 0.541, ep6 0.495, ep7 **0.485** (best, raw), ep8 0.493; stopped at ep8/10 |
| v3 soft-tone decoder | v3 ep2/3 checkpoint | soft-tone α=0.2 vs hard lookup | Han CER **0.831 vs 0.906** on 40 dev clips (α=0.25 0.831-0.833) |
| v4 | 58.5h, init v3 best, tone CTC 0.3 | aux0.15 (onset/final only), dropout0.15, lr4e-4, batch16, EMA0.997 | ep1 EMA 0.500, ep2 EMA **0.4895**; on 40 clips toneless 0.45, tone acc 0.534, length ratio 0.856 (deletions up); stopped to try peak-align |
| v5 | 86.5h (added 4 CV shards), init v4 best, peak-frame aux CE | aux0.2, no tone CTC, dropout0.15, SpecAugment/speed/noise, lr3e-4 warmup300+cosine, batch16, EMA0.997, peak-aligned onset/final/tone CE | ep1 unit CER **0.4550**, ep2 **0.4201** (best, raw, saved), ep3 worse (raw 0.477 / EMA 0.443); stopped after ep3; exported `release/stt-v0/model_stt.bin` 1,813,496 B |

## Decoder / runtime changes

- Python: `decode_logits_soft` / `decode_tokens_soft` (soft-tone candidate beam over all 6
  tones; optional tone-CTC pairing), `stt_eval_v2.py` decomposed metrics (Han CER, MER, English
  WER/recall, toneless/toned SER, tone accuracy, ins/del/sub, length ratio).
- C: `stt_decode.c` soft-tone beam (STT_TONE_WEIGHT 0.25), tone probabilities in `stt_token_t`,
  optional tone-CTC finalize; fixed host parity vs Python on a real v4 int8 model + FLEURS
  validation clip: mel max_abs 5.5e-5, logits cos 1.0, tokens match, text match
  (`docs/evidence/stage3-m4-c-host-parity-soft-2026-12-30.json`).
- Firmware compile/link check after C changes with ESP-IDF v5.5.3 + temporary compile stubs:
  exit 0, app 0xe1160 = 922,976 B; compile-only caveat (not v6.1/hardware).

## Final v5 evaluation (checkpoint `best.pt` epoch 2 / step 8778, soft-tone α=0.25, unless noted)

| Slice | n | Han CER | MER | EN recall | Toneless SER | Toned SER | Tone acc | Length ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FLEURS validation_units (all) | 308 | 0.7400 | 0.7448 | 0.942* | 0.4106 | 0.6600 | 0.5964 | 0.968 |
| FLEURS validation_units (first 100, hard-tone decoder) | 100 | 0.7917 | 0.8317 | 0.950 | 0.4173 | 0.6624 | 0.5881 | 0.820 |
| FLEURS test_units (all) | 667 | 0.7425 | 0.7485 | 0.928* | 0.3899 | 0.6465 | 0.6018 | 0.975 |
| FLEURS validation Latin-only CS smoke | 18 | 0.8200 | 0.8219 | **0.000** | 0.5093 | 0.7827 | 0.5492 | 1.059 |
| FLEURS test Latin-only CS smoke | 48 | 0.8542 | 0.8648 | **0.000** | 0.5299 | 0.7767 | 0.5541 | 0.967 |
| Common Voice test300 | 296 | **0.5995** | 0.5993 | 0.997* | **0.3023** | 0.5200 | 0.7027 | 0.986 |
| int8 model_stt.bin on FLEURS val (first 30) | 30 | 0.7427 | 0.7464 | 0.967* | 0.3831 | — | 0.5635 | — |
| FLEURS en_us validation (first 100) | 100 | n/a | 1.1458 | **0.000** | — | — | 0.973 | — |

`*` English recall on mostly-Cantonese slices has very few refs; on CS slices (100/440 English units)
the student emitted almost no usable English (pure-English clips produce mangled graphemes, e.g.
`seteceteseseneeante`), so **English code-switching is not solved**.

## Honest limitations

- v5 (86.5h) still does **not** reach daily-HK usability/20-30% CER: FLEURS test Han CER 0.743,
  CV test300 Han CER 0.600, toneless SER 0.39/0.30, tone accuracy ~0.60/0.70; strong improvement
  from v1 (external toneless SER 0.85, Han CER 0.93) but not production-ready. Planned next steps:
  onset+toned-final single CTC head, dilation/lookahead, real HK casual recordings, stronger
  Qwen1.7B labels/English data, MCE only if licensed, ESP32 int8/esp-nn hardware benchmark.
- FLEURS Latin rows are proper-noun-heavy written text read aloud, not daily spontaneous HK
  code-switch; code-switch metrics are directional only. Teacher itself has only 30.7% English
  recall on those 48 rows (77 English tokens).
- `release/stt-v0/model_stt.bin` (1,813,496 B) is committed as the best experimental weights;
  M0 gate remains FAIL/BLOCKED; no hardware/IDF v6.1 run.

## 2026-12-31 refinements R1/R2/R3 + COM6 hardware smoke

- R1 (`stt-r1-en`): fixed trainer repeat bug (`fleurs_en_train` was repeat=1; now
  `repeat-fleurs-english`), fine-tuned v5 on 22.95h subset with English 4x, lr2e-4,
  1 epoch. dev120 unit CER 0.4507; FLEURS test Han CER 0.7318, CV300 0.5947, tone up;
  English still fails (pure EN WER 1.0, CS recall 0). 
- R2 (`stt-r2-en`): English 8x from R1, 1 epoch; FLEURS test Han CER 0.7247, CV300 0.5978,
  val CER 0.553, English recall 0.0003; rejected for Cantonese regression/English failure.
- R3 (`stt-r3-polish`): clean low-LR (8e-5), no SpecAug/speed, dropout 0.05, 1 epoch from R1
  best; selected. dev120 unit CER 0.4167. Final evals: val308 Han CER 0.7220/MER 0.7611/
  toneless 0.3914/tone 0.6428; test667 Han 0.7162/MER 0.7484/toneless 0.3696/tone 0.6420;
  CV300 Han 0.5792/MER 0.5800/toneless 0.2713/tone 0.7250; CS test48 Han 0.7865/EN recall 0.0;
  EN val100 WER 1.0. Int8 model bin 1,813,496 B; model-bin val30 Han CER 0.7270; C/Python
  parity pass (mel/logits cos 1.0, tokens/text match).
- Hardware COM6: flashed Stage 3 test app (IDF 5.5.3 + TTS stub -> no sound) + Stage 3
  partition table + R3 int8 model + LM. Fixed log stack 6144, STT stack 24576,
  mbedtls streaming hashes, stt_partition mapped size. Boot `stt init ok` stack=24576;
  micprobe rms=257; sttprobe heap; listen VAD/encode works (ambient tokens 0; RTF ~3.53
  => too slow scalar C); version/g2p/stop text paths pass. Full 16MiB board backup at
  `D:/stt-data/board/board-com6-backup-2026-12-31.bin` sha256 60b1a13f...
  Evidence: `docs/evidence/stage3-m5-com6-hardware-2026-12-31.txt`,
  `docs/evidence/stage3-real-data-refinements-2026-12-31.json`.
