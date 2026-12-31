# External advisor review — improving the Stage 3 STT student for daily HK Cantonese+English

Date: 2026-12-30 (Wed asleep; authorized use of Poe on Brave and Muse AI)
Status: Round 1 collected from two external advisors; Round 2 follow-up sent to Gemini-4-Neon on Poe.

## Context sent to advisors

- Student: 1,775,360-param causal depthwise-separable conv CTC (d=256, 5 blocks, k=5, expansion 2,
  two stride-2 convs → 25 fps); factorized heads main 683 (blank + 644 toneless + 38 English
  graphemes), aux onset 21/final 55/tone 7; int8 per-output-channel; 2 MB flash budget.
- Teachers/data: Qwen3-ASR-0.6B-Cantonese-HK (Apache-2.0, FLEURS card CER 5.70%; 7.24 h FLEURS
  train pseudo-labels), ctl/wav2vec2-large-xlsr-cantonese char CTC (CV CER ~15%, measured SER
  23.8%) frame-KD, FLEURS yue_hant_hk (CC-BY-4.0, 11.06 h).
- Round-1 run: 20 epochs/4460 steps, batch 8, AdamW 1e-3, loss = CTC + 0.3 aux + 0.5 frame-KL
  (T=2). Train loss 0.61, val loss 2.66; internal holdout unit CER 0.288 but external FLEURS dev
  (30 clips) greedy toneless SER 0.853, toned SER 0.911, tone acc 0.667, lexicon Han CER 0.931,
  predictions ~40% short; training clips memorized (SER 0.0).

## Advisor 1 — Gemini-4-Neon via Poe (`https://poe.com/Gemini-4-Neon`, chat Cantonese English ASR Review)

1. Diagnosed likely causes of 0.29 vs 0.91 gap: aux tone spike lag, decoder/LM bug, frontend
   mismatch, speaker leakage in random holdout. Recommended isolation checks; after our round-1
   diagnostics the measured external toneless SER 0.853 proved acoustic generalization is the main
   gap (not lexicon/tone lag; train clips memorize at SER 0.0).
2. Kill frame-level wav2vec2 KL (weak teacher, polyphone corruption, bidirectional/causal timing
   conflict, no English); use Qwen3-ASR-1.7B sequence-level pseudo-labels instead.
3. Consider single CTC head (20 onsets + ~290 toned finals + 128 English BPE) to remove forced-
   alignment aux heads and spike-lag bugs; vocabulary could shrink from 644 toneless to common ones.
4. Encoder: increase context with dilated/lookahead or non-causal convs (half-duplex allows
   200-400 ms lookahead), d=192 + 9-10 blocks k=11 as an option; SpecAugment (2 freq masks ≤10
   bins, 2-3 time masks ≤10% length), 3-way speed perturb, gain jitter, noise/RIR, dropout 0.15,
   AdamW wd 0.01, cosine + warmup, effective batch 32-64, EMA.
5. Decoder: CTC prefix beam search + soft-tone lexicon scoring (never hard-reject tone; HK tone
   mergers penalties) + pruned 3-gram YUE+EN LM; English daily word list to snap spellings.
6. Data: Common Voice yue CC0 (~100 h) backbone, label with Qwen3-1.7B and filter by CER agreement;
   15-30 h clean English (CV-en/LibriSpeech) or audio-spliced code-switch; MCE quarantine until
   licence clear; FLEURS train secondary, dev/test frozen; record 2-5 h real HK casual audio.
7. Code-switch eval: frozen 3-tier suite (FLEURS dev/test, CV yue test, in-domain HK CS test);
   report MER, Han CER, English WER, toneless vs toned SER, switch-point error, deletion/insertion.
8. Do NOT waste time: weak wav2vec2 KL, forced-align aux heads, tuning on 7.2 h, direct Han CTC
   head, transformers/attention on S3, strict 0-ms causal convs, tone accuracy chasing before data.
9. Also flagged ESP32 int8×int8 vs int8 weights/fp32 activations compute risk; benchmark PIE/esp-nn
   early and consider QAT.

## Advisor 2 — Muse AI "阿福" (`https://muse.ai/thread/new`)

