# PIPELINE.md — Engineering Pipeline and Gates

Run stages in order; start at the earliest unfinished stage. A milestone is **PASS** only when
its gate has raw, reproducible evidence. A failed gate stops that path and opens a report entry.

## Stages

| Stage | Output artifact | Gate |
| --- | --- | --- |
| 0. Discover/Audit | `memory-bank/plans/<date>-<topic>/discovery.md` | Sources read; measured / author-reported / estimated / unknown separated; contradictions, licence blockers, flash/heap arithmetic listed. |
| 1. Plan/ADR | `docs/adr/NNNN-*.md` or revised plan | Decisions accepted; open questions explicit; no silent ADR change. |
| 2. Decompose | `todo` list or plan tickets | Smallest observable checks; each item one acceptance command. |
| 3. Implement | Code / scripts / firmware | Requested behaviour complete end-to-end; no placeholders or stubs. |
| 4. Verify | Raw logs in `docs/evidence/` + result table | Cheapest checks after the last edit; every requested edge case run; no claimed result without evidence. |
| 5. Report/Learn | Report in `docs/`, `memory-bank/SESSION.md` + `activeContext.md` | Claims point to evidence files; limitations and unblock steps stated. |
| 6. Commit/Push | Git commit (and push only when authorized) | `commit.draft()` selects intended files; secrets scan clean; remote matches if pushed. |

## Proof of Evidence (PoE)

Every milestone report includes a table:

| Claim | Evidence | Source / date | Status |
| --- | --- | --- | --- |

Evidence classes are kept separate: **measured** (device/host run, file path), **author-reported**
(paper/plan/vendor number, cite), **estimated** (formula + inputs), **unknown** (missing test).
Numbers never invented; a repeated prior measurement is labelled as prior evidence.

## Blocked / Fail protocol

- State current stage, artifact already written, and the gate that failed.
- Show partial evidence (raw path + table row).
- Give the exact unblock step (command, file, licence action, purchase/approval).
- Do not silently narrow scope or mark a failed gate as PASS.
- Downloads, accounts, installs, purchases, and publishing wait for explicit user approval.

## Milestone gates — STT Stage 3 (ADR 0001–0007)

| Gate | Requirement |
| --- | --- |
| M0 data/label/metrics + 5 kill tests | Licence ledger clear or excluded; label inventory frozen; leak-free splits; five kill tests run (gold set, 16 MB flash arithmetic, heap reserve, kernel block benchmark, licence). Fail = stop path. |
| M1 smoke train | 10 h legally obtained subset; loss/CER improves; export shapes work; projection to full train ≤25 GPU h. |
| M2 full train | Kaggle T4×2, ≤25 GPU h, checkpoint every epoch, complete checkpoint. |
| M3 host eval | Clear-short CER ≤30%; Jyutping/syllable, tone, code-switch, noise slices; otherwise stop S3 port. |
| M4 int8/QAT + operator audit | Quality drop acceptable; ESP-DL/PIE operator coverage audited; partition/arena fits measured budget. |
| M5 S3 integration | Real device RTF <0.8, latency, heap and arena measured; half-duplex stable with TTS/G2P. |
| M6 dialogue end-to-end | Raw audio stays on device; cloud receives text only; reply text reaches on-device G2P/TTS; exercised end-to-end. |

## TTS regression guardrail

Before flashing an STT-integrated build, capture boot log (`dict sha256 ok`, `meta match=1`),
`status`, G2P parity, and one clause-stream playback; verify no TTS/G2P regression.
TTS Stage 2 M1–M5 report: `docs/stage2-m1-m5-report.md`; raw evidence `docs/evidence/stage2-*`.
