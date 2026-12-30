# Stage 3 teacher selection for knowledge distillation

Date: 2026-12-30
Goal: replace from-scratch training of the 1,775,360-param causal factorized CTC student
with knowledge distillation from a strong open Cantonese ASR teacher.

## Candidates inspected

| Model | Licence | Size / runtime | Output unit | Evidence | Role |
| --- | --- | --- | --- | --- | --- |
| `koelony/Qwen3-ASR-0.6B-Cantonese-HK` | Apache-2.0 | 0.6B, 1.57 GB VRAM bf16 on RTX 4060 | HK Traditional Chinese + English code-switch (Han + English) | Card: FLEURS `yue_hant_hk` CER **5.70%**, Common Voice `yue` **5.12%**. Measured here: **3.4% Han CER** on 5 FLEURS dev clips; batch 16 ≈ 0.36 s/clip; full FLEURS train 1,935 rows in 412 s. Pseudo-labels: 1,935 rows / 7.24 h kept, 63,655 syllables, 1,228 English grapheme units; Han CER vs FLEURS text 6.96% (includes digit-format differences); English token recall 61% (143 Latin rows). | **SELECTED — sequence-level teacher** |
| `koelony/Qwen3-ASR-1.7B-Cantonese-HK` | Apache-2.0 | 1.7B bf16 | Han + English | Card: FLEURS **3.89%**, CV **3.94%**; higher accuracy, ~3× slower, needs larger VRAM | Optional higher-accuracy pseudo-labeler; not run in this 8 GB pass |
| `alvanlii/whisper-small-cantonese` | Apache-2.0 | Whisper-small 244M | Han Chinese | Card: CV16 test CER **7.93%** (no punct); trained on CV/Cantonese-ASR/CantoMap/YouTube pseudo-labels | Good lightweight alternative; autoregressive, no CTC frame posteriors, hallucination risk |
| `AlienKevin/whisper-small-jyutping-without-tones-all` | Apache-2.0 | Whisper-small 244M | **toneless Jyutping** text | Trained on CV14 yue+zh-HK + MDCC | Aligns directly with student main head, but has **no tone** supervision; useful for main-head pseudo-label cross-check |
| `ctl/wav2vec2-large-xlsr-cantonese` | Apache-2.0 | Wav2Vec2-large 315M | CTC over 3,580 Han/ASCII tokens | Card: CV test CER **15.36%**. Measured here: greedy predictions on 5 FLEURS dev clips visually close; SER **23.8%** after ToJyutping conversion (152 ref syllables) | **SELECTED — frame-level teacher** for KL on student main head |
| `scottykwok/wav2vec2-large-xlsr-cantonese` | CC-BY-SA-4.0 | Wav2Vec2-large 315M | CTC Han chars | Card: CV test CER 15.11% | Similar to `ctl`, but share-alike licence; not needed |
| `johnyy212/wav2vec2_cantonese_jyut-20hr` | Apache-2.0 | Wav2Vec2-large 315M | CTC jyutping **with tones** (1,333 tokens) | Card reports WER 100%. Measured on 5 FLEURS dev clips: SER **74.8%**, outputs garbled/length-mismatched (e.g. `zi1 bou6 gwo3...`) | **REJECTED** (quality too poor) |
| `hon9kon9ize/wav2vec2bert-jyutping` | CC-BY-SA-4.0, gated | W2v-BERT 600M | CTC jyutping | HF API returns **401 Unauthorized** (manual gate); ideal vocabulary but unavailable; share-alike | **UNAVAILABLE** |
| `JackyHoCL/whisper-large-v3-turbo-cantonese-yue-english` | MITNC-1.0 custom ("MIT + NO CLAUDE", excluded parties) | Whisper large-v3-turbo 809M | Han + English | Card reports strong code-switch; licence excludes parties and is non-standard | **REJECTED** for licence ambiguity |
| `AlienKevin/wordshk_cantonese_speech` (dataset, not teacher) | CC-BY-4.0 | 114,988 rows / ~100 h MP3 | text | Commit history shows `hiujin/...mp3` uploads + `wordshk_hiujin.py` = Microsoft "hiujin" neural TTS output, not human speech | **REJECTED** as training data (synthetic voice provenance) |

## Distillation design implemented

1. **Sequence-level distillation (Qwen3-ASR-0.6B teacher)** — `scripts/teacher_pseudolabel.py`
   transcribes every FLEURS `yue_hant_hk` train clip (all 1,939 rows, including Latin and
   digit rows), converts teacher text into the student factorized units:
   - Han characters → Jyutping syllables via `ToJyutping` (main toneless + onset/final/tone aux)
   - ASCII words → lowercase English grapheme units (student supports `a-z 0-9 ' -`)
   - rows with Arabic digits or unresolvable syllables skipped (4 rows)
   Result: 1,935 rows / 7.2439 h / 63,655 syllables / 1,228 English grapheme units.
2. **Frame-level distillation (ctl Wav2Vec2 CTC teacher)** — `scripts/teacher_ctc_soft.py`
   computes teacher char posteriors at 50 fps, maps each teacher token to the student's
   683-class main vocabulary through a ToJyutping char→toneless-syllable matrix (blank class
   0 absorbs punctuation/specials; digits map to their Cantonese readings; ambiguous
   readings split evenly), resamples linearly to the student's 25 fps frame count, and saves
   float16 `[T_student, 683]` targets (1,935 arrays, 186.65 s total).
3. **Student training** — `scripts/stt_distill_train.py` trains the 1,775,360-param factorized
   causal conv CTC model with:
   `loss = CTC(main) + 0.3·aux_CE(onset/final/tone) + kd_weight · KL(teacher_soft || student_main)`,
   temperature `kd_temp=2.0`, `kd_weight=0.5`.
4. **Student evaluation** — `scripts/stt_eval.py` on FLEURS validation/test human text +
   ToJyutping labels (CER on Han chars, SER/TER on Jyutping, confidence), plus int8 export
   parity.

## Limitations / honesty

- M0 gate is still FAIL/BLOCKED (gold set 0/300, licence ledger, real-device heap/kernel
  benchmark); this distillation run is a real-data research/prototype run, not an M1/M3/M5
  gate pass and not trained on the full target corpus.
- FLEURS text is Standard Written Chinese read by HK Cantonese speakers; ToJyutping readings
  may occasionally differ from the speaker's literary/colloquial reading.
- ctl frame-level teacher is ~15–24% error; its KL term is auxiliary, the stronger signal is
  Qwen sequence-level pseudo-labels. Qwen English recall on FLEURS Latin rows is 61%.
- No trained weights are committed; checkpoints/model blobs stay outside git under
  `D:/stt-data/runs/...`.