Consensus with Gemini:
- Biggest bottleneck is data volume/speaker diversity + receptive field (~0.8 s) + frame-KD token
  mismatch, not epochs. Target realistic milestone: FLEURS/CV read-speech SER 0.35-0.45 first, then
  real-device casual test; don't use 20-30% Han CER as immediate pass/fail.
- First short ablations: turn off frame-KL (KD=0; if any 0.05-0.1), lower aux CE 0.3→0.1 or 0,
  measure blank probability + prediction/reference length ratio + ins/del/sub.
- Augmentation: SpecAugment (2 freq masks ≤12 bins, 2 time masks ≤0.15-0.2 s), speed perturb
  0.9/1.0/1.1, gain ±6 dB, random EQ/band-pass/mild clipping, noise p~0.5 SNR 5-20 dB, RIR p~0.3,
  small pitch shift (±1 semitone small fraction); dropout 0.1-0.2, weight decay 0.01-0.05, EMA,
  early stopping on val SER.
- Data: expand to CV yue (~100 h), speaker-disjoint train/dev/test, cap per speaker; prefer human
  GT for FLEURS/CV, Qwen for normalization/hard rows; FLEURS upsample 2-3x; clips 1-15 s; record
  real INMP441 dev set later.
- Architecture: d=192 + 8-10 dilated depthwise blocks (dilations 1,1,2,4,8,4,2,1) with optional
  4-6 frames lookahead; consider F0/delta-F0/energy channels; prune rare toneless classes (~400-450
  covering 99%) to free budget. Keep tone head + decoder scoring; don't move tone into main vocab.
- Decoder: CTC prefix beam search tuned on dev; lexicon path score uses tone/onset/final scores;
  char bigram/trigram HK colloquial+code-switch LM; allow unknown/OOV; English word trie + word
  bonus.
- Code-switch data: don't use MCE until licence clarified; add 10-20% pure English utterances
  (CV-en/LibriSpeech); bilingual TTS synthetic CS ≤20-30% or record real HK sentences; avoid
  speaker-splicing shortcut; build 200-300 utterance multi-speaker CS test set.
- Training recipe: effective batch ~32 (grad accumulation), LR 5e-4-1e-3, warmup ~2000, cosine to
  5%, clip 1.0, 30-50 epochs on 100 h, EMA + early stopping, cache mel float16, duration bucketing.
  Loss CTC 1.0 + aux 0.1 + frame-KD 0 baseline; Qwen 1.7B sequence-level pseudo-label better.
- Avoid: d=320/384 on small data, FLEURS test tuning/speaker leakage, synthetic reported as real,
  only Han CER, MCE before licence, assuming int8 retains accuracy untested.

## Actions taken from advice (round 1 → v2)

- Confirmed acoustic generalization issue; stopped using internal random holdout as quality signal.
- Dropped frame-KL; aux weight 0.1; added SpecAugment, feature noise, speed perturb, dropout,
  AdamW wd 0.02, warmup + cosine, EMA, duration bucketing, float16 feature cache.
- Built combined training set: FLEURS Qwen teacher 7.24 h (2x repeat, English rows 8x) + Common
  Voice yue train human transcripts 8.22 h = ~15.5 h unique; dev/test frozen external.
- Kept existing factorized vocab/C runtime for now (single-head redesign/dilation pending evidence;
  would require C runtime + host parity rewrite).
- Not yet done: 100 h CV download (only 21 h mirror parquet fetched), English corpus, Qwen 1.7B,
  real-mic code-switch set, ESP32 hardware benchmark.

## Round 2 follow-up (after measured diagnostics: external FLEURS dev greedy toneless SER 0.853, train clips SER 0.000; overfitting/generalization confirmed)

### Gemini-4-Neon (Poe) round 2

