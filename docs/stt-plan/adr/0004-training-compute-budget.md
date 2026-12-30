# ADR 0004 — Training compute budget

Date: 2026-12-30
Status: Accepted for planning

## Decision
Mac M2 for pipeline/smoke only. Kaggle T4 x2 for full train, about 30 GPU h/week quota, 12 h session cap, checkpoint every epoch, full-train budget <=25 h. 4060 may generate teacher labels/augmentation. No paid compute without approval.

## Consequences
- Scope and budget stay bounded.
- Any change needs a superseding ADR.
