# ADR 0006 — Evaluation and kill gates

Date: 2026-12-30
Status: Accepted for planning

## Decision
Report CER, syllable/tone error, command success, false accept/hour, RTF, latency, heap, arena by slice. Host clear-short CER >30% stops S3 port. RTF >0.8 or unsafe heap stops integration. Smoke failure stops Kaggle spend.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.
