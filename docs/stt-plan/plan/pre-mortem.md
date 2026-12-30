# Pre-mortem and Kill Tests

Top risks: data mismatch > heap/flash > homophone decoding > Kaggle quota burn > kernel speed.

Five kill tests in M0 before Kaggle spend:
1. Gold test set: 200 self-recorded HK daily short sentences + 50 commands + 50 code-switch.
2. Partition arithmetic: 16 MB line by line, OTA decision.
3. Heap reserve test: dummy STT arena in existing firmware, measure heap min.
4. Kernel block benchmark: representative encoder block on真機, project RTF.
5. Licence ledger: every data/teacher row clear or excluded.

Other gates:
- CV CER vs gold CER gap >15 points: stop full train, fix data.
- Jyutping error low but Han CER >10 points higher: decoding bottleneck, do not enlarge encoder.
- Tone error >25% dominating CER: fix features/loss.
- English recall <50% on code-switch set: V1 scope pure Cantonese + commands.
- Pseudo-label sample error >10%: discard batch.
- Smoke projection full train >25 GPU h: do not start full train.
