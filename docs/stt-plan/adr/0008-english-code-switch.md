# ADR 0008 — English code-switch output units (supersedes ADR 0002 ambiguity)

Date: 2026-12-30
Status: Accepted for implementation (Wed requested English code-switch must be recognized in V1)

## Decision
The main CTC head emits a single unit stream containing:
- blank id 0
- 644 toneless Cantonese syllable bases (ids 1..644, frozen by `release/stt-labels-v1/vocab.json`)
- 38 lowercase ASCII English grapheme units `a-z`, `0-9`, `'`, `-` (ids 645..682)

A Cantonese frame is read with the tone auxiliary head at the same frame; onset and
final auxiliary heads validate the decomposition. English frames ignore aux heads.
Decode groups contiguous English graphemes into words and concatenates Cantonese and
English spans. Non-ASCII punctuation is ignored; digits are English grapheme units;
unknown syllables are emitted as `<jyutping>` markers (never guessed).

This resolves audit A1 (ADR 0002 Jyutping-only vs V1 English requirement) without
direct Han output or RNN-T.

## Rejected
- Separate English auxiliary head with independent alignment (alignment mismatch).
- BPE word pieces (larger vocab, data not available).
- Direct Han output (ADR 0002 rejected; homophone decoder owns Han selection).

## Consequences
- `stt_vocab.py` freezes the vocabulary/hash; model header pins `token_version=1`.
- Data needs English code-switch rows; Common Voice alone (~0.05% Latin) cannot train it.
  M3 code-switch slice remains a documented gap until MCE/CUMIX/SpiCE licence clears.
