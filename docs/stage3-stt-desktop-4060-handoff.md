# Stage 3 STT — Desktop RTX 4060 Handoff (2026-12-30)

## Objective and invariants

- Goal: complete Stage 3 STT M0–M6 for the Cantonese local TTS project.
- Target: ESP32-S3 N16R8 STT only; half-duplex with existing TTS/G2P; no barge-in
  keyword; target 2M factorized Jyutping CTC, int8 ~2 MB; daily dialogue first;
  CER 20–30% acceptable; English code-switch must be recognized.
- Self-use only. Do not rehost Common Voice or other dataset audio/transcripts;
  do not upload CV to Kaggle/cloud; no secrets in logs/git; no cloud ASR.
- A gate failure stops that path. Do not call preflight a gate pass.
- User approved moving the local preflight to their desktop RTX 4060. No install
  or download is implied beyond that scope; confirm before any purchase/publication.

## Current state (as of handoff base commit `2f28d27`)

- **M0 gate: FAIL / BLOCKED. M1–M6: not complete.**
- M0 kill tests:
  1. Gold set 200 daily + 50 commands + 50 code-switch: **FAIL** — 0/300, no
     INMP441 recordings yet.
  2. Partition arithmetic: **PASS** — 2 MiB STT in `spare` leaves 1,638,400 B.
  3. Heap reserve: **FAIL** — TTS idle internal free ~20 KB, largest 12,288 B;
     internal 16 KB and 64 KB allocations failed; PSRAM 2,000,000 B + 524,288 B
     allocations succeeded.
  4. Kernel block benchmark: **BLOCKED** — no STT encoder block yet; only
     `snt_matvec_s8` proxy: PIE 958.0M MACs/s vs PSRAM scalar 29.6M MACs/s.
  5. Licence ledger: **BLOCKED/PARTIAL** — CV `yue` downloaded through MDC API by
     user-provided key; teacher rights / WenetSpeech-Yue conflict / MCE terms still
     unresolved.
- M1: only a completed **Kaggle CPU preflight** on a public MCE mirror
  (`wedsamuel1230/stt-test` v6): 3,983 clips / 10.0005 h, char-level CTC
  (not factorized), 1,976,658 params, 400 steps, 523.34 s, loss 11.0094 -> 5.0648,
  val loss 4.9265, val CER 1.0, CPU torch 2.11.0+cpu. **Preflight only; not M1 PASS.**
  Checkpoint SHA-256: `689aa140ce488c762fcc7f5e5c078f198c0dd6cc31d03681e63f79944860fa84`.
- M2–M6: not started.
- Existing ESP32-S3 full TTS firmware remains on board; TTS regression
  `POST /api/say 你好` returned 200 with underruns 0. Do not regress it.

## Data kept outside git (on the Mac)

| Item | Path | Notes |
|---|---|---|
| CV tarball | `~/Downloads/common-voice-scripted-speech-28-0-canton-e1ab3300.tar.gz` | 6,440,284,705 B; SHA-256 `7afbdbb40db467d89f530a666c8cb11e50c492101f352dfa9ace574b56ca191e`; matches MDC API metadata |
| Extracted CV | `~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue` | 6.9 GB; `clips/` contains MP3s (~32 kHz mono) |
| 10 h manifest | `~/data/cantonese-stt/manifests/train10h-v1.tsv` | 9,566 rows / 10.0004 h / 107 speakers / 5,079 sentence IDs; SHA-256 `8f7c82759b4f7f2f1c7b6cb60f5ca10a900210df1ff0b373ab70775491c008c8` |
| Jyutping labels | `~/data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl` | 9,566 rows, 94,072 syllables, 1,307 unique, missing Han 0, 5 Latin rows; SHA-256 `43ec9831d2f262f21b56250d7064eded94942633e1159909c4f33b803939b224` |
| MCE preflight ckpt | `~/data/cantonese-stt/preflight/m1_preflight.pt` | Kaggle MCE char-CTC preflight only |

CV official split measured: train 8.266 h, dev 6.177 h, test 6.625 h; zero
speaker/sentence/path overlap. The selected 10 h manifest has 5 Latin rows
(0.05%); full CV `validated` has 211 Latin rows (0.11%) per
`stage3-m0-cv-labels-2026-12-30.json`. Neither can teach English code-switch
alone. No CV audio/transcripts were put in git or uploaded to Kaggle.

## Repo artifacts to bring to the desktop

