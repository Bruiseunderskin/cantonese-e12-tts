# Stage 3 STT Licence Ledger

日期：2026-12-30  
來源：`~/Downloads/cantonese-stt-s3-plan-adr.zip`（已複製到 `docs/stt-plan/`）、repo 現有 licence 檔、本機檢查；新增候選 dataset 見 `docs/stage3-dataset-options.md`。  
狀態規則：**clear** = licence evidence present; **review** = needs licence text/legal check; **excluded** = not used until resolved; **blocked** = cannot obtain/use under current rules.

| Item | Intended use | Licence / terms (source) | Evidence in repo | Status | Unblock / action |
| --- | --- | --- | --- | --- | --- |
| Common Voice Cantonese `yue` validated ~203.39 h | Main train/eval | Plan says CC0 dataset; download requires account + 18+ + no-rehost terms | `docs/stt-plan/plan/things-needed.md`; no local corpus | **blocked** | Wed approves eligible account + terms; download legally, no rehost; record acceptance date |
| Common Voice `yue` test set | Held-out CV test | Same terms as CV | same | **blocked** | Same as above; do not use unapproved mirror |
| WenetSpeech-Yue ~21,800 h | Research only | Plan reports Apache vs CC BY-NC conflict | `things-needed.md`; ADR 0003 | **excluded** | Verify actual dataset licence; until then exclude from product track |
| MDCC | Possible eval/data | Plan: licence-gated | `things-needed.md` | **excluded** | Verify licence before any download/use |
| zh-HK ~108 h | Possible data with low weight | Plan: written-style; licence not attached | `things-needed.md` | **review** | Verify licence + domain fit before use; likely exclude |
| Self-recorded HK daily set (200+50+50) | Gold/test set | Consent-bound, not collected | `pre-mortem.md`; no recordings in repo | **blocked** | Recorder consent form + 300 recordings + speaker split |
| Existing TTS host samples (6 FLAC, 27.01 s) | None for STT train | Project output samples; no speech corpus | `release/cantonese-e12-weighted5k-int8/samples/*.flac`; `afinfo` | **not training data** | Do not treat as real speech corpus |
| ToJyutping 3.3.0 | Jyutping labels/G2P | BSD-2-Clause; data credit canto.hk | `firmware/main/third_party/ToJyutping-3.3.0-LICENSE.txt`; `release/g2p-dict-v1/manifest.json` | **clear (repo provenance)** | Keep licence/notice; downstream label attribution review |
| Existing G2P dict `dict_v1.bin` | Han→Jyutping forward labels | Derived from ToJyutping 3.3.0; manifest says BSD-2 | `release/g2p-dict-v1/manifest.json`; `docs/adr/0001-on-device-g2p.md` | **clear for repo use** | Not a reverse lexicon/LM; new reverse data needs its own row |
| sanoTTS runtime / TTS model | Coexistence, no STT reuse yet | Upstream GPL-3.0 + MIT file split; model provenance in `docs/provenance.md` | `firmware/vendor/sanotts/`; `THIRD_PARTY_NOTICES.md` | **review for STT reuse** | Do not copy Oido/GPL code or weights into STT without licence decision |
| Qwen3-ASR-0.6B | Primary teacher labels | Plan says Apache-2.0; teacher output rights not verified | `things-needed.md`; ADR 0003 | **review** | Verify model card/licence + output redistribution/use rights; no download yet |
| SenseVoiceSmall | Cross-check teacher | Plan says FunASR Model License v1.1; no licence text | `things-needed.md` | **review** | Read licence; decide whether allowed for pseudo-labels; no download yet |
| Oido | Prior art/runtime ideas | Engine GPL-3.0; weights per-file verify | `docs/stt-plan/plan/prior-art.md` | **review** | Borrow concepts only; no code/weights copy without licence |
| Tiny phoneme TCN | Prior art | Licence unknown | `prior-art.md` | **excluded** | Verify licence; not adopted |
| Synthetic TTS augmentation | Augmentation only | Consent-bound; source voice/provider rights not documented for STT | `things-needed.md`; ADR 0003 | **review** | Define consent/voice rights; never replaces real data |
| Kaggle notebooks/data/GPU | Training compute | Kaggle terms; account credentials exist but use approval missing | `~/.kaggle/credentials.json` exists; no kaggle package | **blocked** | Wed approves account/use + dataset terms; no upload of raw audio |
| Cloud LLM (M6) | Text-only dialogue | Provider terms/API key not selected | ADR 0007; no implementation | **blocked** | Select provider, approve terms/cost, store key outside git |
| ESP-DL / ESP-PPQ / ESP-NN | Runtime/quantization | Component licences not installed/audited in this repo | IDF v6.1 components check found none | **review** | Licence review + explicit install approval; audit operator coverage |
| INMP441 / XiaoZhi hardware | Mic capture | Hardware purchase already? wiring not verified | `firmware/main/audio_in/audio_in.h`; config reserve pins | **blocked (hardware check)** | Confirm physical mic and pinout; no purchase without approval |

## Important legal/privacy notes

- Self-use does **not** override Common Voice account, age, or no-rehost terms. Do not use unofficial mirrors or re-upload data.
- Raw audio must stay on device by default; cloud LLM receives recognised text only (`docs/stt-plan/adr/0007-privacy-dialogue-boundary.md`).
- Teacher-generated labels are derived data; check teacher licence/output rights before committing to a product track.
- This ledger records evidence status, not legal advice; unclear rows stay excluded.
