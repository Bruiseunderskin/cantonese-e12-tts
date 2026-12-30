# Stage 3 STT — Implementation Spec (seams + contracts)

## Test seams
1. **Vocab/LM artifacts** (`scripts/stt_vocab.py`, `scripts/build_stt_reverse_lexicon.py`):
   deterministic rebuild hashes equal checked-in files.
2. **Frontend parity** (`scripts/stt_features.py` <-> `firmware/main/stt/stt_features.c`):
   complete frames only T=1+(N-win)//hop; 80 log-mel 16 kHz; max abs diff < 1e-3.
3. **Model/export parity** (`scripts/stt_model.py` <-> `firmware/main/stt/stt_model.c`):
   identical causal conv/TCN arithmetic, int8 per-output-channel weights, float LN/GELU;
   streaming one encoder frame per 4 mel frames (25 fps).
4. **Decoder parity** (`scripts/stt_decode.py` <-> `firmware/main/stt/stt_decode.c`):
   CTC greedy + aux tone/onset/final + LM beam (width 8 Python / 4 C) ties by insertion
   order; synthetic "nei5 hou2" -> 你好; English "ok" -> ok; local commands.
5. **Training/export/eval CLI**: `stt_train.py --fixture synthetic` smoke; `stt_export.py`;
   `stt_eval.py --fixture synthetic --checkpoint --model-bin`; evidence JSON files.
6. **Firmware compile/link seam**: `idf.py -B build_check build` (IDF v5.5.3 + vendor sticks
   for compile-only); hardware seams blocked.

## Contracts
- Audio: mic 16 kHz mono int16; STT features 80-mel @100 fps; encoder output 25 fps.
- Half-duplex: `control_is_busy()` includes `stt_is_active()`; `stt_start_listen()` refuses
  when `control_is_busy()` or `!audio_out_is_idle()`.
- Privacy: mic off by default; explicit `listen`/`POST /api/listen`; ring cleared on stop;
  no raw audio log/upload; cloud gets UTF-8 text only; secrets in gitignored header.
- Partition contract: `stt` 0x200000 @0xC70000; `stt_lm` 0x100000 @0xE70000; `spare`
  0x90000 @0xF70000; total 16 MiB; dual OTA preserved.
- Model header: 256 B, magic STT1, versions/classes/vocab sha256/weights sha256/size;
  `stt` partition loader validates hash before bind.
- LM header: 256 B, magic SLM1, sections bounds; loader validates payload sha256.
- Dialogue state machine: idle/listening/stt/waiting_llm/speaking/error; offline commands
  stop/volume_up/volume_down/replay/status; SSE `data:` content deltas split into sentences
  and fed one sentence at a time to `control_say_text(CTRL_SRC_DIALOGUE)`.
