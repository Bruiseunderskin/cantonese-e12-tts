# ADR 0009 — Reverse lexicon + bigram LM for decrypting Jyutping-to-Han

Date: 2026-12-30
Status: Accepted for implementation

## Decision
Build `release/stt-lm-v0/stt_lm.bin` deterministically from the checked-in G2P
dictionary (`dict_v1.bin`, 8,000 chars / 7,000 phrase exceptions) plus a small built-in
Cantonese daily/command text list in `scripts/build_stt_reverse_lexicon.py`:
- reverse single-syllable char candidates per full syllable (<=24, score-ranked)
- reverse phrase candidates per syllable sequence (<=8 per reading)
- character bigram counts from phrase texts + command list (top 24,000; currently 8,329)
- beam search over syllable boundaries (width 8) scoring char/phrase/bigram

## Rejected
- Using only single-character fallback (homophones unacceptable).
- Claiming this is a corpus-trained LM (the checked-in text is tiny). HKCanCor /
  licensed text LM remains a follow-up; scores are heuristic and confidence is
  lexical coverage * mean CTC token confidence, not calibrated probability.

## Consequences
- LM blob is 492,036 B, fits the 1 MiB `stt_lm` partition.
- Runtime decoder is deterministic and host-verified against Python on token lists.
- MT types: 8,329 bigrams, 2..6-syllable phrases; unknown readings are surfaced as
  `<syllable>` and lower confidence.