- Pause before long overnight run; fix: (1) per-utterance CMVN / avoid BatchNorm running-stat drift (we use LayerNorm + global fixed mean/std, no per-utterance CMVN yet — flagged risk for unseen speaker gain/channel shift); (2) use all speaker-disjoint CV hours on disk instead of only 8.22h, cap per speaker; (3) cut repeats (FLEURS 1x, English rows 2-3x max); (4) dropout 0.15-0.2, effective batch 32 via grad accumulation, log external FLEURS dev + CV dev greedy SER per epoch; feature-axis speed perturb acceptable tonight but waveform speed perturb better in v3.
- Do not judge at epoch 2-3: 800-step warmup ends at epoch ~1.2; from-scratch CTC + SpecAugment needs 15-25 epochs. Abort only if train loss <1.0 while dev SER flat/rising.
- If still >0.6 after convergence: highest ROI = 40-60h speaker-diverse CV yue (cap client_id); dilation/lookahead only ~10-20% relative; vocab decomposition (onsets + finals) zero-download alternative.
- Decoder quick wins (<30 min): CTC blank logit penalty δ 0.3-1.5 for deletions (tune dev); soft tone scoring alpha 0.2-0.3 (never hard tone reject; HK tone merger penalties); run-averaged tone aggregation [t-1..t+1] or full non-blank run; skip English word bonus until more English data.
- Code-switch reporting: 48 test / 18 dev FLEURS Latin rows are directional only (proper-noun heavy, wide CI); report counts + 95% bootstrap CI, EN grapheme CER + word WER + EN emission recall, separated from Cantonese-only; no product claim until 200-300 utterance 5+ speaker HK colloquial set.

### Muse AI "阿福" round 2

- Recipe broadly right; do not stop. English 8x repeat too much: repeats don't add data; cap 2-3x and use FLEURS en_us for gap. FLEURS 2x repeat counts as double epoch. Dropout 0.1 low with prior train SER 0.000; next run 0.15-0.2. Feature-axis speed perturb distorts formants/pitch; use waveform resample when possible. Eval both raw and EMA every half epoch; EMA 0.999 horizon ~1000 steps at batch16 lags early; raw may be better early. Use dev SER not loss for checkpoints.
- If SER >0.6 after 2-3 epochs: highest ROI is unique data, not architecture (15h from-scratch CTC SER ~0.6 is expected; dilation/lookahead second priority). Use remaining CV yue data, relax filter if needed, speaker-cap; use Qwen1.7B agreement filter; more unvalidated CC0 clips if needed.
- Tone decoder: don't use single spike frame; don't average entire run; take top 2-3 main-posterior frames in the emitted run and average tone log-prob. Soft lexicon scoring CTC + λ_tone*logP_tone(alpha 0.2-0.5) tuned on dev; onset/final small weight after validating tone; dev 30 clips noisy, don't over-tune.
- Code-switch: do NOT call 18+48 FLEURS Latin rows a code-switch benchmark; label as "Latin-containing read speech" with counts, EN token/grapheme total, speaker count, EN span CER, deletion rate, clip-bootstrap 95% CI; Cantonese-only and Latin-containing separate; test 48 only once.
- English supervision: FLEURS en_us CC-BY-4.0 2-4h (~10-15% mixture); more with Common Voice en CC0; LibriSpeech only small supplement.
- Also: separate CV dev/FLEURS dev; if CV better than FLEURS = domain/speaker gap; if both bad = capacity/training.

## Actions taken after round 2

- Prepared FLEURS en_us subset: 634 train clips / 1.74h / 64,238 English grapheme units + 343 validation / 0.88h (eval only).
- Downloaded extra CV yue validated shards: `validated0_00001`, `validated0_00002`, `validated1_00000`, `validated1_00001` (+4 shards, ~34h raw; being prepared).
- Stopped v2 from-scratch run at epoch ~2.5 because external FLEURS unit CER stayed 0.98-1.0 and CTC loss plateaued ~6.5 (no KD warm start). Diagnosed optimization plateau.
- Started v3 fine-tune from v1 best external checkpoint (`epoch_009.pt`, toneless SER 0.760 vs epoch20 0.855) on 25.7h mixed data (FLEURS + CV train + CV validated0 + FLEURS en) with no repeats, dropout 0.15, aux 0.2, SpecAugment/speed/noise, cosine lr 5e-4, batch 16, EMA. Epoch 1 external FLEURS dev unit CER (main, includes English units) = **0.695 EMA / 0.732 raw** (from 0.760 v1), train loss ~4.8 and falling.