- Local branch `stage3-stt-handoff`, based on commit `2f28d27` (the commit that
  contains this handoff correction is the branch head; inspect with
  `git log -1 -- docs/stage3-stt-desktop-4060-handoff.md`). Do not assume `main`
  has the handoff; remote push/publication requires the user's approval.
- `scripts/stt_local_cv_preflight.py` — local checker/trainer; `--check-only`
  passed on CV manifest (9,566 rows, 10.0004 h, 1,307 syllables, 0 missing).
  It uses `ffmpeg` for MP3 decode (does **not** import `soundfile`) and needs
  `torch + numpy` for training. `--device cuda` is supported.
- `scripts/stt_cv_audit.py`, `scripts/stt_cv_make_train10h.py`,
  `scripts/stt_cv_make_label_manifest.py`, `scripts/stt_m0_cv_labels.py`,
  `scripts/stt_m0_label_inventory.py`, `scripts/stt_metrics.py`,
  `scripts/stt_partition_audit.py`, `scripts/stt_device_eval.py`.
- Evidence: `docs/evidence/stage3-m0-*.json`, `docs/evidence/stage3-m1-*.json`.
- Reports: `docs/stage3-stt-audit.md`, `docs/stage3-m0-report.md`,
  `docs/stage3-m0-m6-status.md`, `docs/stage3-licence-ledger.md`,
  `docs/stage3-dataset-options.md`.

## Desktop RTX 4060 setup

1. Check OS/driver: `nvidia-smi`; use 64-bit Python 3.11/3.12 (avoid the Mac's
   Python 3.14 path unless a compatible CUDA wheel is verified). Create a venv.
2. Install a CUDA PyTorch wheel matching the installed NVIDIA driver from
   pytorch.org, plus `numpy`; ensure `ffmpeg` is on `PATH`. `soundfile` and
   `ToJyutping==3.3.0` are optional: labels already exist; only needed to
   regenerate labels or optimize decode.
3. Verify:
   ```bash
   python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu')"
   ```
   Expected: RTX 4060 and `cuda:0`; record actual output.
4. Transfer the repo, the extracted CV `yue` directory and both manifest files
   privately. Do not add CV data or transcripts to git. If downloading CV on the
   desktop instead, use the MDC API key/terms; never paste the key or presigned URL
   into logs/git. Verify the tarball SHA-256 above.
5. Run preflight (adjust paths; keep outputs outside repo):
   ```bash
   python scripts/stt_local_cv_preflight.py \
     --manifest ~/data/cantonese-stt/manifests/train10h-v1.jyutping.jsonl \
     --clips ~/data/cantonese-stt/cv-corpus-28.0-2026-12-04/yue/clips \
     --out-dir ~/data/cantonese-stt/preflight-4060 \
     --device cuda --max-steps 300 --max-seconds 900
   ```
   The script prints/records steps, wall time, losses, validation loss, syllable
   CER, params, and checkpoint. `--max-seconds` is a wall-clock cap; ffmpeg
   per-clip decode may be the bottleneck. Do not claim 300 steps if the cap stops
   earlier; report actual steps. If needed, optimize audio caching locally and
   document the change.
6. Capture a transcript-free evidence JSON under `docs/evidence/` with status:
   `M1 preflight only; M0 still FAIL; not M1 gate pass`. Include device/CUDA/torch,
   subset rows/hours, params, steps, train seconds, loss stats, val CER, checkpoint
   SHA-256. No CV sentences/paths in repo evidence.
7. Only after that, address the M0 blockers and build the real factorized 2M
   model; do not present preflight as M1/M2 completion.

## Exact blockers before real M1/M2

- Record 300 gold-set utterances (200 daily, 50 commands, 50 code-switch) with
  INMP441 XiaoZhi pinout; store consent/audio outside git.
- Resolve ADR conflicts: English code-switch output unit vs ADR 0002; Jyutping
  reverse lexicon/LM; factorized 2M parameter/label policy; partition/arena.
- Clear teacher/licence rights (Common Voice terms, MCE author, WenetSpeech-Yue
  conflict, any teacher-generated labels) in the licence ledger.
- Obtain/verify ESP-DL/ESP-NN operator coverage and internal-heap strategy before
  M4/M5; current kernel proxy is not a block benchmark.
- M2 on desktop/Kaggle must checkpoint every epoch and stay within 25 GPU hours;
  do not start until the gate path is approved.
