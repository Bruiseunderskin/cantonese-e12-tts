# Stage 3 STT Licence Ledger

日期：2026-12-30  
來源：`~/Downloads/cantonese-stt-s3-plan-adr.zip`（已複製到 `docs/stt-plan/`）、repo 現有 licence 檔、本機檢查；新增候選 dataset 見 `docs/stage3-dataset-options.md`。  
狀態規則：**clear** = licence evidence present; **review** = needs licence text/legal check; **excluded** = not used until resolved; **blocked** = cannot obtain/use under current rules.

| Item | Intended use | Licence / terms (source) | Evidence in repo | Status | Unblock / action |
| --- | --- | --- | --- | --- | --- |
| Common Voice Cantonese `yue` v28.0 | Main train/eval | CC0-1.0; MDC no-rehost/no-share, no speaker identification; 19+ or guardian consent for participation | Downloaded 2026-12-30 via MDC API; tarball SHA-256 matches API checksum; extracted at `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue`; no repo copy | **obtained for self-use** | Keep tarball/extract out of git/public; do not rehost; measured 184,838 validated clips / 196.657 h (README says 203.39 h) |
| Common Voice `yue` official dev/test | Held-out CV eval | Same CC0/MDC terms as CV | Official dev 5,126 clips / 6.177 h; test 5,126 clips / 6.625 h; speaker/sentence overlap 0 | **obtained for self-use** | Use official dev/test; do not rehost; train10h manifest excludes their speakers/sentences |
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

## 2026-12-30 更新：Self-use posture

Wed confirmed this effort is **personal self-use only** (non-commercial, no product, no publication/rehosting).
This lowers commercial/NC risk but does **not** waive dataset terms:

- **Common Voice `yue`**: still download only through Mozilla Data Collective (validated email/no-share), never mirror/rehost; age/consent and speaker-identification rules still apply.
- **MCE**: original Whisper_MCE says research-only/commercial requires permission; HF card has no licence. Self-use research may fit the stated research purpose, but confirm with author before download/use.
- **MDCC**: signed research licence still required; no commercial/redistribution; sign and email CAiRE/HKUST.
- **WenetSpeech-Yue**: dataset card says CC-BY-NC-4.0; repo code says Apache-2.0; record the conflict, treat as non-commercial research candidate only until clarified.
- **ShefCE / MagicData / longmaodata**: CC-BY-NC-ND-4.0; self-use non-commercial is still subject to ND ambiguity for trained models; do not use until clarified. No redistribution.
- **wordshk_cantonese_speech**: CC-BY-4.0; attribution and provenance check still needed.
- **zoengjyutgaai / FLEURS**: CC0 / CC-BY-4.0; self-use fine with attribution (FLEURS); domain limits remain.
- **Downloads/installs/accounts**: explicit approval still required; no data has been downloaded and no training has started.
