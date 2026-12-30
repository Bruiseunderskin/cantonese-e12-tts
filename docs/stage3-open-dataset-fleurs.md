# Open Cantonese speech dataset used for Stage 3 real-data training

Date: 2026-12-30
Status: Downloaded and prepared outside the repo (no audio/transcripts committed).

## Chosen dataset: `google/fleurs`, config `yue_hant_hk`

- Source: https://huggingface.co/datasets/google/fleurs (parquet-data/yue_hant_hk)
- Licence: **CC-BY-4.0** (declared in the dataset card; attribution: FLEURS, Conneau et al., 2022,
  "FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech")
- Nature: human-read Cantonese (Hong Kong) speech, 16 kHz mono WAV, train/dev/test splits.
- Raw split sizes from the TSV/parquet metadata: train 1,939 utterances / 7.26 h,
  validation 362 / 1.14 h, test 819 / 2.65 h (**11.06 h total**).
- Completely external to the repo; downloaded to `D:/stt-data/fleurs-yue` and prepared to
  `D:/stt-data/fleurs-yue/prepared` (manifests + extracted WAVs). Nothing from the dataset is
  committed to git; only aggregate metrics may go into `docs/evidence/`.

### Filtering for the first real-data run

`scripts/fleurs_prepare.py` keeps rows with no ASCII letters/digits and at least one CJK
character where ToJyutping resolves every CJK char. English words and digits are skipped for
this run because their acoustic realisation (code-switch/digits) is not yet supervised; see
ADR 0008.

| Split | Kept rows | Kept hours | Syllables | Skipped Latin | Skipped digits | ToJyutping misses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 1,433 | 5.1226 | 45,612 | 146 | 360 | 0 |
| validation | 290 | 0.8659 | 9,209 | 23 | 49 | 0 |
| test | 619 | 1.8975 | 20,447 | 73 | 127 | 0 |

Labels are Cantonese Jyutping from `ToJyutping.get_jyutping_list` for the written Chinese text.
The text is written Standard Chinese read aloud by Hong Kong Cantonese speakers; readings may
occasionally differ from dictionary readings (literary vs colloquial), which is an acknowledged
label-noise source for this smoke run.

### Provenance checks and rejected alternatives

- `AlienKevin/wordshk_cantonese_speech` (CC-BY-4.0, 114,988 rows) was inspected and rejected:
  its Hugging Face commit history shows uploads under `hiujin/...mp3` and the collection code
  `wordshk_hiujin.py` points to Microsoft "hiujin" neural TTS output, i.e. synthetic voice audio
  rather than human recordings, with unclear voice-output licensing. It was deleted after
  inspection and NOT used for training.
- `AlienKevin/mixed_cantonese_and_english_speech` has no licence field in its dataset card
  (3.74 GB); not used because permission is unclear.
- `CanCLID/zoengjyutgaai` (CC0) is text/segmentation data; `hon9kon9ize/zoengjyutgaai_saamgwokjinji`
  is smaller storytelling audio (CC0/apache). Kept as a fallback if FLEURS proves unsuitable.
- `Multilingual-NLP/YUE-PUB-Speech` is an Apache-2.0 pragmatic-understanding benchmark, not an
  ASR training corpus.

## Reproduce download/prepare

```
python -m pip install soundfile ToJyutping
python scripts/fleurs_prepare.py --src D:/stt-data/fleurs-yue --out-dir D:/stt-data/fleurs-yue/prepared
```

Raw parquet/TSV files were fetched from
`https://huggingface.co/datasets/google/fleurs/resolve/main/parquet-data/yue_hant_hk/...`
and `.../data/yue_hant_hk/{train,dev,test}.tsv` by the session; they stay outside git.

## 2026-12-30 later additions for v3/v4 (real-data distillation)

Because FLEURS yue alone (7.24h) overfits to its read-speech speakers, we added:

1. **Common Voice yue** (Mozilla Common Voice, original licence **CC0-1.0**; downloaded via
   `JackyHoCL/common_voice_22_yue` parquet mirror whose card adds a `mitnc-1.0` packaging
   label — used as a public dataset per Wed's approval; note both cards' provenance and do
   not redistribute the raw audio).  Human transcripts are colloquial HK Cantonese; converted
   to student units with ToJyutping.  Prepared clips/audio stay outside git under
   `D:/stt-data/cv-yue/prepared`:
   - `train` split: 7,366 clips / 8.2214h / 76,172 syllables (53 skipped OOV).
   - `validated0` shard: 6,610 / 8.4958h / 67,193 syl.
   - `validated0_00001`: 6,606 / 7.9413h; `validated0_00002`: 6,608 / 7.4645h;
     `validated1_00000`: 6,623 / 7.4993h; `validated1_00001`: 6,598 / 7.7174h.
     (Total CV prepared for v4: 40,411 clips / 47.34h unique.)
   - `test300`: 296 clips / 0.3755h deterministic sample (seed 123) from CV test split for eval.
   English in CV yue is rare (~0.1% rows with ASCII letters).
2. **FLEURS en_us** (`google/fleurs`, CC-BY-4.0) for English grapheme supervision:
   - `prepared4h/train`: 1,425 clips / 3.9467h / 146,448 English grapheme units (sampled 1,800 of 2,602 rows; 166 digit rows skipped).
   - `prepared4h/validation`: 343 clips / 0.8773h (eval only).
3. **FLEURS yue code-switch slices** (human `raw_transcription`, no digits):
   - `validation_units.jsonl`: 308 clips / 0.9259h, 18 Latin-containing rows / 100 English grapheme units.
   - `test_units.jsonl`: 667 / 2.073h, 48 Latin-containing rows / 440 English grapheme units.
   - `validation_cs.jsonl` (18 rows) and `test_cs.jsonl` (48 rows) are directional
     "Latin-containing read speech" smoke slices, NOT a daily HK spontaneous code-switch
     benchmark (per round-2/3 advisor caveat).

MCE (`AlienKevin/mixed_cantonese_and_english_speech`, no licence field; `JackyHoCL/cleaned_...`
MITNC-1.0) remains **quarantined** and was not used for training or evaluation.

v4 unique training mix (58.53h): FLEURS yue teacher labels 7.24h + FLEURS en 3.95h +
CV train/validated0/4 validated shards 47.34h.