## Round 3 follow-up (v3 epoch2 results: external unit CER 0.658 EMA, toneless SER 0.651, toned SER 0.839, tone acc 0.49, length ratio 0.96, Han CER 0.903; blank penalty/tone run averaging ineffective; tone head argmax peaks at main spike)

### Gemini-4-Neon (Poe) round 3
- Proceed with v4 on 56.3h (6-8 epochs, cap per client_id). Do not change architecture/vocab mid-flight: deletions fixed (length ratio 0.96), SER 0.76→0.65 in 2 epochs with loss falling. Switch to onset+toned-final/lookahead only if v4 plateaus >0.45 toneless SER.
- Tone accuracy fix: replace spike-aligned tone loss with separate tone CTC loss (weight 0.3-0.5); on next scratch run append log-F0/Δ-F0/voicing features.
- Soft-tone lexicon scoring now: score candidates over all 6 tones with logP(syl)+α·logP(tone), α=0.15-0.25; hard lookup discards >50% of correct toneless syllables at 0.49 tone acc.
- Forced-align spike tone bug: noisy targets at 0.65 SER supervise tone head on wrong frames; CTC spikes fire near onset before vowel F0 completes; separate tone CTC fixes both.

### Muse AI round 3
- Proceed v4 on 56.3h from v3 best 6-8 epochs; CER still falling and deletions fixed; don't change architecture yet or attribution of gains is lost.
- Tone accuracy order: normalized logF0+ΔF0 features > separate tone CTC head > aux weight tuning. Soft lexicon doesn't improve accuracy, only uses uncertainty; try with small λ on dev sweep.
- Main Han CER driver is SER 0.65, not decoder; suspicious forced-align offset / onset spike vs rhyme tone realization. Sweep -2..+2 frame shift; check tone mapping (entering tones).

## Actions after round 3
- Implemented separate tone CTC loss (`--tone-ctc-weight 0.3`) in `scripts/stt_train_v2.py` (aux CE now onset/final only when tone CTC enabled).
- Implemented soft-tone lexicon beam decoder in Python (`decode_logits_soft` in `scripts/stt_decode.py`, tone_weight 0.25 default) and C (`stt_decode.c` soft-tone candidate beam + tone-CTC pairing/finalize in `stt_ctc_finalize`, `STT_TONE_WEIGHT 0.25`).
- Measured Python soft-tone on v3 epoch2/3 checkpoint: Han CER 0.906 hard → **0.831 soft** (α=0.2) on 40 dev clips; retained.
- Launched v4 fine-tune on **58.53h unique** (FLEURS yue 7.24h + FLEURS en 3.95h + 6 CV yue shards 47.34h) from v3 best (unit CER 0.485), tone CTC 0.3, aux 0.15, dropout 0.15, SpecAugment/speed/noise, lr 4e-4 cosine/warmup400, batch16, EMA 0.997.

## Round 4 (2026-12-31, Mac): live device failure attribution — GPT-6.3-Astra & Gemini-4-Neon on Poe

Context sent: current R3 model (1.78M conv-CTC, factorized heads, 86.48h: FLEURS yue 7.24h Qwen
labels + FLEURS en 3.95h + CV yue 75.29h; FLEURS Han CER 0.7162, CV test300 Han CER 0.5792,
toneless SER ~0.37, tone acc ~0.72, English recall 0), plus live device: 3s PCM wrong text
("過都好好奇件解你"), live INMP441 Listen dur 3.3s with tokens=0/2-char gibberish and
mic_overruns=104 (ring 1.02s), ambient micprobe rms=307/peak=3557. Mac M2 16GB has only
CV 10h subset + jyutping manifests, no FLEURS/teacher/checkpoints/torch.

### GPT-6.3-Astra (Poe)
- Failure attribution (engineering estimates): live tokens=0 ~85% runtime/audio, 15% model;
  live 2-char gibberish ~65% runtime, 35% model; PCM replay wrong text ~90% model;
  English failure ~90% model. mic_overruns=104 is the strongest runtime evidence.
