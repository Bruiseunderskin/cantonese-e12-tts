# Jev audit — STAGE2-ESPIDF-PLAN.md

Date: 2026-12-30
Surface: installed `@jkudish/jev-mcp@0.5.0` (`/Users/wed/.codex/tools/jev-mcp`),
called via its MCP server using TypeSafe `TYPESAFE_API_KEY` from macOS Keychain.
Model: `jev-latest` (provider typesafe).
Raw output: `jev-plan-audit-2026-12-30.json`

## jev_verify — claims vs evidence (plan + brief + ADR 0001/0002 + runtime facts)

| Claim | Verdict | Confidence | Probabilities | Action |
| --- | --- | ---: | --- | --- |
| Stage 1 baseline in plan matches the friend-test report | verified | 0.88 | supports .92 / contradicts .07 / none .01 | auto |
| Plan defines complete M0 protocol (fixture, runs, profiling, latency, Wi-Fi, 0.8–1.0) | contradicted | 0.60 | supports .25 / contradicts .73 / none .02 | review |
| Plan lists all serial commands required by brief | contradicted | 0.94 | supports .03 / contradicts .96 / none .01 | auto |
| Plan resolves how `snt_kernels_esp32s3.c` is obtained/licensed | contradicted | 0.53 | supports .01 / contradicts .69 / none .30 | review |
| Plan M2 G2P policy matches ADR 0001 for English/numbers/Simplified | verified | 0.42 | supports .61 / contradicts .23 / none .16 | review |
| Plan specifies all 5 benchmark sentences + required M5 metrics | contradicted | 0.88 | supports .04 / contradicts .92 / none .04 | auto |

Interpretation:
- 4 contradicted claims confirm the internal audit's core gaps.
- Claim 5 (G2P policy) is **low-confidence** (0.42, review). Jev only sees the plan's
  generic "unknown log+skip" wording; it cannot see the host-oracle conflict and undefined
  English/number/Simplified classification. Treat as inconclusive, not a pass.
- Claim 1 confirms the Stage 1 baseline numbers are copied accurately.

## jev_decide — what to do with the plan before M0?

Decision: *"What should the team do with STAGE2-ESPIDF-PLAN.md before starting M0?"*

| Option | Probability |
| --- | ---: |
| `revise_then_m0` (revise plan, fix audit gaps, Wed approval, then M0) | **0.99** |
| `gather_evidence_first` | 0.01 |
| `start_m0_as_is` | 0.00 |
| `reject_plan` | 0.00 |
| escape hatches (`ask_user`, `investigate`, `none`) | 0.00 |

Requirement checks for `revise_then_m0`:
- Fixes blocking plan gaps before code/hardware work starts → **supported**
- Keeps accepted ADR 0001–0005 unchanged → **supported**
- Defines exact testable M0 measurement definitions before M0 begins → **supported**

For `start_m0_as_is`, all three requirements → **contradicted**.
For `gather_evidence_first`, first supported, other two unknown.
For `reject_plan`, first supported (removes gaps), other two unknown.

## Caveat

Jev probabilities are semantic judgments, not proof or permission. They corroborate the
audit + Astra ("approve with fixes"): revise the plan first, then start M0.
