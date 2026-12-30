# ADR 0002 — Factorized Jyutping CTC, 2M

Date: 2026-12-30
Status: Accepted for planning

## Decision
About 2M params, int8 about 2 MB. Conformer/Zipformer-lite encoder. Toneless syllable main CTC plus tone/initial/final auxiliary heads. Decode Jyutping through existing G2P dictionary reverse lookup and phrase/n-gram rescoring. Direct Han output and RNN-T rejected for V1.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.