- Before retraining: (1) record raw PSRAM mic WAV (VAD off) and replay the exact WAV through
  host R3 / ESP32, compare features/logits; (2) eliminate overruns (dedicated high-priority
  I2S task, ring 4-6s, target zero drops, streaming RTF <1); (3) restore VAD with 300ms
  pre-roll/600ms tail and finalization flush; (4) isolate decoder via oracle input.
- Retraining: do NOT train mac from scratch on 10h CV; use Mac for preprocessing/decoder
  experiments, keep production training on RTX 4060. Exact next experiment R3.1: fine-tune
  R3 checkpoint 5 epochs at 0.1x LR with ~10h manually transcribed conversational HK Cantonese
  (incl. 3h English code-switch), mix 50% existing Cantonese / 25% conversational / 15% CS /
  10% English, noise/RIR/gain aug; gates: 500-utterance speaker-disjoint daily-HK test,
  >=15% relative CER reduction, English recall >=30%, CV CER regression <=2pp. Then ablate
  dilation [1,2,4,2,1] + 120-200ms lookahead keeping <=2 MiB int8; defer head redesign.
- INMP441 traps: L/R GND=left, VDD=right; capture stereo initially and inspect both channels;
  Philips 32-bit slots with correct signed 24-bit extraction. Ambient RMS 307 proves neither
  channel nor SNR.
- Immediate action: VAD-off capture-only WAV, offline replay. No retraining until that passes.

### Gemini-4-Neon (Poe, same thread as rounds 1-3)
- Live mic failure ~85% runtime/audio: mic_overruns=104 in 3.3s drops chunks and destroys CTC
  continuity; clean 3s PCM ("過都好好奇件解你") is phonetically close to "我都好好奇點解你"
  so the int8 model can hear clean Cantonese; offline 58-72% CER vs 20-30% target is 100%
  model/LM/data.
- Before retraining: eliminate overruns (target 0, pin I2S reader Core0 high priority, ASR on
  Core1, PSRAM raw buffer); capture and replay live PCM with frame-by-frame mel/logit parity;
  add pruned 2-4MB HK Cantonese bigram/trigram LM in PSRAM for beam rescoring.
- Retraining: Mac M2 10h CV is pointless (overfit/regress); stay on Windows RTX 4060 86h+.
  Next experiment: dilated convs (1,2,4,2,1) + 3-4 frames (120-160ms) lookahead + SE <=1.8M
  params, RIR/noise aug; vocab onset(21)+toned-final(~290) single CTC; add colloquial HK
  speech + synthetic Cantonese+English spliced utterances (3.95h pure EN alone won't cause
  code-switching). Success metric: CV test300 toneless SER <0.25 (from 0.37), Han CER <0.35
  (from 0.58) with LM.
- INMP441 traps: DMA starvation; L/R slot mismatch (reads Hi-Z floating noise, matching low
  rms=307/peak=3557); 24-in-32 shift error; INMP441 DC offset needs ~60Hz high-pass filter.

### Measured on device immediately after round 4 (2026-12-31)
- Stereo micprobe (new): **Left active** `mean=20 rms=1215 peak=29899`; **Right flat** `mean=0 rms=0 peak=0`.
  So L/R slot was NOT the issue; current mono-left selection is correct.
- Changes applied: mic ring 1.02s -> 8.2s (`AUDIO_IN_RING_SAMPLES=131072`, PSRAM 256 KiB);
  ~60Hz one-pole high-pass / DC blocker in `audio_in.c`; partial soft-tone decode throttled
  to ~3/s in `stt.c`; stereo L/R `micprobe` (low-DMA config) for diagnosis.
- Build IDF v6.1 + app-only flash OK; boot `stt_available=1`, arena=88000, TTS `say 你好`
  underruns=0; ambient 4.5s Listen => `mic_overruns=0`, `noise_db=-39.9`.
- Live user speech Listen after these changes: pending Wed test.
- Decision: do NOT retrain on Mac (both advisors: 10h CV M2 pointless; missing FLEURS/86h
  labels/checkpoints). Continue on-device runtime verification first; production retrain
  path stays Windows RTX 4060 + additional conversational HK Cantonese/English CS data.
