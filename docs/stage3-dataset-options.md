# Stage 3 — Additional Cantonese Speech Dataset Options

日期：2026-12-30  
用途：回答「除 Common Voice 外仲有咩 Cantonese dataset 可以用」。以下全部係 **web research / author-reported**，未下載、未訓練；licence 要再核對原始條款。  
來源：Keenable search/fetch + Parallel web search（2026-12-30）；連結列於每行。  
**Wed 2026-12-30 補充：本項目只作 personal self-use（非商業、非產品、唔 rehost/唔 publish）。** 這會降低 NC 條款的商業風險，但 **唔會繞過**：Common Voice MDC terms/no-rehost、MDCC 簽署 research licence、MCE 作者 research-only 確認、CUMIX 申請、ShefCE/MagicData 的 ND 不明確性，以及「下載前要 explicit approval」。

| 優先 | Dataset | 類型 / 規模 | Licence / 條款 | 取得方式 / 限制 | 對本專案適用性 |
| --- | --- | --- | --- | --- | --- |
| 1 | [Common Voice Scripted Speech 28.0 — Cantonese (`yue`)](https://mozilladatacollective.com/datasets/cmxnw3k8400dn06mn1qk9ko5p) | Scripted read speech；307.84 h recorded / **203.39 h validated**；1,195 speakers；279,763 clips | **CC0-1.0**；禁止 re-host/re-share；禁止 speaker identification；voice cloning/imitation 限制；Common Voice 參與 19+ 或監護人同意 | Mozilla Data Collective；下載要 Validated email + 同意 no-share（MDC 2025 公告）；唔可以 post/mirror | **主訓練首選**，但要先批准/處理帳號、下載及 no-rehost；唔可以用第三方 mirror |
| 2 | [AlienKevin/wordshk_cantonese_speech](https://huggingface.co/datasets/AlienKevin/wordshk_cantonese_speech) | 114,988 rows；third-party table 約 104 h（HF card 未列 hours）；Cantonese read speech | **CC-BY-4.0**；HF card 未列來源/provenance | Public HF，card 未見 gated/account 限制；但 provenance 未寫明 | **最有用嘅 permissive 補充 train set**（要再查來源/音質/speaker split）；可補 CV 覆蓋 |
| 3 | [CanCLID/zoengjyutgaai](https://huggingface.co/datasets/CanCLID/zoengjyutgaai) | **188.25 h**；116,587 rows；單一講古佬（張悦楷）講《三國》《水滸》等 | **CC0-1.0**；card 話可用作 TTS/ASR train/eval | Public HF；card 未見 gated | **可做 pretrain/phoneme coverage/eval**，但單一 voice、講古 domain，唔可以當日常對話；domain weighting 要低 |
| 4 | [MCE — AlienKevin/mixed_cantonese_and_english_speech](https://huggingface.co/datasets/AlienKevin/mixed_cantonese_and_english_speech) / [Whisper_MCE](https://github.com/Shelton1013/Whisper_MCE) | **34.8 h**；14,051 rows；Cantonese-English code-switch，18 topics | HF card **未列 licence**；原 repo 寫 **research purposes only；commercial use prohibited without authorization** | HF public；Google Drive；要作者許可用途 | **English code-switch 首選候選**，但 licence 未清，唔可假設可用；要 email 作者/確認條款 |
| 5 | [CUMIX (CUHK DSP Lab)](http://dsp.ee.cuhk.edu.hk/license_otherdatabases.php) | **16 h**；74 speakers；code-mixing + monolingual Cantonese/English utterances | CUHK DSP Lab licence/request；網頁列為其他 database license | 唔係一鍵公開下載；要查 licence/申請 | Code-switch 好 fit（HK 日常），但要 licence；可作為 MCE 後備 |
| 6 | [MDCC — HKUST/CAiRE](https://github.com/HLTCHKUST/cantonese-asr) | **73.6 h** clean read audiobook；6 domains（philosophy/politics/education/culture/lifestyle/family） | Signed `MDCC_LICENSE`：**research only**、commercial forbidden、唔可以 redistribute | 簽 licence 電郵 CAiRE；Google Drive | **Read-speech 補充**；要簽約；唔係 daily conversational；可用於 pretrain/對照 |
| 7 | [WenetSpeech-Yue](https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Yue) | **21,800 h**；10 domains；ASR + TTS annotations；WSYue-ASR-eval **11.4 h** | HF dataset card **CC-BY-NC-4.0**；GitHub repo code Apache-2.0（plan 已標 licence conflict） | HF public；但 plan 要求 verify before product；NC 限制 | **只可 self-use/non-commercial research candidate**；先解 Apache vs CC-BY-NC 差異；規模足夠但需 subset；WSYue-eval 可做 code-switch/long eval（同 NC） |
| 8 | [FLEURS (`yue_hant_hk`)](https://huggingface.co/datasets/google/fleurs) | 3,120 rows；about **10 h train** + validation/test；FLoRes read sentences | **CC-BY-4.0** | Public HF；card 未見 gated | **唔係主 train**；做 held-out eval / sanity check 最合適 |
| 9 | [MagicData Cantonese ASR](https://magichub.com/datasets/guangzhou-cantonese-conversational-speech-corpus) | ASR-CCantCSC 4.25 h conversational；ASR-SCCantDuSC daily scripted；ASR-SCCantCabSC 5 h in-vehicle | Magic Data Open Source License / **CC-BY-NC-ND-4.0**；要 sign in | Sign in；non-commercial；ND 限制改作/衍生 | 只可小量 **eval slice / 小 fine-tune**； Guangdong 口音、小時數，唔當主 train |
| 10 | [longmaodata/Cantonese-ASR](https://huggingface.co/datasets/longmaodata/Cantonese-ASR) | 655 h；telephone / customer-service / finance recordings；228 speakers | **CC-BY-NC-ND-4.0**；HF card 要填資料/驗證 | HF gated/approval + phone verification | Domain mismatch（客服/金融電話）、ND/N-C 限制；只作研究後備，唔優先 |
| 11 | [ShefCE](https://mini.dcs.shef.ac.uk/resources/shefce) | 25 h（12 h Cantonese + 13 h English）；31 HK L2 English learners；TED read speech | **CC-BY-NC-ND-4.0**；research/non-commercial；唔可 redistribute | 簽 Data Request Form，收 time-limited password | 可做 code-switch/L2 eval；唔係自然 daily Cantonese；ND 限制；優先度低 |
| 12 | [ASCEND](https://huggingface.co/datasets/CAiRE/ASCEND) | 10.62 h；~12.3K utterances；HK 收集 | **CC-BY-SA-4.0** | HF public | 紙本題目係 **Mandarin Chinese-English**（唔係 Cantonese）；可做 code-switch 輔助，但唔應混入 Cantonese train |
| 13 | [HKCanCor](https://huggingface.co/datasets/nanyang-technological-university-singapore/hkcancor) | Text corpus（transcribed HK Cantonese conversations） | HF card CC-BY-4.0 | Text only | 做 **LM / phrase / lexicon**，唔係 acoustic train |
| 14 | ELRA / DataoceanAI | ELRA-S0228 24.18 h desktop（51 speakers, €5,400 non-commercial）；DataoceanAI 156.9 h telephone | Paid licence | 需要報價/採購 | 唔係免費；有預算才考慮 |
| — | Common Voice `zh-HK` (older CV locale, ~108 h) | Read speech | 同 Common Voice CC0/terms | 可能只係舊版本/MDC；要查 locale 是否仍提供 | 若可用，同 CV `yue` 一樣受 no-rehost/帳號限制；written-style，權重低 |

## 類似 MCE 的 Cantonese-English / HK conversational 候選（Keenable + Parallel, 2026-12-30）

| Dataset | 類型 / 規模 | Licence / 取得 | 注意 |
| --- | --- | --- | --- |
| [SpiCE](https://borealisdata.ca/dataset.xhtml?persistentId=doi%3A10.5683%2FSP2%2FMJOXP3) / [docs](https://spice-corpus.readthedocs.io/) | 34 early bilinguals；每位做 30-min interview in each language；conversational Cantonese + English；audio + Praat TextGrids（orthographic + phoneme alignment） | **CC-BY 4.0**；open access | Vancouver 2018–2020；bilingual/separable language sessions，未必係句內 code-switch；**最值得優先拿**（license 較清楚） |
| [CUMIX](http://dsp.ee.cuhk.edu.hk/license_otherdatabases.php) | 16 h；74 speakers；HK Cantonese-English code-mixing + monolingual Cantonese/English utterances | CUHK DSP Lab licence/申請 | 最貼近 HK daily code-mixing；要 contact CUHK DSP Lab；唔係一鍵下載 |
| [ShefCE](https://mini.dcs.shef.ac.uk/resources/shefce) | 25 h（12 h Cantonese + 13 h English）；31 HK L2 English learners；TED read/bilingual parallel | **CC-BY-NC-ND-4.0**；Data Request Form + password | 非 code-mixed utterance；research/non-commercial；no redistribution；ND 對 model derivative 的影響要確認 |
| [EM²LDL](https://github.com/xingfengli/EM2LDL) | 4.04 h total / 3,998 utterances；2,520 Cantonese-English utterances（9,006.6 s ≈ 2.50 h）；其餘 Mandarin-English / Mandarin-Cantonese；emotion labels | annotations **CC-BY-NC-4.0**；raw audio 要簽 **Non-Commercial Academic DUA**（學生要 faculty signature） | 規模小；spontaneous online media；適合 code-switch/emotion eval，唔係主 train |
| [CantoMap](https://github.com/gwinterstein/CantoMap) | 12.8 h（768 min）；40 speakers；HK Cantonese MapTask + reading；audio + ELAN transcriptions（Chinese chars + Jyutping） | repo **GPL-3.0**；recordings 需 academic request | 單語 Cantonese，唔係 code-switch；適合 conversational eval / fine-tune；GPL 要留意 |
| HKCAC | 8.1 h；radio phone-in programmes；transcripts ~170k chars | 非 public / inaccessible per MDCC survey | 唔可靠；唔好當現成 dataset |
| [ASCEND](https://huggingface.co/datasets/CAiRE/ASCEND) | 10.62 h；12.3K utterances；23 bilingual speakers（HK collected） | **CC-BY-SA-4.0**；public HF | **Mandarin-English**，唔係 Cantonese；只可做 code-switch architecture/eval 參考，唔應混入 Cantonese train |
| Kaggle MCE mirror（[johnsonhk88/hong-kong-cleaned-mixed-cantonese-english-speech](https://www.kaggle.com/datasets/johnsonhk88/hong-kong-cleaned-mixed-cantonese-english-speech)） | 14,017 rows；~34.8 h；MCE mirror | Kaggle page **licence missing**；original Whisper_MCE research-only/commercial 要許可 | 只用作 M1 preflight；正式使用要向原作者確認；Kaggle mirror 唔係正式授權來源 |
| Kaggle `huhaichuan/cantonese-dialect` | Common Voice 15 zh-HK rehost（3.58 GB） | licence missing；CV no-rehost | **避免**：係 CV mirror；`huhaichuan` 不是官方來源 |
| Kaggle `nguyenthanhlim/cantonese-audio-visual-emotional-speech-caves` | CAVES（243 MB） | licence unknown | 需要查原始 CAVES license；暫不建議 |

**搵唔到**：第二個像 MCE 咁「公開 + 34h + code-switch + 明確 license」嘅 Kaggle dataset。Kaggle 上目前只見 MCE mirror、CV zh-HK mirror、CAVES/unclear；SpiCE 係公開 CC-BY 4.0，但要由 Borealis/官方 download（未必經 Kaggle）。如要 Kaggle 內用 SpiCE，需確認可下載 URL 或在 Kaggle 以外處理。

## 建議（以本專案 M1–M3 為準；self-use）

1. **主 train**：Common Voice `yue`（203.39 h validated，CC0）— 但先批准合法下載；若唔批，只能用 public permissive sets。Self-use 仍然唔可以經 mirror 取得或 rehost。
2. **唔需要申請/相對寬鬆嘅補充**：`wordshk_cantonese_speech`（CC-BY-4.0）＋ `zoengjyutgaai`（CC0，但單一講古 voice/domain mismatch）；`FLEURS yue_hant_hk` 留作 **eval**。
3. **Code-switch / 雙語專項**：`SpiCE`（CC-BY-4.0，34 bilinguals）優先；`MCE`（34.8 h）code-switch 最 fit，但 licence 未清要問作者；`CUMIX`（16 h）要 CUHK licence；`CantoMap`（12.8 h HK conversational）要 academic request 且 GPL-3.0；`EM²LDL`（CE ~2.5 h）要 DUA；`ShefCE` 受 NC-ND 限制，只作有限 eval（ND 對模型衍生嘅影響要確認）。
4. **Read speech 擴充**：WenetSpeech-Yue（HF CC-BY-NC-4.0；self-use/non-commercial 研究候選，但要先解 repo Apache vs dataset CC-BY-NC 差異及確認下載）；MDCC（要簽 research licence，self-use 仍須簽署）。
5. **避免**：任何 Common Voice derivative/mirror（ModelScope/Kaggle 等）— CV 明文禁止 re-host；unlicensed radio；把 TTS/API synthetic 當自然 speech（`NCEPU-CHEN/cantone` 等只可作 phoneme 輔助，唔可作 main train）。Paid ELRA/DataoceanAI 即使 self-use 仍要付費/licence，唔優先。

## 仍然係 blocker

- 以上全部 **未下載、未訓練**；`wordshk` provenance、MCE licence、WenetSpeech-Yue licence conflict、CV/MDCC 帳號/簽署全部要 Wed 批准或作者/機構確認。
- Self-use 只係使用範圍；下載/安裝/帳號仍要 **explicit approval**（目前未批）。CV/MDCC/MCE 同意後才更新 `docs/stage3-licence-ledger.md` 並進入 M1；未清之前 M0 gate 仍然 FAIL/BLOCKED。
